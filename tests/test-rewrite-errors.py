#!/usr/bin/env python3
"""Regression suite for speak_loop's `claude -p` calls (BUG-082, BUG-083).

BUG-082: speak mode read "API Error: Haiku 5.5 can't help with this. Start a new
session to continue..." aloud as narration. `claude -p` reports a refusal as its
result and exits 1, and _claude never looked at the exit code.

BUG-083: why Haiku refused. A bare `claude -p` loaded the user's whole Claude
Code setup (CLAUDE.md, skills, plugins, hooks, MCP servers: ~80K tokens), and
Haiku 5.5's reasoning-extraction safeguard refused the narration request in
that context. The narrator now runs with none of it, and reads the JSON result
so a mid-stream safety stop (which exits 0 with the model's apology as the
result) is caught too.

A stub `claude` on PATH plays each model's part, so this needs no network,
no account, and spends nothing.

Run: python3 tests/test-rewrite-errors.py
"""
import contextlib
import io
import json
import os
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "prototype"))
os.environ.setdefault("SPEAKLOOP_SAY_VOICE", "Samantha")   # no `say` on CI

SCRATCH = tempfile.mkdtemp(prefix="rewrite-errors-")
CALLS = os.path.join(SCRATCH, "calls.log")
ARGS = os.path.join(SCRATCH, "args.json")
STUB = os.path.join(SCRATCH, "claude")
# STUB_<model> picks how that model behaves:
#   ok | refuse | erroronzero | safetystop | notjson | slow | empty
with open(STUB, "w") as f:
    f.write(f"""#!{sys.executable}
import json, os, sys, time
argv = sys.argv[1:]
model = argv[argv.index("--model") + 1]
sys.stdin.read()
open({CALLS!r}, "a").write(model + "\\n")
json.dump(argv, open({ARGS!r}, "w"))
mode = os.environ.get("STUB_" + model, "ok")
def result(text, **kw):
    d = dict(type="result", is_error=False, safety_stops=0, stop_reason="end_turn",
             result=text)
    d.update(kw)
    print(json.dumps(d))
if mode == "refuse":
    result("API Error: Haiku 5.5 can't help with this. Start a new session to "
           "continue.\\n\\nIt looked like a request for Claude's internal reasoning.",
           **{{"is_error": True, "stop_reason": "refusal", "safety_stops": 2}})
    sys.exit(1)
if mode == "erroronzero":
    result("API Error: Server error mid-response.", is_error=True)
elif mode == "safetystop":
    result("I can't continue that narration, so I won't finish the earlier answer.",
           safety_stops=1)
elif mode == "notjson":
    print("There's an issue with the selected model (" + model + ").")
    sys.exit(1)
elif mode == "slow":
    time.sleep(1)
    result(model + " was slow but finished.")
elif mode == "empty":
    result("")
else:
    result("Here's the narration: " + model + " says the build passed.")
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


def last_args():
    return json.load(open(ARGS))


def flag(args, name):
    """The value after `name`, or None if the flag is absent."""
    return args[args.index(name) + 1] if name in args else None


TEXT = "Merged PR 108; `clone_remote` now picks the repo's real remote."

print("\nthe narrator runs with none of your Claude Code setup (BUG-083)")
behave()
run(sl.rewrite, TEXT, "haiku")
a = last_args()
expect("--safe-mode" in a, "--safe-mode: no CLAUDE.md, skills, plugins, hooks or MCP servers", a)
expect(flag(a, "--tools") == "", "--tools '': no tools", a)
expect(flag(a, "--system-prompt") == sl.NARRATOR_SYSTEM,
       "its own system prompt instead of Claude Code's", a)
expect(flag(a, "--output-format") == "json", "JSON result, so safety stops are visible", a)
expect("--no-session-persistence" in a, "no session file per narration", a)
expect(flag(a, "--effort") == "low", "rewrite effort is low, not the global setting", a)
run(sl.recap, "You: hi\nAgent: hello", "sonnet")
expect(flag(last_args(), "--effort") == "medium", "recap effort is medium", last_args())

print("\nan error is never narration (BUG-082)")
behave(haiku="refuse", sonnet="refuse")
out, calls, log = run(sl.rewrite, TEXT, "haiku")
expect(out == "", "both models refuse -> nothing to speak", f"got {out!r}")
expect("haiku: refused: API Error: Haiku 5.5 can't help with this" in log,
       "...and the CLI's own message is in the speak-loop log", log)

behave(haiku="safetystop", sonnet="safetystop")
out, calls, log = run(sl.rewrite, TEXT, "haiku")
expect(out == "", "a mid-stream safety stop exits 0, but its apology is not narration",
       f"got {out!r}")
expect("safety stop" in log, "...and it is logged as one", log)

behave(haiku="erroronzero", sonnet="erroronzero")
out, calls, log = run(sl.rewrite, TEXT, "haiku")
expect(out == "", "is_error with exit 0 is still an error", f"got {out!r}")

behave(haiku="notjson", sonnet="notjson")
out, calls, log = run(sl.rewrite, TEXT, "haiku")
expect(out == "" and "issue with the selected model" in log,
       "a CLI failure before any JSON is an error, with its line logged", log)

behave(haiku="empty", sonnet="empty")
out, calls, log = run(sl.rewrite, TEXT, "haiku")
expect(out == "" and "empty output" in log, "empty output is a failure, and logged as one")

print("\na refusal or safety stop retries on the fallback model, not the same one")
behave(haiku="refuse")
out, calls, log = run(sl.rewrite, TEXT, "haiku")
expect(out == "sonnet says the build passed.",
       "Haiku refuses -> Sonnet's narration is spoken (preamble stripped)", f"got {out!r}")
expect(calls == ["haiku", "sonnet"], "one try on each, in that order", f"calls {calls}")
expect("retrying on sonnet" in log, "the switch is logged", log)

behave(haiku="safetystop")
out, calls, _ = run(sl.rewrite, TEXT, "haiku")
expect(out == "sonnet says the build passed." and calls == ["haiku", "sonnet"],
       "a safety stop also goes to the fallback", f"calls {calls}, out {out!r}")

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
