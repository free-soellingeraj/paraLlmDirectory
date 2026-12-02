#!/usr/bin/env python3
"""speak-selection.py — Ctrl+b P: read what you just selected, aloud.

Select text any way you like, then press Ctrl+b P. Every way of selecting ends
up on the macOS clipboard:

  * a drag in a Claude Code pane — Claude Code tracks the mouse itself, so tmux
    never sees the drag, but it copies on select (its `copyOnSelect`, on by
    default);
  * a drag in any other pane — tmux copy mode, piped to pbcopy by install.sh's
    copy-command;
  * Option+drag and Cmd+C — iTerm2's own selection.

So the clipboard is the one source that sees them all, and this reads it
VERBATIM in the speak-mode voice (Kokoro, falling back to `say`). Nothing is
summarized or rewritten: you chose exactly what you want to hear. Only the
terminal chrome a selection drags along is dropped — bullets, box borders,
markdown marks, hard line wraps.

    speak-selection.py [--pane %N]              toggle: read the clipboard, or stop
    speak-selection.py --restart [--pane %N]    stop any reading, read the clipboard
    speak-selection.py --file PATH [--pane %N]  read a file instead
    speak-selection.py --stop                   stop; exit 0 only if one was running

One reading at a time, machine-wide. Ctrl+b P again, or Ctrl+b p, stops it. In
speak mode, saying "read that" starts one (--restart), and "pause" / "play" /
"cancel" control it: the wake listener pauses it by creating selection.paused,
and dictation pauses it the same way so the mic does not record it.

A clipboard item a password manager marks concealed is never read: pressing the
key with a copied password still on the clipboard must not say it out loud.

Speak mode (Ctrl+b o) owns the audio while it is on, so a reading HOLDS the
narration through the speak loop's own pause file and lets go when it ends. If
narration was already paused by you, it stays paused: the hold only ever lifts
a pause it created itself (or one the listener handed it, to lift afterwards).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import signal
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
# Overridable only so the tests can run against a scratch directory.
TTS_DIR = Path(os.environ.get("SPEAKSEL_TTS_DIR", "/tmp/para-llm-tts"))
SPEAK_RUN = Path(os.environ.get("SPEAKSEL_RUN_DIR", "/tmp/para-speakloop"))
PID_FILE = TTS_DIR / "selection.pid"
# Which speak-loop pause file this process created, if any — written BEFORE the
# pause file, so a successor can lift a hold left by a reader that was killed.
HOLD_FILE = TTS_DIR / "selection.hold"
LOG_FILE = TTS_DIR / "selection.log"
# While this exists the reading is paused. The wake listener owns it ("pause",
# "play", dictation); a reading clears a stale one when it starts.
PAUSED_FILE = TTS_DIR / "selection.paused"

MAX_CHARS = int(os.environ.get("TTS_SELECTION_MAX_CHARS", "20000"))
# Kokoro serves 3 requests at once; leave one for the speak loop.
SYNTH_WORKERS = 2
# Chunks synthesized ahead of the one playing. Enough to hide synthesis
# latency, few enough that a long selection does not fill /tmp with audio.
LOOKAHEAD = 3
KOKORO_WAIT = float(os.environ.get("TTS_SELECTION_KOKORO_WAIT", "12"))
# Opening chunk, in characters. You pressed a key and are waiting for the first
# word, so it is cut shorter than speak mode's 240: a whole 170-char selection
# in one chunk measured 6.6s of silence before anything played. Later chunks
# keep speak_loop's larger size, synthesizing while the first one plays.
FIRST_CHARS = int(os.environ.get("TTS_SELECTION_FIRST_CHARS", "90"))

# Pasteboard types that mean "do not show or speak this" — the nspasteboard.org
# convention 1Password, Bitwarden, KeePassXC and others follow for secrets.
CONCEALED_TYPES = ("org.nspasteboard.ConcealedType",
                   "org.nspasteboard.TransientType",
                   "com.agilebits.onepassword")

STOP = threading.Event()


def _sl():
    """speak_loop, imported only on the reading path: it is what makes the
    voice identical to narration (same daemon, voice, rate and `say` fallback),
    but importing it costs a `say -v ?` scan that --stop does not need."""
    sys.path.insert(0, str(ROOT / "prototype"))
    import speak_loop
    return speak_loop


# --- text -------------------------------------------------------------------

# Terminal chrome a selection drags along: Claude Code's bullets and tree
# glyphs, status ticks, and the whole box-drawing block (borders, rules,
# tables). Read aloud they are noise, and never what you meant to hear.
_CHROME = re.compile(r"[⏺⎿●○◦•▪▸▹►▶✓✔✗✘✻✳─-╿]")
_ITEM = re.compile(r"^(?:[-*+]|\d+[.)])\s")
_MD = re.compile(r"[`*#|>~]+")


def speakable(raw: str) -> str:
    """Terminal text -> one speakable string, words unchanged.

    A terminal hard-wraps at the pane width, so a selected paragraph arrives
    as several lines; joined naively the voice pauses at every wrap, and kept
    as-is it runs list items together. So: a blank line or a list item starts
    a new paragraph, lines within one are joined, and each paragraph is closed
    with a full stop if it lacks one — that stop is what makes the voice pause
    between bullets instead of reading them as one long sentence.
    """
    paras, cur = [], []
    for line in raw.replace("\r", "").split("\n"):
        s = _CHROME.sub(" ", line).strip()
        if not s or _ITEM.match(s):
            if cur:
                paras.append(" ".join(cur))
                cur = []
            if not s:
                continue
            s = _ITEM.sub("", s, count=1)
        cur.append(s)
    if cur:
        paras.append(" ".join(cur))
    out = []
    for p in paras:
        p = " ".join(_MD.sub("", p).split())
        if not p:
            continue
        if p[-1] not in ".!?:;,":
            p += "."
        out.append(p)
    return " ".join(out)


# --- where the text comes from ----------------------------------------------

def clipboard_types() -> list[str]:
    script = ('ObjC.import("AppKit");'
              'JSON.stringify(ObjC.deepUnwrap($.NSPasteboard.generalPasteboard.types))')
    try:
        out = subprocess.run(["osascript", "-l", "JavaScript", "-e", script],
                             capture_output=True, text=True, timeout=5).stdout
        return json.loads(out or "[]") or []
    except Exception:
        return []


def is_concealed(types: list[str]) -> bool:
    return any(t in CONCEALED_TYPES for t in types)


def read_clipboard() -> str:
    try:
        return subprocess.run(["pbpaste"], capture_output=True, text=True,
                              timeout=5).stdout
    except Exception:
        return ""


# --- tmux -------------------------------------------------------------------

def tmux(*args: str) -> None:
    subprocess.run(["tmux", *args], stdout=subprocess.DEVNULL,
                   stderr=subprocess.DEVNULL)


def say_status(pane: str, text: str) -> None:
    tmux("display-message", *(["-t", pane] if pane else []), text)


# --- one reading at a time ----------------------------------------------------

def running_pid() -> int | None:
    try:
        pid = int(PID_FILE.read_text().strip())
    except (OSError, ValueError):
        return None
    if pid == os.getpid():
        return None
    try:
        os.kill(pid, 0)
    except OSError:
        return None
    # PIDs are reused; only trust one that is still this script.
    cmd = subprocess.run(["ps", "-o", "command=", "-p", str(pid)],
                         capture_output=True, text=True).stdout
    return pid if "speak-selection" in cmd else None


def stop_running(wait: float = 3.0) -> bool:
    """Stop a reading in progress. True if there was one."""
    pid = running_pid()
    if pid is None:
        return False
    try:
        os.kill(pid, signal.SIGTERM)
    except OSError:
        return False
    deadline = time.monotonic() + wait
    while time.monotonic() < deadline:
        try:
            os.kill(pid, 0)
        except OSError:
            break
        time.sleep(0.05)
    else:
        try:
            os.kill(pid, signal.SIGKILL)
        except OSError:
            pass
    # A killed reader never ran its own cleanup; lift whatever it held.
    release_narration()
    return True


def stop_oneshot() -> None:
    """Silence a Ctrl+b p playback, so the two never talk over each other."""
    try:
        owner = (TTS_DIR / "active.pane").read_text().strip()
    except OSError:
        return
    if owner:
        subprocess.run(
            ["bash", "-c", 'TTS_DIR="$1"; source "$2"; stop_playback_for_pane "$3"; '
             'rm -f "$TTS_DIR/active.pane"', "_",
             str(TTS_DIR), str(ROOT / "plugins" / "tts" / "tts-lib.sh"), owner],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


# --- speak mode: hold the narration, then give it back ------------------------

def speak_owner() -> str | None:
    try:
        return (TTS_DIR / "stream.pane").read_text().strip() or None
    except OSError:
        return None


def hold_narration(owner: str) -> bool:
    """Pause speak mode's narration for the length of a reading.

    False, and nothing touched, if it is already paused: that pause is yours,
    and lifting it when the reading ends would un-pause what you paused.
    """
    pause = SPEAK_RUN / f"{owner}.pause"
    if pause.exists():
        return False
    HOLD_FILE.write_text(str(pause))
    pause.touch()
    return True


def release_narration() -> None:
    """Lift the hold this reader placed — unless you paused in the meantime.

    A narration pause you set during the reading — "pause" said twice, once
    for the reading and once for the narration — leaves the wake listener's
    `<spool>/paused` marker, and then the pause file is yours too and stays.
    """
    try:
        pause = Path(HOLD_FILE.read_text().strip())
    except OSError:
        return
    owner = pause.name[: -len(".pause")]
    if not (TTS_DIR / f"{owner}.stream" / "paused").exists():
        try:
            pause.unlink()
        except FileNotFoundError:
            pass
    try:
        HOLD_FILE.unlink()
    except FileNotFoundError:
        pass


def publish_speaking(owner: str | None, text: str | None = None) -> None:
    """Tell the wake listener what is being said, as speak_loop does.

    Its echo guard subtracts this text from what the mic hears; without it, a
    selection containing "send" or "cancel" played through speakers could fire
    that command in the bound pane. text=None just refreshes the timestamp.
    """
    if not owner:
        return
    f = TTS_DIR / f"{owner}.stream" / "tts.speaking"
    if not f.parent.is_dir():
        return
    try:
        if text is None:
            os.utime(f, None)
        else:
            f.write_text(" ".join(text.split()).lower())
    except OSError:
        pass


# --- voice --------------------------------------------------------------------

def kokoro_up(url: str, timeout: float = 1.0) -> bool:
    try:
        with urllib.request.urlopen(f"{url}/health", timeout=timeout) as r:
            return bool(json.load(r).get("ok"))
    except Exception:
        return False


def ensure_kokoro(url: str, wait: float = KOKORO_WAIT) -> bool:
    """Start the shared daemon if it is down, and wait for it.

    Waiting matters: speak_loop.kokoro_ready() caches a failed probe for 30s,
    so asking before the model has loaded would pin this whole reading to the
    robot voice.
    """
    if kokoro_up(url):
        return True
    subprocess.run(["bash", str(ROOT / "plugins" / "tts" / "kokoro-start.sh")],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    deadline = time.monotonic() + wait
    while time.monotonic() < deadline and not STOP.is_set():
        if kokoro_up(url):
            return True
        time.sleep(0.3)
    return False


def play(path: str, owner: str | None) -> None:
    """Play one chunk, honouring a pause.

    A pause cuts the chunk where it is, and resuming plays it again from its
    start: a chunk is a sentence or two, and picking up mid-word is harder to
    follow than hearing the sentence again. While paused nothing refreshes
    tts.speaking, so the listener sees the speakers as quiet and accepts "play".
    """
    while True:
        while PAUSED_FILE.exists() and not STOP.is_set():
            time.sleep(0.1)
        if STOP.is_set():
            return
        proc = subprocess.Popen(["afplay", path], stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL)
        last = 0.0
        cut = False
        while proc.poll() is None:
            if STOP.is_set() or PAUSED_FILE.exists():
                proc.terminate()
                cut = True
                break
            now = time.monotonic()
            if now - last > 0.4:
                publish_speaking(owner)
                last = now
            time.sleep(0.08)
        try:
            proc.wait(timeout=2)
        except subprocess.TimeoutExpired:
            proc.kill()
        if not cut or STOP.is_set():
            return


def read_aloud(sl, text: str, owner: str | None) -> int:
    """Synthesize ahead on worker threads, play strictly in order.

    A permit is taken BEFORE a chunk index is claimed, so indices are handed
    out in order to permit holders and the chunk the player is waiting for can
    always get one: claiming first and then waiting for a permit can deadlock,
    with later chunks holding every permit. Returns chunks played.
    """
    chunks = sl.synth_chunks(text, first=FIRST_CHARS)
    n = len(chunks)
    paths: list[str | None] = [None] * n
    ready = [threading.Event() for _ in range(n)]
    permits = threading.Semaphore(LOOKAHEAD)
    claim = threading.Lock()
    nxt = [0]

    def worker() -> None:
        while not STOP.is_set():
            if not permits.acquire(timeout=0.2):
                continue
            with claim:
                i = nxt[0]
                nxt[0] += 1
            if i >= n:
                permits.release()
                return
            try:
                paths[i] = sl.synth(chunks[i], "kokoro")
            finally:
                ready[i].set()

    for _ in range(SYNTH_WORKERS):
        threading.Thread(target=worker, daemon=True).start()

    played = 0
    try:
        for i in range(n):
            while not ready[i].wait(0.1):
                if STOP.is_set():
                    return played
            if STOP.is_set():
                return played
            p = paths[i]
            if p:
                publish_speaking(owner, chunks[i])
                play(p, owner)
                played += 1
                _unlink(p)
                paths[i] = None
            permits.release()
        return played
    finally:
        for p in paths:              # synthesized but never played
            if p:
                _unlink(p)


def _unlink(p: str) -> None:
    try:
        os.unlink(p)
    except OSError:
        pass


# --- main -----------------------------------------------------------------------

def _on_signal(_sig, _frm) -> None:
    STOP.set()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--pane", default="", help="pane for status messages")
    ap.add_argument("--file", help="read this file instead of the clipboard")
    ap.add_argument("--stop", action="store_true", help="stop a reading")
    ap.add_argument("--restart", action="store_true",
                    help="replace any reading in progress instead of stopping it")
    a = ap.parse_args(argv)
    TTS_DIR.mkdir(parents=True, exist_ok=True)

    if a.stop:
        return 0 if stop_running() else 1
    # Toggle: the key that started a reading stops it. "read that" restarts
    # instead — saying it again means you selected something else.
    if stop_running() and not a.restart:
        say_status(a.pane, "Stopped reading")
        return 0

    if a.file:
        raw = Path(a.file).read_text(errors="replace")
    else:
        if is_concealed(clipboard_types()):
            say_status(a.pane, "Not reading the clipboard: it holds a concealed "
                               "item (a password?)")
            return 0
        raw = read_clipboard()
    text = speakable(raw)
    if not text:
        say_status(a.pane, "Nothing to read: select some text first")
        return 0
    if len(text) > MAX_CHARS:
        cut = text.rfind(" ", 0, MAX_CHARS)
        text = text[: cut if cut > 0 else MAX_CHARS]

    for s in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        signal.signal(s, _on_signal)
    PID_FILE.write_text(str(os.getpid()))
    # A pause left by a reading that was stopped while paused is not this one's.
    PAUSED_FILE.unlink(missing_ok=True)
    stop_oneshot()
    owner = speak_owner()
    try:
        if owner:
            hold_narration(owner)
        words = len(text.split())
        lead = text[:48] + ("…" if len(text) > 48 else "")
        say_status(a.pane, f"🔊 Reading {words} words: “{lead}” — Ctrl+b P to stop")
        sl = _sl()
        if not ensure_kokoro(sl.KOKORO_URL):
            print(f"kokoro not answering at {sl.KOKORO_URL}; using say", flush=True)
        played = read_aloud(sl, text, owner)
        print(f"{time.strftime('%F %T')} read {words} words, {played} chunks"
              f"{' (stopped)' if STOP.is_set() else ''}", flush=True)
    finally:
        release_narration()
        try:
            if PID_FILE.read_text().strip() == str(os.getpid()):
                PID_FILE.unlink()
                PAUSED_FILE.unlink(missing_ok=True)
        except OSError:
            pass
    return 0


if __name__ == "__main__":
    # tmux shows a run-shell's output over the pane, so anything this prints —
    # including speak_loop's warnings — goes to a log instead. --stop stays
    # quiet on its own and keeps its exit status for toggle-tts.sh.
    if "--stop" not in sys.argv:
        TTS_DIR.mkdir(parents=True, exist_ok=True)
        fd = os.open(LOG_FILE, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o644)
        os.dup2(fd, 1)
        os.dup2(fd, 2)
    sys.exit(main())
