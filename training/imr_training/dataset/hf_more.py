"""Adapters added for the v2 types (owner's 24-type list, 2026-11-27).

Translation, summarisation, extraction and classification, agent commands, medical questions and
everyday factual queries. The content is human-written; where a source holds content without an
instruction (a sentence, a bill), `wrap.py` adds a one-line framing such as "Translate this into
German:". Licences are in `sources.py`.
"""

from __future__ import annotations

import gzip
import json
import random

from . import hub
from .hf_sources import _list, cap, rec
from .wrap import wrap

MAIN = "main"
MAX_DOC = 5600  # the build drops prompts over 6,000 characters; leave room for the instruction

# ---------------------------------------------------------------- translation

NTREX_LANGS = {  # NTREX-128 column -> language name used in the prompt
    "fra_Latn": "French",
    "deu_Latn": "German",
    "spa_Latn": "Spanish",
    "ita_Latn": "Italian",
    "por_Latn": "Portuguese",
    "nld_Latn": "Dutch",
    "pol_Latn": "Polish",
    "tur_Latn": "Turkish",
    "rus_Cyrl": "Russian",
    "ukr_Cyrl": "Ukrainian",
    "arb_Arab": "Arabic",
    "heb_Hebr": "Hebrew",
    "hin_Deva": "Hindi",
    "ben_Beng": "Bengali",
    "zho_Hans": "Chinese",
    "jpn_Jpan": "Japanese",
    "kor_Hang": "Korean",
    "vie_Latn": "Vietnamese",
    "ind_Latn": "Indonesian",
    "swa_Latn": "Swahili",
    "ell_Grek": "Greek",
    "swe_Latn": "Swedish",
    "fin_Latn": "Finnish",
    "ces_Latn": "Czech",
}


def ntrex(rng: random.Random):
    """NTREX-128: news sentences professionally translated from English. Rows are in document order.

    Single sentences (L1 short, L2 long), runs of 3 sentences (L3) and of 7 (L4). Two in three go
    from English into another language; the rest come into English from that language.
    """
    rows = hub.table("mteb/NTREX", "test.parquet", revision=MAIN)
    langs = sorted(NTREX_LANGS)
    out = []

    def add(i: int, n: int, level: str) -> None:
        col = rng.choice(langs)
        if rng.random() < 2 / 3:
            text = " ".join(rows[j]["eng_Latn"].strip() for j in range(i, i + n))
            prompt, extra = wrap("translate", text, rng, lang=NTREX_LANGS[col]), {}
        else:
            text = " ".join(rows[j][col].strip() for j in range(i, i + n))
            prompt, extra = wrap("translate", text, rng, lang="English"), {"any_language": True}
        out.append(
            rec(
                prompt,
                "translation",
                level,
                f"{i}+{n}:{col}",
                "https://github.com/MicrosoftTranslator/NTREX",
                **extra,
            )
        )

    for i in range(len(rows)):
        add(i, 1, "L1" if len(rows[i]["eng_Latn"]) < 90 else "L2")
    for i in range(0, len(rows) - 3, 3):
        add(i, 3, "L3")
    for i in range(0, len(rows) - 7, 7):
        add(i, 7, "L4")
    return cap(out, rng)


# ---------------------------------------------------------------- summarization


def billsum(rng: random.Random):
    """US Congress and California bills (CC0). Short bills L3, long ones L4."""
    out = []
    for f in ("data/test-00000-of-00001.parquet", "data/ca_test-00000-of-00001.parquet"):
        for i, r in enumerate(hub.table("FiscalNote/billsum", f, ["text", "title"], revision=MAIN)):
            text = r["text"].strip()
            if not 1200 <= len(text) <= MAX_DOC:
                continue
            level = "L3" if len(text) < 4000 else "L4"
            out.append(
                rec(
                    wrap("summarise", text, rng),
                    "summarization",
                    level,
                    f"{f.split('/')[-1].split('-')[0]}-{i}",
                    "https://huggingface.co/datasets/FiscalNote/billsum",
                    title=r.get("title"),
                )
            )
    return cap(out, rng)


# ---------------------------------------------------------------- extraction_classification


def banking77(rng: random.Random):
    """Banking77: real-style customer messages to a bank; asked to classify the intent (L1)."""
    out = []
    for split in ("train", "test"):
        for i, r in enumerate(
            hub.table("PolyAI/banking77", f"data/{split}-00000-of-00001.parquet", revision=MAIN)
        ):
            out.append(
                rec(
                    wrap("classify_intent", r["text"], rng, domain="banking"),
                    "extraction_classification",
                    "L1",
                    f"{split}-{i}",
                    "https://huggingface.co/datasets/PolyAI/banking77",
                )
            )
    return cap(out, rng, 700)


def clinc(rng: random.Random):
    """CLINC150: assistant queries over 150 intents plus out-of-scope ones; classify the intent (L1, L2)."""
    out = []
    for split in ("train", "validation", "test"):
        for i, r in enumerate(
            hub.table("clinc/clinc_oos", f"plus/{split}-00000-of-00001.parquet", revision=MAIN)
        ):
            level = "L2" if rng.random() < 0.3 else "L1"
            out.append(
                rec(
                    wrap("classify_intent", r["text"], rng, domain="virtual assistant"),
                    "extraction_classification",
                    level,
                    f"{split}-{i}",
                    "https://github.com/clinc/oos-eval",
                )
            )
    return cap(out, rng, 700)


def few_nerd(rng: random.Random):
    """Few-NERD: Wikipedia sentences. Coarse entities from one sentence (L2), fine-grained over 3 (L3)
    or 6 sentences (L4)."""
    rows = hub.table(
        "DFKI-SLT/few-nerd", "supervised/test-00000-of-00001.parquet", ["id", "tokens"], revision=MAIN
    )
    sents = [" ".join(_list(r["tokens"])) for r in rows]
    sents = [s.replace(" ,", ",").replace(" .", ".").replace("( ", "(").replace(" )", ")") for s in sents]
    out = []
    for i, s in enumerate(sents):
        if len(s) > 60:
            out.append(
                rec(
                    wrap("extract_entities", s, rng),
                    "extraction_classification",
                    "L2",
                    f"s{i}",
                    "https://ningding97.github.io/fewnerd/",
                )
            )
    for n, level in ((3, "L3"), (6, "L4")):
        for i in range(0, len(sents) - n, n):
            out.append(
                rec(
                    wrap("extract_entities_fine", " ".join(sents[i : i + n]), rng),
                    "extraction_classification",
                    level,
                    f"p{n}-{i}",
                    "https://ningding97.github.io/fewnerd/",
                )
            )
    return cap(out, rng)


def billsum_extract(rng: random.Random):
    """California bills: pull structured fields out of a long legal text (L4, L5 when asked for JSON)."""
    out = []
    rows = hub.table("FiscalNote/billsum", "data/train-00000-of-00001.parquet", ["text"], revision=MAIN)
    for i in rng.sample(range(len(rows)), min(4000, len(rows))):
        text = rows[i]["text"].strip()
        if not 2000 <= len(text) <= MAX_DOC:
            continue
        kind, level = ("extract_doc_json", "L5") if rng.random() < 0.5 else ("extract_doc", "L4")
        out.append(
            rec(
                wrap(kind, text, rng),
                "extraction_classification",
                level,
                f"train-{i}",
                "https://huggingface.co/datasets/FiscalNote/billsum",
            )
        )
    return cap(out, rng, 700)


# ---------------------------------------------------------------- agent_tool_use


def snips(rng: random.Random):
    """SNIPS: commands people gave a voice assistant (play, book, add to playlist, weather)."""
    out = []
    for split in ("train", "test"):
        for i, r in enumerate(
            hub.table("benayas/snips", f"data/{split}-00000-of-00001.parquet", revision=MAIN)
        ):
            out.append(
                rec(
                    r["text"].strip(),
                    "agent_tool_use",
                    "L1",
                    f"{split}-{i}",
                    "https://github.com/sonos/nlu-benchmark",
                    intent=r.get("category"),
                )
            )
    return cap(out, rng, 900)


def massive(rng: random.Random):
    """MASSIVE (English): spoken commands to an assistant (alarms, calendar, smart home, email)."""
    out = []
    for split in ("train", "validation", "test"):
        path = hub.download("mteb/amazon_massive_intent", f"{split}/en.json.gz", revision=MAIN)
        if path is None:
            continue
        with gzip.open(path, "rt", encoding="utf-8") as f:
            for line in f:
                r = json.loads(line)
                text = r["text"].strip()
                level = "L2" if len(text.split()) >= 10 else "L1"
                out.append(
                    rec(
                        text,
                        "agent_tool_use",
                        level,
                        f"{split}-{r['id']}",
                        "https://github.com/alexa/massive",
                        intent=r.get("label"),
                    )
                )
    return cap(out, rng, 900)


MIND2WEB = "osunlp/Multimodal-Mind2Web"


def mind2web(rng: random.Random):
    """Mind2Web: web tasks people wrote for real sites. Level from the number of recorded actions."""
    paths = hub.files(MIND2WEB, "data/*.parquet", revision=MAIN)
    tasks: dict[str, dict] = {}
    for r in hub.scan(paths, ["annotation_id", "confirmed_task", "website", "domain", "action_reprs"]):
        aid = r.get("annotation_id")
        if aid and aid not in tasks and r.get("confirmed_task"):
            tasks[aid] = r
    out = []
    for aid in sorted(tasks):
        r = tasks[aid]
        steps = len(_list(r.get("action_reprs")))
        level = "L2" if steps <= 4 else "L3" if steps <= 9 else "L4"
        task = r["confirmed_task"].strip()
        text = task if rng.random() < 0.5 else f"On {r['website']}: {task[0].lower() + task[1:]}"
        out.append(
            rec(
                text,
                "agent_tool_use",
                level,
                aid,
                "https://osu-nlp-group.github.io/Mind2Web/",
                website=r.get("website"),
                domain=r.get("domain"),
            )
        )
    return out


# ---------------------------------------------------------------- medical_health


def pubmedqa(rng: random.Random):
    """PubMedQA (expert-labelled): research questions, half with the abstract (L4), half alone (L3)."""
    out = []
    for r in hub.table("qiaojin/PubMedQA", "pqa_labeled/train-00000-of-00001.parquet", revision=MAIN):
        ctx = r["context"]
        if isinstance(ctx, str):
            import ast

            ctx = ast.literal_eval(ctx)
        parts = list((ctx or {}).get("contexts") or [])
        q = r["question"].strip()
        if parts and rng.random() < 0.5:
            text, level = f"{q}\n\nContext:\n" + "\n\n".join(parts), "L4"
        else:
            text, level = q, "L3"
        out.append(
            rec(text, "medical_health", level, r["pubid"], f"https://pubmed.ncbi.nlm.nih.gov/{r['pubid']}/")
        )
    return out


def medquad(rng: random.Random):
    """MedQuAD: consumer health questions from NIH sites (symptoms, causes, treatment). L1, L2."""
    out = []
    rows = hub.table(
        "lavita/MedQuAD",
        "data/train-00000-of-00001-e36383d177026d53.parquet",
        ["question_id", "question", "question_type", "document_url"],
        revision=MAIN,
    )
    for r in rows:
        q = (r.get("question") or "").strip()
        if not q:
            continue
        level = "L1" if r.get("question_type") in ("information", "symptoms", "causes") else "L2"
        out.append(rec(q, "medical_health", level, r["question_id"], r.get("document_url") or ""))
    return cap(out, rng, 900)


# ---------------------------------------------------------------- general_knowledge


def natural_questions(rng: random.Random):
    """Natural Questions: real queries people typed into Google (L1)."""
    rows = hub.table(
        "sentence-transformers/natural-questions",
        "pair/train-00000-of-00001.parquet",
        ["query"],
        revision=MAIN,
    )
    out = []
    for i in rng.sample(range(len(rows)), min(5000, len(rows))):
        q = rows[i]["query"].strip()
        if len(q) >= 12:
            q = q[0].upper() + q[1:] + ("" if q.endswith("?") else "?")
            out.append(
                rec(q, "general_knowledge", "L1", i, "https://ai.google.com/research/NaturalQuestions")
            )
    return out
