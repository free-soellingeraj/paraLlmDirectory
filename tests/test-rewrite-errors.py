#!/usr/bin/env python3
"""Regression suite for speak_loop's `claude -p` calls (BUG-082).

Speak mode read "API Error: Haiku 5.5 can't help with this. Start a new session
to continue..." aloud as if it were narration. On any API error, a refusal
included, `claude -p` exits 1 and prints the error on STDOUT, and _claude read
stdout without looking at the exit code. The retry then asked the same Haiku
again, which refuses the same text again.

A stub `claude` on PATH plays each model's part, so this needs no network,
no account, and spends nothing.

Run: python3 tests/test-rewrite-errors.py
"""
import contextlib
import io
import os
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "prototype"))
os.environ.setdefault("SPEAKLOOP_SAY_VOICE", "Samantha")   # no `say` on CI

SCRATCH = tempfile.mkdtemp(prefix="rewrite-errors-")
CALLS = os.path.join(SCRATCH, "calls.log")
STUB = os.path.join(SCRATCH, "claude")
# STUB_<model> picks how that model behaves: ok | refuse | apierr0 | slow | empty
with open(STUB, "w") as f:
    f.write(f"""#!/bin/sh
model=""
while [ $# -gt 0 ]; do [ "$1" = "--model" ] && model="$2"; shift; done
cat >/dev/null
echo "$model" >> "{CALLS}"
eval "mode=\\${{STUB_$model:-ok}}"
case "$mode" in
  refuse)  echo "API Error: Haiku 5.5 can't help with this. Start a new session to continue."
           echo "How to reword it: https://code.claude.com/docs/en/errors"; exit 1 ;;
  apierr0) echo "API Error: Server error mid-response."; exit 0 ;;
  slow)    sleep 1; echo "$model was slow but finished." ;;
  empty)   exit 0 ;;
  *)       echo "Here's the narration: $model says the build passed." ;;
esac
""")
os.chmod(STUB, 0o755)
os.environ["PATH"] = f"{SCRATCH}:{os.environ['PATH']}"

import speak_loop as sl                                    # noqa: E402

PASS = FAIL = 0


def expect(cond, what, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  PASS  {what}")
    else:
        FAIL += 1
        print(f"  FAIL  {what}" + (f"\n        {detail}" if detail else ""))


def run(fn, *a, **kw):
    """-> (result, models called in order, what was logged)"""
    if os.path.exists(CALLS):
        os.unlink(CALLS)
    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        out = fn(*a, **kw)
    calls = open(CALLS).read().split() if os.path.exists(CALLS) else []
    return out, calls, err.getvalue()


def behave(**modes):
    for k in [k for k in os.environ if k.startswith("STUB_")]:
        del os.environ[k]
    for model, mode in modes.items():
        os.environ[f"STUB_{model}"] = mode


TEXT = "Merged PR 108; `clone_remote` now picks the repo's real remote."

print("\nan error is never narration")
behave(haiku="refuse", sonnet="refuse")
out, calls, log = run(sl.rewrite, TEXT, "haiku")
expect(out == "", "both models refuse -> nothing to speak", f"got {out!r}")
expect("API Error" not in out and "can't help" not in out,
       "the refusal text is never returned as narration")
expect("haiku: API Error: Haiku 5.5 can't help with this" in log,
       "...but the CLI's own error line is in the speak-loop log", log)

behave(haiku="apierr0", sonnet="refuse")
out, calls, log = run(sl.rewrite, TEXT, "haiku")
expect(out == "", "'API Error' on stdout with exit 0 is still an error", f"got {out!r}")

behave(haiku="empty", sonnet="empty")
out, calls, log = run(sl.rewrite, TEXT, "haiku")
expect(out == "" and "empty output" in log, "empty output is a failure, and logged as one")

print("\na refusal retries on the fallback model, not the same one")
behave(haiku="refuse")
out, calls, log = run(sl.rewrite, TEXT, "haiku")
expect(out == "sonnet says the build passed.",
       "Haiku refuses -> Sonnet's narration is spoken (preamble stripped)", f"got {out!r}")
expect(calls == ["haiku", "sonnet"], "one try on each, in that order", f"calls {calls}")
expect("retrying on sonnet" in log, "the switch is logged", log)

behave(haiku="refuse")
out, calls, _ = run(sl.rewrite, TEXT, "haiku", fallback="haiku")
expect(calls == ["haiku", "haiku"] and out == "",
       "fallback set to the same model -> a plain retry", f"calls {calls}")

behave(sonnet="refuse")
out, calls, _ = run(sl.rewrite, TEXT, "sonnet")
expect(calls == ["sonnet", "sonnet"],
       "narrating on sonnet already -> no pointless switch, just the retry", f"calls {calls}")

print("\na timeout retries the same model with more time (unchanged)")
behave(haiku="slow")
out, calls, log = run(sl.rewrite, TEXT, "haiku", timeout=0.3, retry_timeout=5)
expect(calls == ["haiku", "haiku"] and out == "haiku was slow but finished.",
       "timeout -> haiku again, given longer", f"calls {calls}, out {out!r}")
expect("haiku: timeout" in log, "the timeout is logged", log)

print("\nthe happy path is one call")
behave()
out, calls, log = run(sl.rewrite, TEXT, "haiku")
expect(out == "haiku says the build passed." and calls == ["haiku"] and log == "",
       "a clean rewrite: one call, nothing logged", f"calls {calls}, log {log!r}")

print("\nrecap: same rules for errors, but it stays on its model")
behave(sonnet="refuse")
out, calls, _ = run(sl.recap, "You: hi\nAgent: hello", "sonnet")
expect(out == "" and calls == ["sonnet", "sonnet"],
       "a refused recap retries sonnet once, then gives up silently", f"calls {calls}, out {out!r}")
behave()
out, calls, _ = run(sl.recap, "You: hi\nAgent: hello", "sonnet")
expect(out == "sonnet says the build passed.", "a clean recap comes through", f"got {out!r}")

shutil.rmtree(SCRATCH, ignore_errors=True)
print(f"\n-----------------------------------------\npassed {PASS}   failed {FAIL}")
sys.exit(1 if FAIL else 0)
