#!/bin/sh
# Run Claude Code through the proxy on 3 prompts (easy, medium, hard) and show where each one went.
#
#   ./test_proxy.sh                 uses port 4799
#   ./test_proxy.sh --port 4800
#
# Uses your normal Claude Code sign-in: on a subscription this costs nothing extra; on an API key, a few
# cents. The proxy gets its own empty state folder, so `imr off` or a pin elsewhere does not affect the
# test, and it is stopped at the end. Your routing settings are used as they are.
#
# The model is private on Hugging Face until the library ships, so the first run needs a read token:
# `hf auth login`, or HF_TOKEN=... in .env (only that one line is read; no other key is passed on).
set -eu
cd "$(dirname "$0")"

PY=.venv/bin/python
PORT=4799
[ "${1:-}" = "--port" ] && [ -n "${2:-}" ] && PORT=$2
URL="http://127.0.0.1:$PORT"
die() { echo "test_proxy: FAIL $*" >&2; exit 1; }

[ -x "$PY" ] || die "no .venv; run ./setup.sh"
"$PY" -c "import intelligent_model_router.proxy" 2>/dev/null \
  || die "the library is not installed; run: .venv/bin/python -m pip install -e python"
command -v claude >/dev/null || die "Claude Code (claude) is not on PATH"
command -v curl >/dev/null || die "curl is not on PATH"

if [ -z "${HF_TOKEN:-}" ] && [ -f .env ]; then
  token=$(sed -n 's/^HF_TOKEN=//p' .env | tail -n 1)
  [ -n "$token" ] && export HF_TOKEN="$token"
  unset token
fi

WORK=$(mktemp -d "${TMPDIR:-/tmp}/imr-test-proxy.XXXXXX")
PROXY_PID=""
cleanup() {
  [ -n "$PROXY_PID" ] && kill "$PROXY_PID" 2>/dev/null && wait "$PROXY_PID" 2>/dev/null
  rm -rf "$WORK"
}
trap cleanup EXIT
trap 'exit 130' INT TERM

# What the proxy says about itself: `status FIELD` prints one field, `status last` the newest decision.
status() {
  "$PY" - "$URL" "$1" <<'EOF'
import json, sys, urllib.request
url, what = sys.argv[1], sys.argv[2]
data = json.load(urllib.request.urlopen(f"{url}/_imr/status", timeout=5))
if what == "last":
    recent = data.get("recent") or []
    if recent:
        last = recent[-1]
        print(f"{last['line']}\n         why: {last.get('reason') or '-'}")
    print(len(recent), file=sys.stderr)
elif what == "loaded":
    print("yes" if data.get("model_loaded") else ("problem: " + data["model_problem"]) if data.get("model_problem") else "no")
else:
    value = data.get(what)
    print(", ".join(value) or "none" if isinstance(value, list) else value)
EOF
}

echo "==> Starting the proxy on $URL"
IMR_STATE_HOME="$WORK/state" "$PY" -m intelligent_model_router.proxy --port "$PORT" -v >"$WORK/proxy.log" 2>&1 &
PROXY_PID=$!
i=0
until curl -fs "$URL/_imr/health" >/dev/null 2>&1; do
  kill -0 "$PROXY_PID" 2>/dev/null || { cat "$WORK/proxy.log" >&2; die "the proxy did not start (above)"; }
  i=$((i + 1)); [ "$i" -le 100 ] || die "the proxy did not answer within 10 s"
  sleep 0.1
done
echo "OK   proxy   listening, profile $(status profile), sending on to $(status upstream)"

echo "==> Loading the model (the first time downloads about 840 MB)"
i=0
while :; do
  loaded=$(status loaded 2>/dev/null) || { cat "$WORK/proxy.log" >&2; die "the proxy stopped (above)"; }
  case $loaded in
    yes) break ;;
    problem:*) die "the model cannot be loaded: ${loaded#problem: }" ;;
  esac
  i=$((i + 1)); [ "$i" -le 900 ] || die "the model did not load within 15 minutes"
  sleep 1
done
echo "OK   model   loaded"

EASY="What is the capital of France? Answer in one word."
MEDIUM="Why might a React component render twice in development but once in production? Answer briefly."
HARD="Design a multi-region, strongly consistent key-value store: which consensus protocol, where leaders live, how reads stay fast during a region outage, and the main trade-off. Answer in at most six sentences, without using tools."

FAILED=0
n=0
for level in easy medium hard; do
  case $level in easy) prompt=$EASY ;; medium) prompt=$MEDIUM ;; hard) prompt=$HARD ;; esac
  n=$((n + 1))
  echo "==> Prompt $n ($level): $prompt"
  code=0
  (cd "$WORK" && ANTHROPIC_BASE_URL="$URL" claude -p "$prompt" >"$WORK/answer.txt" 2>"$WORK/claude.err") || code=$?
  if [ "$code" -ne 0 ] || [ ! -s "$WORK/answer.txt" ]; then
    echo "FAIL claude exited with $code:" >&2
    tail -n 20 "$WORK/claude.err" >&2
    FAILED=1
    continue
  fi
  echo "     answer: $(head -c 300 "$WORK/answer.txt" | tr '\n' ' ')"
  decisions=$(status last 2>&1 >"$WORK/last.txt" | tail -n 1)
  if [ "$decisions" -ge "$n" ] 2>/dev/null; then
    echo "     routed: $(cat "$WORK/last.txt")"
  else
    echo "FAIL the proxy did not route this prompt (the request went on unchanged)" >&2
    FAILED=1
  fi
done

echo "==> What the proxy noticed"
unavailable=$(status unavailable)
[ "$unavailable" = "none" ] || echo "     not available on this account (fell back): $unavailable"
grep -v "^imr proxy on\|^Start Claude Code\|^imr: a prompt goes to" "$WORK/proxy.log" | tail -n 20 >"$WORK/notes.txt" || true
if [ -s "$WORK/notes.txt" ]; then sed 's/^/     /' "$WORK/notes.txt"; else echo "     nothing unusual"; fi

if [ "$FAILED" -eq 0 ]; then
  echo "==> PASS: Claude Code works through the proxy and each prompt was routed."
  echo "    With the default settings (balanced): easy -> haiku, medium -> sonnet, hard -> fable, or opus"
  echo "    when fable is not on your plan. Other settings give other models; each 'why' line says which."
else
  echo "==> FAIL: see above. The proxy's log is printed above; it never holds prompts or keys." >&2
  exit 1
fi
