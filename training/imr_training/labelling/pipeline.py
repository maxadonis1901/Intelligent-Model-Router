"""Resumable batch labelling (docs/SPEC.md B5 and Step 2).

A run lives in one folder per judge prompt version, artifacts/labels/<version>/:

    manifest.json              the prompt version, and every batch: local id, provider id, judge, model,
                               prompt ids, status
    batches/<judge>/<id>.jsonl one file per finished batch, every raw provider response kept
    retries/<judge>.jsonl      the one synchronous retry of a prompt whose batch reply was unusable
    tokens/<judge>.jsonl       real input-token counts from the provider's counting endpoint
    smoke/<judge>.jsonl        the Gate 2 smoke test replies (normal API)
    labels.jsonl               the combined labels

A batch entry is written as `creating` before the provider is called and gets its provider id right
after. If the process dies in between, the next run looks the batch up at the provider instead of
creating a second one. Nothing is ever resubmitted while it is in flight or after it ran; a prompt's
state is always derived from the files, so any command can be rerun at any point.

A folder belongs to one prompt version for good. The version is written into manifest.json before
the first reply or batch is saved, and a Labeller whose judges use another version is refused
(VersionMismatch): replies to one prompt are never parsed, priced or combined as replies to another.
Token counts need no such claim: each is stored under a hash of the model and the system prompt.

One budget covers every run folder under the same parent, so the folders of three prompt versions
spend from a single cap (Ledger).
"""

from __future__ import annotations

import hashlib
import json
import math
import threading
import time
import uuid
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path

from ..shared import REPO_ROOT, project
from .combine import combine, one_judge
from .costs import check_budget, estimate, price_for, reply_cost
from .judge import NOT_RUN, Judge
from .parse import Label, ParseError, parse_label
from .prompt import check_version, system_prompt
from .store import append_jsonl, read_jsonl, write_json_atomic, write_jsonl_atomic

LABELS_DIR = REPO_ROOT / "artifacts" / "labels"
STATES = ("valid", "in_flight", "needs_retry", "failed", "missing")
LIVE = ("creating", "submitted")  # batch statuses that may still run at the provider
DEAD = ("abandoned", "rejected")  # batch statuses whose prompts count as never sent
PREFIX_ID = "__system_prompt__"  # tokens-file row holding the cached prefix length
OUTPUT_MARGIN = 1.2  # estimate output as the smoke-test mean plus 20%


@dataclass(frozen=True)
class Prompt:
    id: str
    text: str
    type_hint: str
    split: str
    level_hint: str = ""
    pool: str = "grid"  # grid, followup, short_ask or coding_agent (dataset/build.py)


def _prompt(row: dict) -> Prompt:
    """A dataset row as a prompt. Files written before pools existed mark only their follow-ups."""
    pool = row.get("pool") or ("followup" if row.get("followup") else "grid")
    return Prompt(row["id"], row["text"], row["type_hint"], row["split"], row.get("level_hint") or "", pool)


def load_prompts(paths: list[Path]) -> list[Prompt]:
    """Rows with id, text, type_hint and split, from .jsonl or .parquet files, in file order."""
    out: list[Prompt] = []
    for path in paths:
        if path.suffix == ".parquet":
            import pyarrow.parquet as pq

            rows = pq.read_table(path).to_pylist()
        else:
            rows = read_jsonl(path)
        out += [_prompt(r) for r in rows]
    dup = [k for k, n in Counter(p.id for p in out).items() if n > 1]
    if dup:
        raise ValueError(f"duplicate prompt ids, e.g. {dup[:3]}")
    return out


def _ran(row: dict) -> bool:
    err = row.get("error")
    return not (err and err.split(":", 1)[0] in NOT_RUN)


def _label(row: dict, version: str) -> Label | None:
    """The label in a saved reply to prompt `version`, or None if it has none that can be used."""
    if row.get("error"):
        return None
    try:
        return parse_label(row.get("text"), version)
    except ParseError:
        return None


class VersionMismatch(RuntimeError):
    """The judges, or the judges and the run folder, are on different judge prompt versions."""


def run_folders(parent: Path) -> list[Path]:
    """The run folders directly under `parent`: those with a run record or saved replies."""
    if not parent.is_dir():
        return []
    marks = ("manifest.json", "smoke", "retries")
    return sorted(p for p in parent.iterdir() if p.is_dir() and any((p / m).exists() for m in marks))


@dataclass(frozen=True)
class Ledger:
    """Dollars per judge: paid for replies, and promised to batches still running at the provider."""

    spent: dict[str, float]
    in_flight: dict[str, float]

    @classmethod
    def read(cls, *roots: Path) -> Ledger:
        """What the run folders `roots` have cost so far, from their files alone.

        Batch replies cost the batch price; smoke and retry replies cost the list price."""
        spent, in_flight = Counter(), Counter()
        for root in roots:
            record = root / "manifest.json"
            batches = json.loads(record.read_text(encoding="utf-8"))["batches"] if record.exists() else []
            for b in batches:
                if b["status"] == "collected":
                    rows = read_jsonl(root / "batches" / b["judge"] / f"{b['id']}.jsonl")
                    spent[b["judge"]] += sum(reply_cost(r.get("usage"), b["model"], batch=True) for r in rows)
                elif b["status"] in LIVE:
                    in_flight[b["judge"]] += b.get("estimate_usd", 0.0)
            for kind in ("retries", "smoke"):
                for path in sorted((root / kind).glob("*.jsonl")):
                    rows = read_jsonl(path)
                    spent[path.stem] += sum(reply_cost(r.get("usage"), r["model"], batch=False) for r in rows)
        return cls(dict(spent), dict(in_flight))

    def used(self, judge: str | None = None) -> float:
        """Spent plus in flight, for one judge or for all of them."""
        if judge is None:
            return sum(self.spent.values()) + sum(self.in_flight.values())
        return self.spent.get(judge, 0.0) + self.in_flight.get(judge, 0.0)


class Labeller:
    def __init__(
        self,
        root: Path,
        judges: dict[str, Judge],
        prompts: list[Prompt],
        *,
        cap: float,
        judge_caps: dict[str, float] | None = None,
        batch_size: int | None = None,
        max_in_flight: int | None = None,
        workers: int = 8,
    ):
        self.root = Path(root)
        self.judges = judges
        versions = {name: j.version for name, j in judges.items()}
        if len(set(versions.values())) != 1:
            raise VersionMismatch(f"the judges must use one judge prompt version, got {versions}")
        self.version = check_version(next(iter(versions.values())))
        recorded = self.recorded_version()
        if recorded not in (None, self.version):
            raise VersionMismatch(
                f"{self.root} holds a run with judge prompt {recorded}, and this one uses {self.version}. "
                "Each version keeps its own folder; nothing was read or written."
            )
        self.prompts = {p.id: p for p in prompts}
        self.order = [p.id for p in prompts]
        self.cap = cap
        self.judge_caps = {k: v for k, v in (judge_caps or {}).items() if k in judges}
        cfg = project()["labelling"]
        self.cache_hit_estimate = cfg.get("cache_hit_estimate", 0.75)
        self.batch_size = batch_size or cfg["batch_size"]
        self.max_in_flight = max_in_flight or cfg.get("max_in_flight", 4)
        self.workers = workers

    # files ------------------------------------------------------------------------------------
    @property
    def manifest_path(self) -> Path:
        return self.root / "manifest.json"

    def manifest(self) -> dict:
        if not self.manifest_path.exists():
            return {"version": 1, "prompt_version": self.version, "batches": []}
        return json.loads(self.manifest_path.read_text(encoding="utf-8"))

    def _save(self, m: dict) -> None:
        m.setdefault("prompt_version", self.version)
        write_json_atomic(self.manifest_path, m)

    def recorded_version(self) -> str | None:
        """The judge prompt version this folder's run uses; None for a folder with no run yet.
        A run from before versions were recorded used v3."""
        if not self.manifest_path.exists():
            return None
        return json.loads(self.manifest_path.read_text(encoding="utf-8")).get("prompt_version", "v3")

    def claim(self) -> None:
        """Write this run's prompt version into the folder. Called before anything else is saved."""
        if not self.manifest_path.exists():
            self._save(self.manifest())

    def batch_file(self, judge: str, batch_id: str) -> Path:
        return self.root / "batches" / judge / f"{batch_id}.jsonl"

    def retry_file(self, judge: str) -> Path:
        return self.root / "retries" / f"{judge}.jsonl"

    def smoke_file(self, judge: str) -> Path:
        return self.root / "smoke" / f"{judge}.jsonl"

    def tokens_file(self, judge: str) -> Path:
        return self.root / "tokens" / f"{judge}.jsonl"

    # state ------------------------------------------------------------------------------------
    def outcomes(self, judge: str) -> dict[str, tuple[str, Label | None]]:
        """Each prompt's state for one judge, derived from the files only."""
        m = self.manifest()
        in_flight, attempted, retried = set(), set(), set()
        valid: dict[str, Label] = {}
        for b in m["batches"]:
            if b["judge"] != judge or b["status"] in DEAD:
                continue
            if b["status"] != "collected":
                in_flight.update(b["prompt_ids"])
                continue
            for row in read_jsonl(self.batch_file(judge, b["id"])):
                label = _label(row, self.version)
                if label:
                    valid.setdefault(row["prompt_id"], label)
                elif _ran(row):
                    attempted.add(row["prompt_id"])
        for row in read_jsonl(self.retry_file(judge)):
            retried.add(row["prompt_id"])
            label = _label(row, self.version)
            if label:
                valid.setdefault(row["prompt_id"], label)
        out = {}
        for pid in self.order:
            if pid in valid:
                out[pid] = ("valid", valid[pid])
            elif pid in in_flight:
                out[pid] = ("in_flight", None)
            elif pid in retried:
                out[pid] = ("failed", None)
            elif pid in attempted:
                out[pid] = ("needs_retry", None)
            else:
                out[pid] = ("missing", None)
        return out

    # money: every figure below covers this run and each run folder beside it ----------------------
    def budget_folders(self) -> list[Path]:
        return sorted({self.root, *run_folders(self.root.parent)})

    def known_batches(self) -> set[str]:
        """Every provider batch id this folder and the run folders beside it have recorded. A Claude
        batch lost in a crash is found by time and size alone, so none of these may be taken for it."""
        ids = set()
        for root in self.budget_folders():
            record = root / "manifest.json"
            if record.exists():
                ids |= {
                    b["id"] for b in json.loads(record.read_text(encoding="utf-8"))["batches"] if b.get("id")
                }
        return ids

    def ledger(self) -> Ledger:
        return Ledger.read(*self.budget_folders())

    def spent(self, judge: str) -> float:
        """Actual dollars from reported usage."""
        return self.ledger().spent.get(judge, 0.0)

    def spent_total(self) -> float:
        return sum(self.ledger().spent.values())

    def committed(self, judge: str | None = None) -> float:
        """Estimated dollars of batches still in flight (of one judge, or all)."""
        in_flight = self.ledger().in_flight
        return sum(in_flight.values()) if judge is None else in_flight.get(judge, 0.0)

    def check(self, new: dict[str, float]) -> None:
        """BudgetExceeded if new estimated dollars per judge would pass the total cap or a judge's cap."""
        ledger = self.ledger()
        spent, in_flight = sum(ledger.spent.values()), sum(ledger.in_flight.values())
        check_budget(spent, in_flight, sum(new.values()), self.cap)
        for name, usd in new.items():
            if name in self.judge_caps:
                env = project()["labelling"]["judge_budget_env"].get(name, name)
                mine = ledger.spent.get(name, 0.0), ledger.in_flight.get(name, 0.0)
                check_budget(*mine, usd, self.judge_caps[name], env)

    # token counts and estimates ----------------------------------------------------------------
    def _prompt_key(self, judge: Judge) -> str:
        return hashlib.sha256(f"{judge.model}\n{system_prompt(self.version)}".encode()).hexdigest()[:16]

    def token_counts(self, judge_name: str, ids: list[str]) -> dict[str, int]:
        """Real input-token counts (system prompt included), cached so each prompt is counted once."""
        judge = self.judges[judge_name]
        key = self._prompt_key(judge)
        path = self.tokens_file(judge_name)
        have = {r["prompt_id"]: r["input_tokens"] for r in read_jsonl(path) if r.get("key") == key}
        todo = [pid for pid in dict.fromkeys(ids) if pid not in have]
        lock = threading.Lock()

        def one(pid: str) -> tuple[str, int]:
            return pid, judge.count_tokens(self.prompts[pid].text)

        if todo:
            with ThreadPoolExecutor(max_workers=self.workers) as pool:
                futures = [pool.submit(one, pid) for pid in todo]
                for fut in as_completed(futures):
                    pid, n = fut.result()  # a TransientError stops here; finished counts stay saved
                    with lock:
                        append_jsonl(path, {"prompt_id": pid, "key": key, "input_tokens": n})
                    have[pid] = n
        return {pid: have[pid] for pid in ids}

    def expected_output_tokens(self, judge_name: str) -> tuple[float, str]:
        """Mean output tokens from the smoke test plus a margin, or the output limit if there is none."""
        judge = self.judges[judge_name]
        rows = [
            r
            for r in read_jsonl(self.smoke_file(judge_name))
            if r.get("model") == judge.model and r.get("usage")
        ]
        if len(rows) >= 20:
            mean = sum(r["usage"].get("output_tokens", 0) for r in rows) / len(rows)
            how = f"smoke mean x{OUTPUT_MARGIN} ({len(rows)} replies)"
            return min(mean * OUTPUT_MARGIN, judge.output_limit), how
        return float(judge.output_limit), "output limit (no smoke test yet)"

    def prefix_tokens(self, judge_name: str) -> int:
        """Tokens of the request around an empty prompt: the system prompt, which is cached."""
        judge = self.judges[judge_name]
        if not getattr(judge, "caches_prefix", False):
            return 0
        key = self._prompt_key(judge)
        path = self.tokens_file(judge_name)
        for r in read_jsonl(path):
            if r.get("prompt_id") == PREFIX_ID and r.get("key") == key:
                return r["input_tokens"]
        n = judge.count_tokens("")
        append_jsonl(path, {"prompt_id": PREFIX_ID, "key": key, "input_tokens": n})
        return n

    def prefix_factor(self, judge_name: str) -> tuple[float, str]:
        """Cost of a system-prompt token as a multiple of input, from this judge's collected batches
        (each reply read the cache, wrote it, or neither) or from the assumed hit rate."""
        p = price_for(self.judges[judge_name].model)
        reads = writes = neither = 0
        for b in self.manifest()["batches"]:
            if b["judge"] == judge_name and b["status"] == "collected":
                for r in read_jsonl(self.batch_file(judge_name, b["id"])):
                    u = r.get("usage") or {}
                    if not u.get("input_tokens") and not u.get("cache_read_input_tokens"):
                        continue
                    if u.get("cache_read_input_tokens"):
                        reads += 1
                    elif u.get("cache_creation_input_tokens"):
                        writes += 1
                    else:
                        neither += 1
        n = reads + writes + neither
        if n >= 200:
            f = (reads * p.cache_read_factor + writes * p.cache_write_factor + neither) / n
            return f, f"measured on {n:,} batch replies ({100 * reads / n:.0f}% read the cache)"
        h = self.cache_hit_estimate
        return p.prefix_factor(h), f"assumed {100 * h:.0f}% cache hits (no batch measured yet)"

    def estimate_usd(self, judge_name: str, ids: list[str], *, batch: bool) -> float:
        judge = self.judges[judge_name]
        tokens = self.token_counts(judge_name, ids)
        out, _ = self.expected_output_tokens(judge_name)
        prefix = self.prefix_tokens(judge_name)
        factor = self.prefix_factor(judge_name)[0] if prefix else 1.0
        return sum(
            estimate(
                judge.model,
                tokens[pid],
                out,
                batch=batch,
                prefix_tokens=min(prefix, tokens[pid]),
                prefix_factor=factor,
            )
            for pid in ids
        )

    # commands ---------------------------------------------------------------------------------
    def _resolve_intents(self, judge_name: str) -> None:
        """Batches written as `creating` but never given an id: find them at the provider, or drop them."""
        judge = self.judges[judge_name]
        m = self.manifest()
        known = self.known_batches()
        changed = False
        for b in m["batches"]:
            if b["judge"] != judge_name or b["status"] != "creating":
                continue
            remote = judge.find_batch(b["local_id"], b["created_at"], len(b["prompt_ids"]), known)
            if remote:
                b["id"], b["status"] = remote, "submitted"
                known.add(remote)
            else:
                b["status"] = "abandoned"  # never reached the provider; its prompts are missing again
            changed = True
        if changed:
            self._save(m)

    def plan(self, judge_names: list[str]) -> dict[str, list[list[str]]]:
        """The batches a submit would create, per judge."""
        out = {}
        for name in judge_names:
            self._resolve_intents(name)
            missing = [pid for pid, (state, _) in self.outcomes(name).items() if state == "missing"]
            out[name] = [missing[i : i + self.batch_size] for i in range(0, len(missing), self.batch_size)]
        return out

    def live(self, judge_name: str) -> int:
        return sum(1 for b in self.manifest()["batches"] if b["judge"] == judge_name and b["status"] in LIVE)

    def submit(self, judge_names: list[str], *, max_batches: int | None = None) -> list[str]:
        """Create batches for prompts without a valid label or a batch in flight, keeping at most
        `max_in_flight` batches per judge at the provider. Returns the new ids.

        The budget check covers every prompt still missing, not only this wave, so a run that would
        pass the cap stops before its first batch."""
        plan = self.plan(judge_names)
        everything = [(name, chunk) for name in judge_names for chunk in plan[name]]
        if not everything:
            return []
        estimates = {id(c): self.estimate_usd(n, c, batch=True) for n, c in everything}
        per_judge = Counter()
        for n, c in everything:
            per_judge[n] += estimates[id(c)]
        self.check(dict(per_judge))
        jobs = []
        for name in judge_names:
            room = max(0, self.max_in_flight - self.live(name))
            jobs += [(name, c) for c in plan[name][:room]]
        jobs = jobs[: max_batches or None]
        created = []
        for name, chunk in jobs:
            est = estimates[id(chunk)]
            self.check({name: est})
            judge = self.judges[name]
            local_id = uuid.uuid4().hex[:16]
            m = self.manifest()
            m["batches"].append(
                {
                    "local_id": local_id,
                    "id": None,
                    "judge": name,
                    "model": judge.model,
                    "prompt_version": self.version,
                    "prompt_ids": chunk,
                    "status": "creating",
                    "created_at": time.time(),
                    "estimate_usd": round(est, 6),
                }
            )
            self._save(m)
            remote = judge.create_batch([(pid, self.prompts[pid].text) for pid in chunk], local_id)
            m = self.manifest()
            entry = next(b for b in m["batches"] if b["local_id"] == local_id)
            entry["id"], entry["status"] = remote, "submitted"
            self._save(m)
            created.append(remote)
        return created

    def collect(self, judge_names: list[str] | None = None) -> dict:
        """Download every finished batch into its own file. Returns counts of collected and running."""
        counts = Counter()
        for b in self.manifest()["batches"]:
            if b["status"] != "submitted" or (judge_names and b["judge"] not in judge_names):
                continue
            judge = self.judges[b["judge"]]
            state = judge.batch_state(b["id"])
            if state == "running":
                counts["running"] += 1
                continue
            rows = [] if state.startswith("rejected") else [r.to_row() for r in judge.batch_results(b["id"])]
            if not rows:
                reason = state.split(":", 1)[1] if ":" in state else "the batch ended with no results"
                self._reject(b, reason)
                counts["rejected"] += 1
                continue
            path = self.batch_file(b["judge"], b["id"])
            write_jsonl_atomic(path, rows)
            m = self.manifest()
            entry = next(x for x in m["batches"] if x["local_id"] == b["local_id"])
            entry["status"] = "collected"
            entry["collected_at"] = time.time()
            entry["results_file"] = str(path.relative_to(self.root))
            entry["actual_usd"] = round(sum(reply_cost(r["usage"], b["model"], batch=True) for r in rows), 6)
            self._save(m)
            counts["collected"] += 1
        return dict(counts)

    def _reject(self, b: dict, reason: str) -> None:
        """The provider refused a whole batch. Its prompts become missing again; two in a row stop."""
        m = self.manifest()
        entry = next(x for x in m["batches"] if x["local_id"] == b["local_id"])
        entry |= {"status": "rejected", "reason": reason, "ended_at": time.time()}
        self._save(m)
        print(f"{b['judge']} batch {b['id']} was rejected by the provider: {reason}", flush=True)
        if self.rejected_streak(b["judge"]) >= 2:
            raise BatchesRejected(b["judge"], reason)

    def rejected_streak(self, judge_name: str) -> int:
        """Rejections in a row among this judge's finished batches, newest first."""
        ended = [
            b
            for b in self.manifest()["batches"]
            if b["judge"] == judge_name and b["status"] in ("collected", "rejected")
        ]
        ended.sort(key=lambda b: b.get("ended_at") or b.get("collected_at") or 0, reverse=True)
        n = 0
        for b in ended:
            if b["status"] != "rejected":
                break
            n += 1
        return n

    def progress(self) -> dict:
        """Per judge: batches done, batches still to finish (in flight plus planned), prompts labelled."""
        out = {}
        for name in self.judges:
            states = Counter(s for s, _ in self.outcomes(name).values())
            done = sum(
                1 for b in self.manifest()["batches"] if b["judge"] == name and b["status"] == "collected"
            )
            todo = self.live(name) + math.ceil(states["missing"] / self.batch_size)
            out[name] = {
                "done": done,
                "total": done + todo,
                "valid": states["valid"],
                "prompts": len(self.order),
            }
        return out

    def retry(self, judge_names: list[str]) -> dict:
        """One synchronous retry for each prompt whose batch reply was unusable."""
        todo = {
            name: [pid for pid, (state, _) in self.outcomes(name).items() if state == "needs_retry"]
            for name in judge_names
        }
        self.check({name: self.estimate_usd(name, ids, batch=False) for name, ids in todo.items() if ids})
        counts = Counter()
        for name, ids in todo.items():
            judge = self.judges[name]
            for pid in ids:
                reply = judge.label_one(pid, self.prompts[pid].text)
                self.claim()
                row = reply.to_row() | {"model": judge.model, "prompt_version": self.version, "attempt": 1}
                append_jsonl(self.retry_file(name), row)
                counts["valid" if _label(row, self.version) else "failed"] += 1
        return dict(counts)

    def status(self) -> dict:
        m, ledger = self.manifest(), self.ledger()
        judges = {}
        for name in self.judges:
            states = Counter(state for state, _ in self.outcomes(name).values())
            judges[name] = {s: states.get(s, 0) for s in STATES}
        batches = Counter(f"{b['judge']}:{b['status']}" for b in m["batches"])
        return {
            "prompt_version": self.version,
            "prompts": len(self.order),
            "judges": judges,
            "batches": dict(sorted(batches.items())),
            "spent_usd": {
                j: round(ledger.spent.get(j, 0.0), 4) for j in sorted({*self.judges, *ledger.spent})
            },
            "in_flight_estimate_usd": round(sum(ledger.in_flight.values()), 4),
            "cap_usd": self.cap,
            "judge_caps_usd": self.judge_caps,
            "budget_covers": [p.name for p in self.budget_folders()],
        }

    def build(self, judge_a: str, judge_b: str, path: Path | None = None) -> dict:
        """Combine both judges into labels.jsonl. Rows without two valid labels are kept, marked,
        with whatever the judge that did answer said."""
        oa, ob = self.outcomes(judge_a), self.outcomes(judge_b)
        rows, counts = [], Counter()
        for pid in self.order:
            p = self.prompts[pid]
            (sa, la), (sb, lb) = oa[pid], ob[pid]
            row = {"id": pid, "split": p.split, "type_hint": p.type_hint, "pool": p.pool}
            row["prompt_version"] = self.version
            if la and lb:
                row |= {"status": "ok"} | combine(la, lb)
            else:
                pending = {sa, sb} & {"in_flight", "needs_retry", "missing"}
                row |= {
                    "status": "pending" if pending else "failed",
                    "judge_states": {judge_a: sa, judge_b: sb},
                    **one_judge(la, "a"),
                    **one_judge(lb, "b"),
                }
            counts[row["status"]] += 1
            rows.append(row)
        write_jsonl_atomic(path or self.root / "labels.jsonl", rows)
        return dict(counts)


class BatchesRejected(RuntimeError):
    """Two batches in a row were refused as a whole by the provider."""

    def __init__(self, judge: str, reason: str):
        self.judge, self.reason = judge, reason
        super().__init__(f"{judge}: {reason}")


def percent(n: int, d: int) -> float:
    return round(100 * n / d, 2) if d else math.nan
