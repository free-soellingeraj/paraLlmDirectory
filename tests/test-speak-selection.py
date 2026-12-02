#!/usr/bin/env python3
"""Regression suite for Ctrl+b P (plugins/tts/speak-selection.py).

Runs entirely in scratch directories with a stub `afplay` and a stub voice, so
it never plays audio, never touches a live speak session, and needs no Kokoro.

Run: python3 tests/test-speak-selection.py
"""
import importlib.util
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRATCH = Path(tempfile.mkdtemp(prefix="speaksel-test-"))
TTS = SCRATCH / "tts"
RUN = SCRATCH / "run"
BIN = SCRATCH / "bin"
for d in (TTS, RUN, BIN):
    d.mkdir()
os.environ["SPEAKSEL_TTS_DIR"] = str(TTS)
os.environ["SPEAKSEL_RUN_DIR"] = str(RUN)

# afplay stub: log what it was asked to play, and whether narration was held
# (owner 77's pause file present) at that moment.
AFPLAY_LOG = SCRATCH / "afplay.log"
(BIN / "afplay").write_text(
    "#!/bin/sh\n"
    f'held=free; [ -e "{RUN}/77.pause" ] && held=held\n'
    f'printf "%s|%s\\n" "$(cat "$1")" "$held" >> "{AFPLAY_LOG}"\n'
    'sleep "${AFPLAY_SLEEP:-0.05}"\n')
(BIN / "afplay").chmod(0o755)
os.environ["PATH"] = f"{BIN}:{os.environ['PATH']}"

spec = importlib.util.spec_from_file_location(
    "speak_selection", ROOT / "plugins" / "tts" / "speak-selection.py")
ss = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ss)

PASS = FAIL = 0


def expect(cond, what):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  PASS  {what}")
    else:
        FAIL += 1
        print(f"  FAIL  {what}")


class StubVoice:
    """speak_loop's surface: one chunk per '|'-separated piece; synth writes the
    chunk's text into a temp 'audio' file after an optional per-chunk delay."""
    KOKORO_URL = "http://127.0.0.1:9"

    def __init__(self, delays=None):
        self.delays = delays or {}
        self.made = []

    def synth_chunks(self, text, first=None):
        # '|' for the direct read_aloud cases; sentence ends for main(), whose
        # text has been through speakable() (which rightly drops '|').
        return [c.strip() for c in re.split(r"\||(?<=\.) ", text) if c.strip()]

    def synth(self, chunk, engine):
        time.sleep(self.delays.get(chunk, 0))
        fd, p = tempfile.mkstemp(suffix=".wav", dir=SCRATCH)
        os.write(fd, chunk.encode())
        os.close(fd)
        self.made.append(p)
        return p


def played():
    try:
        return [l.split("|") for l in AFPLAY_LOG.read_text().splitlines()]
    except OSError:
        return []


def reset():
    ss.STOP.clear()
    for f in (AFPLAY_LOG, TTS / "stream.pane", ss.HOLD_FILE, ss.PID_FILE,
              ss.PAUSED_FILE):
        f.unlink(missing_ok=True)
    for f in RUN.glob("*"):
        f.unlink()


print("\nspeakable: terminal text in, the same words out")
cases = [
    ("The notarisation credential works, and\n  Apple's history check succeeds.",
     "The notarisation credential works, and Apple's history check succeeds.",
     "a hard-wrapped paragraph is rejoined, not paused at the wrap"),
    ("⏺ Both lanes have resumed\n  ⎿  Done",
     "Both lanes have resumed Done.",
     "Claude Code's bullet and tree glyphs are dropped"),
    ("Fixes:\n- the probe latch\n- the wake listener",
     "Fixes: the probe latch. the wake listener.",
     "each list item is its own sentence, so the voice pauses between them"),
    ("1. first step\n2. second step", "first step. second step.",
     "numbered items too"),
    ("**Bold** and `code` and ## heading", "Bold and code and heading.",
     "markdown marks are not read aloud"),
    ("│ voice │ am_michael │\n├───────┼────────┤", "voice am_michael.",
     "box-drawing borders and rules vanish"),
    ("one.\n\n\ntwo", "one. two.", "blank lines separate paragraphs"),
    ("  \n\n ⏺ \n", "", "chrome-only selection is nothing to read"),
]
for raw, want, what in cases:
    got = ss.speakable(raw)
    expect(got == want, f"{what}" + ("" if got == want else f"\n        got:  {got!r}\n        want: {want!r}"))

print("\npassword guard")
expect(ss.is_concealed(["public.utf8-plain-text", "org.nspasteboard.ConcealedType"]),
       "a concealed (password-manager) item is refused")
expect(ss.is_concealed(["com.agilebits.onepassword"]), "a 1Password item is refused")
expect(not ss.is_concealed(["public.utf8-plain-text", "public.html"]),
       "ordinary text is read")

print("\nspeak mode: hold the narration, give back only what we took")
reset()
expect(ss.hold_narration("77") and (RUN / "77.pause").exists() and ss.HOLD_FILE.exists(),
       "not paused -> reading pauses narration and records the hold")
ss.release_narration()
expect(not (RUN / "77.pause").exists() and not ss.HOLD_FILE.exists(),
       "reading over -> narration resumes")
reset()
(RUN / "77.pause").touch()
expect(not ss.hold_narration("77") and not ss.HOLD_FILE.exists(),
       "already paused by you -> no hold taken")
ss.release_narration()
expect((RUN / "77.pause").exists(), "...and your pause survives the reading")
reset()
ss.hold_narration("77")
(TTS / "77.stream").mkdir(exist_ok=True)
(TTS / "77.stream" / "paused").touch()          # you said "pause" mid-reading
ss.release_narration()
expect((RUN / "77.pause").exists() and not ss.HOLD_FILE.exists(),
       "'pause' said during the reading -> stays paused after it")
(TTS / "77.stream" / "paused").unlink()
reset()
ss.HOLD_FILE.write_text(str(RUN / "77.pause"))  # a reader that was SIGKILLed
(RUN / "77.pause").touch()
ss.release_narration()
expect(not (RUN / "77.pause").exists(), "a killed reader's hold is lifted by the next one")

print("\nread_aloud: synthesize ahead, play in order")
reset()
voice = StubVoice(delays={"one": 0.3, "two": 0.0, "three": 0.1})
n = ss.read_aloud(voice, "one | two | three", None)
expect([p[0] for p in played()] == ["one", "two", "three"] and n == 3,
       "a slow first chunk still plays first (synthesis is out of order, playback is not)")
expect(not any(os.path.exists(p) for p in voice.made), "every audio file is deleted")
reset()
(TTS / "77.stream").mkdir(exist_ok=True)
ss.read_aloud(StubVoice(), "send it now", "77")
expect((TTS / "77.stream" / "tts.speaking").read_text() == "send it now",
       "the text is published to the wake listener's echo guard")
reset()
voice = StubVoice(delays={c: 0.15 for c in "abcdefgh"})
threading.Timer(0.25, ss.STOP.set).start()
n = ss.read_aloud(voice, " | ".join("abcdefgh"), None)
time.sleep(0.4)                                   # let in-flight synths land
leftover = [p for p in voice.made if os.path.exists(p)]
expect(0 < n < 8, f"stop mid-reading ends it early ({n} of 8 played)")
expect(len(voice.made) <= n + ss.LOOKAHEAD + ss.SYNTH_WORKERS,
       f"lookahead is bounded ({len(voice.made)} synthesized for {n} played)")
expect(len(leftover) <= ss.SYNTH_WORKERS,
       "unplayed audio is cleaned up (bar at most one in-flight synth per worker)")
for p in leftover:
    os.unlink(p)
ss.STOP.clear()

print("\nmain: the whole reading, under speak mode")
reset()
(TTS / "stream.pane").write_text("77\n")
src = SCRATCH / "sel.txt"
src.write_text("⏺ First sentence.\n  Second sentence")
ss._sl = lambda: StubVoice()
ss.ensure_kokoro = lambda url, wait=0: True
ss.stop_oneshot = lambda: None
rc = ss.main(["--file", str(src)])
log = played()
expect(rc == 0 and [p[0] for p in log] == ["First sentence.", "Second sentence."],
       "the selection is cleaned and read in full" + ("" if rc == 0 and len(log) == 2 else f" (got {log})"))
expect(all(p[1] == "held" for p in log), "narration was held for every chunk")
expect(not (RUN / "77.pause").exists(), "and released afterwards")
expect(not ss.PID_FILE.exists(), "pid file removed")

print("\ntoggle and the pid guard")
reset()
dummy = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)",
                          "speak-selection"])
ss.PID_FILE.write_text(str(dummy.pid))
rc = ss.main(["--file", str(src)])
time.sleep(0.1)
expect(rc == 0 and dummy.poll() is not None and played() == [],
       "pressing the key during a reading stops it, and reads nothing new")
stranger = subprocess.Popen(["sleep", "30"])
ss.PID_FILE.write_text(str(stranger.pid))
expect(ss.main(["--stop"]) == 1 and stranger.poll() is None,
       "a reused pid that is not this script is never killed")
stranger.kill()
expect(ss.main(["--stop"]) == 1, "--stop with nothing running says so (exit 1)")

print("\npause and play: the wake listener's selection.paused")
reset()
os.environ["AFPLAY_SLEEP"] = "0.6"                 # long enough to cut mid-sentence
t = threading.Thread(target=ss.read_aloud, args=(StubVoice(), "one | two", None))
t.start()
time.sleep(0.25)                                   # "one" is playing
ss.PAUSED_FILE.touch()                             # you said "pause"
time.sleep(0.6)
expect([p[0] for p in played()] == ["one"],
       "'pause' cuts the sentence in progress, and nothing more plays")
ss.PAUSED_FILE.unlink()                            # you said "play"
t.join(5)
expect([p[0] for p in played()] == ["one", "one", "two"],
       "'play' replays the cut sentence from its start, then carries on")
os.environ["AFPLAY_SLEEP"] = "0.05"
reset()
ss.PAUSED_FILE.touch()
t = threading.Thread(target=ss.read_aloud, args=(StubVoice(), "a | b", None))
t.start()
time.sleep(0.3)
expect(played() == [], "nothing plays while paused")
ss.STOP.set()
t.join(2)
expect(not t.is_alive() and played() == [], "stopping a paused reading ends it, silently")
ss.STOP.clear()

print("\n--restart: 'read that' replaces a reading instead of toggling it off")
reset()
dummy = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)",
                          "speak-selection"])
ss.PID_FILE.write_text(str(dummy.pid))
ss.PAUSED_FILE.touch()                             # left by a reading stopped while paused
rc = ss.main(["--file", str(src), "--restart"])
expect(rc == 0 and dummy.poll() is not None
       and [p[0] for p in played()] == ["First sentence.", "Second sentence."],
       "the old reading is stopped and the new selection is read in full")
expect(not ss.PAUSED_FILE.exists(), "a stale pause does not hold the new reading")

subprocess.run(["rm", "-rf", str(SCRATCH)])
print(f"\n-----------------------------------------\npassed {PASS}   failed {FAIL}")
sys.exit(1 if FAIL else 0)
