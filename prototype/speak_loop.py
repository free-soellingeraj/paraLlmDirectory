#!/usr/bin/env python3
"""
speak_loop.py — the end-to-end tail -> rewrite -> speak loop (prototype).

Pipeline, all stages concurrent with queues between them:

    AgentSource.follow()          # tail the transcript (no screen polling)
        -> chunk_q                # one complete-idea text block per item
        -> rewrite pool (ordered) # K parallel `claude -p` rewrites, results
                                  #   consumed strictly in submission order
        -> synth_q                # narration split into ~1KB speakable chunks
        -> synth worker           # ONE edge-tts call per chunk (not per sentence)
        -> audio_q                # audio files, in order
        -> play worker            # afplay, strictly sequenced

`claude -p` costs ~20s/call and edge-tts ~5s of fixed overhead/call, so the two
rules that keep playback smooth are: (1) rewrite each block ONCE, not once per
sub-piece, and skip the LLM entirely for short clean prose; (2) synthesize whole
~1KB chunks, not per sentence, so the 5s overhead amortizes over ~20s of audio
instead of stuttering after every sentence. The parallel rewrite pool lets the
~20s latency hide behind playback and a buffer build during the agent's tool
pauses. Each chunk is already a complete idea (a prose block the agent wrote
before its next tool call), so there is no heuristic boundary detection.

Usage:
    python3 speak_loop.py <pane|cwd> [--backlog N] [--no-follow]
                          [--model haiku|sonnet] [--engine kokoro|edge|say] [--dry]

    # hear the last 2 things the agent said, then follow live:
    python3 speak_loop.py %46 --backlog 2
    # prove the pipeline without audio (prints narration):
    python3 speak_loop.py %46 --backlog 3 --no-follow --dry
"""
from __future__ import annotations

import argparse
import urllib.request
import json
import os
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from agent_source import for_pane  # noqa: E402


def _ts_epoch(ts: str) -> float | None:
    """Parse a transcript ISO timestamp ('2026-08-13T16:47:26.417Z') to epoch
    seconds. None if absent/unparseable — callers fail open (speak it)."""
    if not ts:
        return None
    try:
        return datetime.fromisoformat(ts.replace("Z", "+00:00")).timestamp()
    except (ValueError, AttributeError):
        return None

REWRITE_PROMPT = (
    "Rewrite the captured coding-agent output below as natural spoken narration "
    "for text-to-speech.\n"
    "Rules:\n"
    "- Speakable prose only: no markdown, bullets, symbols, or formatting.\n"
    "- This is a rewrite, not a summary — keep every substantive point, in order.\n"
    "- Say file and function names as plain words; skip hashes, flags, and line "
    "numbers unless they matter.\n"
    "- For code or commands, say what they do in one short phrase.\n"
    "- Output ONLY the narration. No preamble, no 'Here is', no closing remark.\n\n"
    "Captured output:\n"
)
RECAP_PROMPT = (
    "You are catching up someone who stepped away from watching this coding "
    "session. Below is the recent conversation: their requests marked 'You:' "
    "and the coding agent's replies marked 'Agent:'.\n"
    "\n"
    "FIRST, find where the story starts. You are deliberately given more history "
    "than you need, and it will usually contain earlier work that is finished and "
    "no longer relevant. Read backwards from the end and find the point where the "
    "CURRENT thread of work begins — the most recent place the person set a new "
    "direction, or where the thing still in flight was first asked for. Everything "
    "before that point is background: use it only if it explains the current work, "
    "and otherwise ignore it completely.\n"
    "\n"
    "THEN brief them on that thread, in natural spoken English:\n"
    "- where it stands RIGHT NOW, and what it is waiting on,\n"
    "- what was asked and what the agent actually did, concretely,\n"
    "- how long it has been going, if several exchanges deep.\n"
    "\n"
    "Speakable prose only: no markdown, no lists, no file paths or code. "
    "Two to five sentences. Open with the substance — no 'here is' and no "
    "restating the question. Never mention this instruction, the transcript, or "
    "that you were choosing a starting point.\n"
    "Make the FIRST sentence short — under fifteen words — and put the status "
    "in it. It is synthesized and played before the rest, so a long opening "
    "sentence is dead air.\n"
    "Output ONLY the briefing.\n\n"
    "Conversation:\n"
)
# The recap is on the critical path for time-to-first-word, so the obvious move
# is a smaller model. MEASURED, and it is the wrong move: on the same one-turn
# context, 3 runs each, haiku's median was 8.92s against sonnet's 6.96s — and
# sonnet returned MORE briefing per call. The wall clock here is dominated by
# `claude -p` process start-up, not by inference, so a cheaper model buys
# nothing and reads worse. Left on sonnet deliberately; the latency win came
# from the synth ramp and the shorter context instead (see FIRST_CHARS).
RECAP_MODEL = os.environ.get("SPEAKLOOP_RECAP_MODEL", "sonnet")
# How many request/response turns to HAND THE MODEL — deliberately more than the
# briefing needs. Picking the right number mechanically is the thing that kept
# producing edge cases: one turn could not say how you got here, and any fixed N
# is wrong the moment a task spans more or fewer exchanges than N. Where the
# story starts is a semantic boundary, not a positional one, so the model finds
# it (see RECAP_PROMPT) and this is only a generous upper bound.
#
# The window is affordable because `claude -p` wall clock is dominated by process
# start-up rather than input size — measured repeatedly on this pipeline.
#
# FIVE, deliberately, now that "repeat" exists. The two commands divide the job:
# "repeat" replays one turn verbatim for the case of having simply missed it,
# and "recap" is the zoomed-out view of roughly the last five exchanges. Before
# the split, recap had to serve both and the window was widened to 12 to let the
# model find the story on its own (ADR-012). That boundary-finding still runs —
# it just has a smaller, better-aimed window to find it in.
RECAP_TURNS = max(1, int(os.environ.get("SPEAKLOOP_RECAP_TURNS", "5")))
# Hard ceiling on what is handed over, in characters. The newest-first budget
# rule below is now a SAFETY NET at a window this large rather than the primary
# mechanism — but it still has to exist, and still has to shed the oldest first,
# because an unbounded transcript is not passable and the newest turn is the one
# that must never be the part that gets dropped.
RECAP_BUDGET = int(os.environ.get("SPEAKLOOP_RECAP_BUDGET", "20000"))
# "repeat" reads the newest turn off the transcript when nothing has been
# narrated in this process. Much tighter than the recap budget on purpose: this
# text is rewritten block-by-block, sequentially, so every extra 2500 chars is
# another LLM round-trip before you hear anything — and "repeat" exists to get
# you up to speed fast.
REPEAT_BUDGET = int(os.environ.get("SPEAKLOOP_REPEAT_BUDGET", "6000"))
_PREAMBLE = re.compile(
    r"\A\s*(?:sure[,!.]?\s*)?(?:here(?:'s| is)?\b[^\n:]{0,40}:|narration:)\s*", re.I)
_SENT = re.compile(r"(.+?[.!?])(?:\s+|\Z)", re.S)
_MD = re.compile(r"[`*#|>~]+")


def despeak(text: str) -> str:
    """Safety net: strip markdown artifacts a rewrite might have left behind so
    TTS never reads 'asterisk asterisk' or a backtick aloud."""
    text = re.sub(r"^\s*(?:[-*+]|\d+\.)\s+", "", text, flags=re.M)  # list markers
    return _MD.sub("", text)


def split_block(text: str, target: int = 700):
    """Break a large agent block into speakable sub-blocks on paragraph (then
    sentence) boundaries. `claude -p` runs ~20s on a 2.5k block but ~10s on a
    700-char one, so smaller pieces time out far less and pipeline better —
    piece 2 rewrites while piece 1 is already playing."""
    text = text.strip()
    if len(text) <= target:
        return [text] if text else []
    out, buf = [], ""
    for p in re.split(r"\n\s*\n", text):
        p = p.strip()
        if not p:
            continue
        if len(p) > target * 1.6:                 # giant paragraph -> by sentence
            if buf:
                out.append(buf); buf = ""
            sbuf = ""
            for s in re.split(r"(?<=[.!?])\s+", p):
                if sbuf and len(sbuf) + len(s) > target:
                    out.append(sbuf); sbuf = s
                else:
                    sbuf = (sbuf + " " + s).strip()
            if sbuf:
                out.append(sbuf)
        elif buf and len(buf) + len(p) > target:
            out.append(buf); buf = p
        else:
            buf = (buf + "\n\n" + p).strip()
    if buf:
        out.append(buf)
    return out


# Where a narration rewrite goes when the narration model REFUSES it, or the API
# errors. Asking the same model again gets the same refusal, so the retry after
# an API error is on this model instead. Same model as the narrator = off.
REWRITE_FALLBACK_MODEL = os.environ.get("SPEAKLOOP_REWRITE_FALLBACK_MODEL", "sonnet")
# Thinking effort per call. Without these, every call inherited the user's
# global Claude Code effortLevel (xhigh), which a rewrite gains nothing from.
REWRITE_EFFORT = os.environ.get("SPEAKLOOP_REWRITE_EFFORT", "low")
RECAP_EFFORT = os.environ.get("SPEAKLOOP_RECAP_EFFORT", "medium")
NARRATOR_SYSTEM = (
    "You turn a coding agent's written updates into natural spoken narration "
    "for a text-to-speech voice. Follow the rules in the request exactly and "
    "output only the speech.")
# The narrator gets NONE of the user's Claude Code setup: no CLAUDE.md, skills,
# plugins, hooks, MCP servers or tools, and its own system prompt (BUG-083).
# A bare `claude -p` loaded all of it, ~80K tokens; the MCP servers' tool
# definitions (mail, chats, threads) plus "rewrite this captured agent output"
# read to Haiku 5.5's reasoning-extraction safeguard as a request to dump a
# session, and it refused 3 calls in 3. With this context (under 1K tokens) it
# refused none, and a call takes ~1.5s instead of ~4.5s.
# --no-session-persistence: a narration is not a session worth resuming.
# --output-format json: the only way to see a mid-stream safety stop, which
# otherwise exits 0 with the model's apology as the "narration".
CLAUDE_ARGS = ["--output-format", "json", "--no-session-persistence",
               "--safe-mode", "--tools", ""]


def _claude_run(prompt: str, model: str, timeout: float, effort=None):
    """One `claude -p` call -> (text, failure). `failure` is "" on success,
    "timeout", or why not ("refused: <the CLI's message>", "safety stop", ...).

    Never returns an error as text. On an API error, a refusal included,
    `claude -p` exits 1 with the message as its result ("API Error: Haiku 5.5
    can't help with this..."), and BUG-082 was that message being spoken. A
    safety stop MID-response is subtler: Claude Code tells the model "your
    response was stopped by a safety classifier", the model apologises ("I
    can't continue that narration..."), and the call exits 0 with the apology
    as its result. Only `safety_stops` in the JSON result shows it."""
    cmd = ["claude", "-p", "--model", model, *CLAUDE_ARGS,
           "--system-prompt", NARRATOR_SYSTEM]
    if effort:
        cmd += ["--effort", effort]
    try:
        r = subprocess.run(cmd, input=prompt, capture_output=True, text=True,
                           timeout=timeout)
    except subprocess.TimeoutExpired:
        return "", "timeout"
    except Exception as e:
        return "", type(e).__name__
    try:
        d = json.loads(r.stdout)
    except ValueError:
        out = r.stdout.strip()
        line = out.splitlines()[0] if out else ""
        return "", (line[:160] or f"exit {r.returncode}")
    result = (d.get("result") or "").strip()
    if d.get("is_error") or r.returncode != 0:
        line = result.splitlines()[0] if result else ""
        why = d.get("stop_reason") == "refusal" and "refused" or "error"
        return "", f"{why}: {line[:160] or f'exit {r.returncode}'}"
    if d.get("safety_stops"):
        return "", f"safety stop: {result[:100]}"
    out = _PREAMBLE.sub("", result).strip()
    return (out, "") if out else ("", "empty output")


def _claude(prompt: str, model: str, timeout: float, effort=None) -> str:
    """One `claude -p` call. Empty string on any failure/timeout (logged)."""
    out, why = _claude_run(prompt, model, timeout, effort)
    if why:
        print(f"  ✗ claude -p --model {model}: {why}", file=sys.stderr)
    return out


def _claude_twice(prompt: str, model: str, fallback, timeout: float,
                  retry_timeout: float, effort=None) -> str:
    """A call and one retry. A timeout retries the same model with more time;
    anything else (a refusal, a safety stop, an overload) retries on
    `fallback`, because the same model would most likely refuse the same text
    again. Empty if both fail."""
    out, why = _claude_run(prompt, model, timeout, effort)
    if not why:
        return out
    print(f"  ✗ claude -p --model {model}: {why}", file=sys.stderr)
    if why != "timeout" and fallback and fallback != model:
        print(f"  ↻ retrying on {fallback}", file=sys.stderr)
        return _claude(prompt, fallback, timeout, effort)
    return _claude(prompt, model, retry_timeout, effort)


def rewrite(text: str, model: str, timeout: float = 45, retry_timeout: float = 75,
            fallback=REWRITE_FALLBACK_MODEL) -> str:
    """Technical agent text -> comprehensible speech via `claude -p`, with one
    retry (see _claude_twice). Empty on failure so the caller can skip rather
    than speak raw markdown, or an error message."""
    return _claude_twice(REWRITE_PROMPT + text, model, fallback, timeout,
                         retry_timeout, REWRITE_EFFORT)


def recap(text: str, model: str, timeout: float = 25, retry_timeout: float = 40) -> str:
    """Recent transcript -> a short spoken 'where things stand' update. Retries
    the same model (no fallback): the recap model is chosen for its quality."""
    return _claude_twice(RECAP_PROMPT + text, model, None, timeout, retry_timeout,
                         RECAP_EFFORT)


def sentences(text: str):
    text = " ".join(text.split())
    pos = 0
    for m in _SENT.finditer(text):
        yield m.group(1).strip()
        pos = m.end()
    tail = text[pos:].strip()
    if tail:
        yield tail


# Group whole sentences into ~SYNTH_CHARS-sized chunks. edge-tts has ~5s of
# fixed per-call overhead, so one call per ~1KB (≈20s of audio) amortizes it;
# per-sentence synth pays that 5s on every 2-4s sentence and stutters.
# MEASURED, and the old 1100 was not merely suboptimal — it was failing:
#   240 chars   synth  1.2s  ->  11.2s of audio   (ratio 0.10)
#   600 chars   FAILED, 40s timeout, no audio at all
#   1100 chars  FAILED, 40s timeout, no audio at all
# So the pipeline spoke chunk one, then went silent for the length of a timeout
# and produced nothing — "speaks a chunk then pauses a loooong time". Small
# chunks synthesize an order of magnitude faster than they play, which is the
# margin that keeps playback continuous. The per-call overhead the old comment
# worried about is real but tiny next to a dropped chunk.
SYNTH_CHARS = int(os.environ.get("SPEAKLOOP_SYNTH_CHARS", "400"))
# MUST sit above edge-tts's own internal stall, or we abandon calls that were
# going to succeed and drop to the local voice — which sounds far worse than
# waiting. Measured IN-PROCESS (so this is not our process spawning), four
# sequential synths of the same 380-char text:
#
#     call 1  13.27s     call 2   0.83s
#     call 3  14.93s     call 4   0.87s
#
# Every other connection stalls ~14s: edge-tts retrying its own 403 / clock-skew
# handshake with Microsoft. 20s sat right on top of that, so ordinary variance
# tipped a recoverable call into the fallback voice. 45s clears it with room,
# and costs nothing when calls are fast because SYNTH_WORKERS keeps three in
# flight — a straggler overlaps the others rather than stopping playback.
# (Verified: three CONCURRENT 380-char calls finish in 2.1s wall.)
EDGE_TIMEOUT = int(os.environ.get("SPEAKLOOP_EDGE_TIMEOUT", "45"))
# A synth "succeeded" whenever the file was non-empty, which let a 16-byte stub
# count as audio. Real speech is tens of KB; anything this small is a failure
# wearing a success's clothes.
MIN_AUDIO_BYTES = 1024
# Concurrent edge-tts calls. Playback stays strictly ordered; this only hides
# the per-call jitter that no chunk size can remove.
SYNTH_WORKERS = max(1, int(os.environ.get("SPEAKLOOP_SYNTH_WORKERS", "3")))
# Local voice for the fallback. macOS ships only the compact voices; the
# Premium and Enhanced ones are opt-in downloads and sound far better than
# anything installed by default. Pick the best one PRESENT rather than naming a
# single voice, so downloading one in System Settings > Accessibility > Spoken
# Content > System Voice > Manage Voices is the only step needed to improve it —
# no code change, no restart argument.
_SAY_PREFERRED = ("Ava", "Evan", "Zoe", "Nathan", "Joelle", "Noelle",
                  "Allison", "Samantha", "Alex", "Tom", "Daniel")


def _best_say_voice() -> str:
    override = os.environ.get("SPEAKLOOP_SAY_VOICE")
    if override:
        return override
    try:
        out = subprocess.run(["say", "-v", "?"], capture_output=True,
                             text=True, timeout=10).stdout
    except Exception:
        return "Samantha"
    best, best_key = None, (9, 99)
    for line in out.splitlines():
        if " en_US" not in line and " en_GB" not in line:
            continue
        name = line.split("  ")[0].strip()
        if not name:
            continue
        base = name.split(" (")[0]
        if base not in _SAY_PREFERRED:
            continue
        tier = 0 if "(Premium)" in name else 1 if "(Enhanced)" in name else 2
        key = (tier, _SAY_PREFERRED.index(base))
        if key < best_key:
            best, best_key = name, key
    return best or "Samantha"


SAY_VOICE = _best_say_voice()

# edge-tts is an unauthenticated, reverse-engineered Microsoft endpoint, so it
# can stop working at any time with nothing wrong on this machine — and on
# 2026-10-12 it did: a flat 403 on the synthesis WebSocket handshake for every
# voice and every client-version string, while the clock was correct, the GEC
# token was still accepted by the voices endpoint, and edge-tts was at the
# latest release. Nothing to fix locally.
#
# Retrying through that cost THREE failed attempts per chunk — measured at
# 21.9 SECONDS of dead time on every chunk, forever, since the 403 comes back
# fast and the retries are pure waste. So stop asking for a while once it is
# clearly down, and say why, once, instead of silently degrading the voice and
# leaving it to be discovered.
EDGE_FAIL_LIMIT = int(os.environ.get("SPEAKLOOP_EDGE_FAIL_LIMIT", "3"))
EDGE_COOLDOWN = int(os.environ.get("SPEAKLOOP_EDGE_COOLDOWN", "600"))
_edge = {"fails": 0, "until": 0.0, "told": False}

# Kokoro: a local neural voice, served by one daemon for the whole workspace
# (plugins/tts/kokoro-daemon.py). This is the default engine now, because
# edge-tts turned out to be a reverse-engineered Microsoft endpoint that can be
# — and on 2026-10-12 was — refused outright with no recourse, no account to
# attach and no deprecation notice, since it was never a published API.
#
# Kokoro is slower than what it replaces (1.66x realtime aggregate across three
# workers, against roughly 1.6x for a single `say` call) and costs about five
# seconds to the first word. It is also entirely local, so it cannot be taken
# away, and Aaron picked am_michael by ear over the alternatives.
KOKORO_URL = os.environ.get("SPEAKLOOP_KOKORO_URL", "http://127.0.0.1:8788")
KOKORO_VOICE = os.environ.get("SPEAKLOOP_KOKORO_VOICE", "am_michael")
KOKORO_TIMEOUT = int(os.environ.get("SPEAKLOOP_KOKORO_TIMEOUT", "120"))
# How long a FAILED probe is trusted before trying again. A negative verdict
# has to expire. The daemon is shared and long-lived, so "down" is nearly
# always a transient miss -- a 5s probe losing a race with machine load, which
# on this box swings to triple digits -- and not a standing fact about the
# engine. Caching it forever was BUG-077.
KOKORO_RECHECK_SECS = float(os.environ.get("SPEAKLOOP_KOKORO_RECHECK_SECS", "30"))
KOKORO_PROBE_TIMEOUT = float(os.environ.get("SPEAKLOOP_KOKORO_PROBE_TIMEOUT", "5"))
_kokoro = {"up": None, "checked": 0.0, "warned": False}


def kokoro_ready() -> bool:
    """Is the shared daemon answering?

    A True verdict is cached outright: the synth path is hot, and a daemon that
    dies under us is caught by kokoro_synth, which resets the cache to None.

    A False verdict expires after KOKORO_RECHECK_SECS. It used to be permanent,
    and that was a one-way door (BUG-077): the only reset lived inside
    kokoro_synth's error path, which is reachable only when this function has
    already returned True. So one timed-out probe at startup dropped the loop
    to the local robot voice for its entire lifetime, with the daemon healthy
    the whole time and nothing in any log to say what had happened.
    """
    if _kokoro["up"] is True:
        return True
    if (_kokoro["up"] is False
            and time.monotonic() - _kokoro["checked"] < KOKORO_RECHECK_SECS):
        return False
    why = ""
    try:
        with urllib.request.urlopen(f"{KOKORO_URL}/health",
                                   timeout=KOKORO_PROBE_TIMEOUT) as r:
            ok = bool(json.loads(r.read()).get("ok"))
    except Exception as e:
        ok, why = False, type(e).__name__
    _kokoro["up"], _kokoro["checked"] = ok, time.monotonic()
    # Say why, once per outage, rather than silently degrading the voice. The
    # edge path already had this discipline; the kokoro path only logged a
    # failed SYNTH, so a failed PROBE -- the case that actually happens -- was
    # the one failure that made no sound and left no line.
    if not ok and not _kokoro["warned"]:
        print(f"  ! kokoro daemon not answering at {KOKORO_URL} ({why}); "
              f"using the local voice, re-probing every "
              f"{KOKORO_RECHECK_SECS:g}s", file=sys.stderr)
        _kokoro["warned"] = True
    elif ok and _kokoro["warned"]:
        print("  * kokoro daemon is answering again; neural voice is back",
              file=sys.stderr)
        _kokoro["warned"] = False
    return ok


def kokoro_synth(text: str, path: str) -> bool:
    """Synthesize into `path` (a .wav). False on any failure, so the caller
    degrades to `say` exactly as it does for edge."""
    body = json.dumps({"text": text, "voice": KOKORO_VOICE,
                       "speed": _kokoro_speed(SPEAK_RATE)}).encode()
    req = urllib.request.Request(f"{KOKORO_URL}/synth", body,
                                 {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=KOKORO_TIMEOUT) as r:
            wav = r.read()
    except Exception as e:
        print(f"  ! kokoro {type(e).__name__} on {len(text)} chars", file=sys.stderr)
        _kokoro["up"] = None            # re-probe; the daemon may have died
        return False
    if len(wav) <= MIN_AUDIO_BYTES:
        return False
    with open(path, "wb") as f:
        f.write(wav)
    return True


def _kokoro_speed(rate: str) -> float:
    """edge-style '+25%' -> kokoro's multiplier. Same rate, three engines, three
    unit systems; keep the user-facing setting in one of them."""
    if not rate:
        return 1.0
    try:
        return max(0.5, min(2.0, 1.0 + int(rate.strip().rstrip("%")) / 100.0))
    except ValueError:
        return 1.0
# The opening chunk is deliberately small so audio starts in ~2s instead of ~9s.
# 0 disables the ramp and every chunk is SYNTH_CHARS.
FIRST_CHARS = int(os.environ.get("SPEAKLOOP_FIRST_CHUNK_CHARS", "240"))
# How many blocks to rewrite in parallel. A single `claude -p` is ~20s; 2 in
# flight halves effective latency so short blocks don't drain the buffer.
REWRITE_WORKERS = max(1, int(os.environ.get("SPEAKLOOP_REWRITE_WORKERS", "2")))
# Short, clean prose is already speakable — skip the ~20s LLM for it. Anything
# with code/markdown residue or at/above this length still gets rewritten.
REWRITE_MIN_CHARS = int(os.environ.get("TTS_STREAM_REWRITE_MIN_CHARS", "160"))
_CODEY = re.compile(
    r"[`|<>{}]|https?://|/\w+/|\w+\.(?:py|js|ts|sh|md|json|txt|go|rs|c|h|yml|yaml)\b"
    r"|=>|::|\$\(|\bdef\b|\bclass\b|\bnpm\b|\bgit\b|\bsudo\b", re.I)


def synth_chunks(narr: str, target: int = SYNTH_CHARS, first: int = FIRST_CHARS):
    """Pack whole sentences into chunks — a SMALL first one, then ~target-sized.

    Time-to-first-word was the whole latency complaint. edge-tts has ~5s of fixed
    overhead and then generates roughly in proportion to length, so a 1100-char
    opening chunk means ~8-10s of silence before anything plays, even though the
    text was ready. Cutting the FIRST chunk to about a sentence gets audio out in
    ~2s; the remaining chunks stay large so the 5s overhead still amortises and
    playback does not stutter. The player is already sequential, so the big
    chunks synthesize while the short one is being spoken.
    """
    out, buf = [], ""
    limit = first if first > 0 else target
    for s in sentences(narr):
        if buf and len(buf) + len(s) + 1 > limit:
            out.append(buf)
            buf = s
            limit = target          # only the opening chunk is short
        else:
            buf = (buf + " " + s).strip()
    if buf:
        out.append(buf)
    # Sentence boundaries alone do not bound the opening chunk: a model that
    # writes one 360-character sentence hands the ramp nothing to cut on, and
    # time-to-first-word goes straight back to ~12s (measured). So if the lead
    # is still long, break it at a CLAUSE boundary — the pause is natural, and
    # the remainder simply becomes the next chunk.
    if first > 0 and out and len(out[0]) > first:
        head, tail = _split_lead(out[0], first)
        if head:
            out = [head] + ([tail] if tail else []) + out[1:]
    return out


_CLAUSE = re.compile(r"[,;:]\s|\s[—–-]\s")


def _split_lead(text: str, limit: int):
    """Cut an over-long opening chunk at the last clause break before `limit`.

    Returns (head, tail); (None, None) when there is no defensible break, in
    which case the caller keeps the long chunk rather than slicing mid-phrase —
    a cut in the wrong place is worse to listen to than a slower start.
    """
    window = text[:limit]
    cuts = [m.end() for m in _CLAUSE.finditer(window)]
    if not cuts:
        return None, None
    i = cuts[-1]
    head, tail = text[:i].strip(), text[i:].strip()
    if len(head) < 40 or not tail:      # too short to be worth a chunk of its own
        return None, None
    return head, tail


# Speaking rate. edge-tts wants a percentage like "+25%" (faster) / "-10%"
# (slower); SPEAKLOOP_RATE overrides. Default +25% per the user's preference.
SPEAK_RATE = os.environ.get("SPEAKLOOP_RATE", "+25%")


def _say_wpm(rate: str) -> str | None:
    """Convert an edge-style '+25%' rate to a `say` words-per-minute value
    (base ~175 wpm), for the fallback engine."""
    m = re.fullmatch(r"\s*([+-]?\d+)%\s*", rate or "")
    return str(int(round(175 * (1 + int(m.group(1)) / 100)))) if m else None


def synth(text: str, engine: str) -> str | None:
    """Speak `text` into an audio file; return the path.

    The local `say` fallback used to be unreachable in the case that actually
    happens. Both calls sat in ONE try block, so a `TimeoutExpired` from
    edge-tts jumped straight to `except Exception: return None` and skipped the
    fallback entirely — it only ever ran when edge-tts failed *quickly*, which
    is the rare failure. A timeout is the common one, and it silently dropped
    the chunk: you heard one chunk, then a long nothing.
    """
    # Blank text is not a synthesis failure, it is nothing to say. Without this
    # it burned the full retry cycle against edge-tts and then produced a silent
    # `say` file, which the player dutifully "played".
    if not text or not text.strip():
        return None
    # Kokoro is tried first whenever it is reachable, whatever --engine says,
    # unless the engine was explicitly set to something else on the command
    # line. It is the only one of the three that cannot be withdrawn.
    if engine in ("kokoro", "edge") and kokoro_ready():
        fd, kpath = tempfile.mkstemp(suffix=".wav", prefix="speakloop-")
        os.close(fd)
        if kokoro_synth(text, kpath):
            return kpath
        try:
            os.unlink(kpath)
        except OSError:
            pass
        if engine == "kokoro":
            engine = "say"          # no edge round-trip when kokoro was asked for

    suffix = ".mp3" if engine == "edge" else ".aiff"
    fd, path = tempfile.mkstemp(suffix=suffix, prefix="speakloop-")
    os.close(fd)
    if engine == "edge":
        cmd = ["edge-tts", "--voice", "en-US-AndrewNeural",
               "--text", text, "--write-media", path]
        if SPEAK_RATE:
            cmd.append(f"--rate={SPEAK_RATE}")   # =form: safe for -NN% too
        # RETRY ONCE before degrading to the robot voice. Measured serially on
        # 380-char chunks: 15.3s, then 1.7s, then 1.2s — the cost is establishing
        # the WebSocket, not the synthesis, so a failure is nearly always a cold
        # connection and the retry lands on a warm one. Neither size nor
        # concurrency is implicated: three CONCURRENT 380-char calls finished in
        # 2.1s wall. Falling straight back to `say` swapped the voice mid-
        # narration for what a second attempt fixes.
        now = time.time()
        if now < _edge["until"]:
            # Known down. Skip straight to the local voice: a probe costs ~7s
            # and we have already paid it.
            pass
        else:
            # One probe when we are in the dark about edge's state, the full
            # retry when it has been working — a cold WebSocket genuinely does
            # fail once and succeed on the second call (measured 15.3s, 1.7s,
            # 1.2s serially), which is worth retrying for. A hard 403 is not.
            tries = 1 if _edge["fails"] >= EDGE_FAIL_LIMIT else 3
            for attempt in range(1, tries + 1):
                try:
                    r = subprocess.run(cmd, capture_output=True,
                                       timeout=EDGE_TIMEOUT)
                    if r.returncode == 0 and os.path.getsize(path) > MIN_AUDIO_BYTES:
                        if _edge["fails"] or _edge["told"]:
                            print("  · edge-tts is back", file=sys.stderr)
                        _edge.update(fails=0, until=0.0, told=False)
                        return path
                    why = f"rc={r.returncode}"
                except Exception as e:
                    why = type(e).__name__
                if attempt < tries:
                    print(f"  · edge-tts {why} on {len(text)} chars "
                          f"— retry {attempt}", file=sys.stderr)
            _edge["fails"] += 1
            if _edge["fails"] >= EDGE_FAIL_LIMIT:
                _edge["until"] = time.time() + EDGE_COOLDOWN
                if not _edge["told"]:
                    _edge["told"] = True
                    print(f"  ! edge-tts unavailable ({why}) — using the local "
                          f"voice '{SAY_VOICE}' and re-checking in "
                          f"{EDGE_COOLDOWN // 60} min. This is Microsoft's "
                          f"endpoint refusing, not a fault here; a better local "
                          f"voice can be installed from System Settings > "
                          f"Accessibility > Spoken Content > Manage Voices.",
                          file=sys.stderr)
            else:
                print(f"  ! edge-tts {why} on {len(text)} chars "
                      f"— falling back to local say", file=sys.stderr)
    # `say` must write to its OWN .aiff path. Handed the edge path (a .mp3), it
    # produces a 16-BYTE file rather than failing — which sails past a
    # `size > 0` check and is returned as valid audio, so afplay plays nothing.
    # Measured: `say -o x.mp3` -> 16 bytes, afinfo cannot read it;
    #           `say -o x.aiff` -> 91408 bytes, 1.98s of speech.
    try:
        fd2, aiff = tempfile.mkstemp(suffix=".aiff", prefix="speakloop-")
        os.close(fd2)
        # SAY_VOICE is the best voice actually installed (see _best_say_voice),
        # not a hardcoded name: with no Premium/Enhanced voice downloaded this
        # is Samantha, and the rest of the built-ins are novelty ("Bells",
        # "Bubbles", "Bad News").
        say_cmd = ["say", "-o", aiff, "-v", SAY_VOICE]
        wpm = _say_wpm(SPEAK_RATE)
        if wpm:
            say_cmd += ["-r", wpm]
        say_cmd.append(text)
        subprocess.run(say_cmd, capture_output=True, timeout=40)
        if os.path.getsize(aiff) > MIN_AUDIO_BYTES:
            try:
                os.unlink(path)          # the unused edge-tts temp
            except OSError:
                pass
            return aiff
        os.unlink(aiff)
    except Exception:
        pass
    try:
        os.unlink(path)
    except OSError:
        pass
    return None


TTS_DIR = "/tmp/para-llm-tts"


def ensure_sticks() -> str | None:
    """Path to the working-heartbeat 'sticks' sound, generated once via sox (or
    reused from the file the old stream mode already made). None if unavailable."""
    override = os.environ.get("TTS_STREAM_WORKING_SOUND")
    if override and os.path.exists(override):
        return override
    sticks = os.path.join(TTS_DIR, "working-sticks.wav")
    if os.path.exists(sticks) and os.path.getsize(sticks) > 0:
        return sticks
    if not shutil.which("sox"):
        return None
    os.makedirs(TTS_DIR, exist_ok=True)
    part = sticks + ".part"
    try:
        # Same dry "sticks rubbing" texture the old stream-watcher used.
        subprocess.run(
            ["sox", "-n", "-r", "44100", "-c", "1", "-t", "wav", part,
             "synth", "0.28", "brownnoise", "tremolo", "28", "100",
             "bandpass", "2600", "1.5q", "fade", "t", "0.02", "0.28", "0.1",
             "gain", "-12"],
            capture_output=True, timeout=15)
        if os.path.getsize(part) > 0:
            os.replace(part, sticks)
            return sticks
    except Exception:
        pass
    try:
        os.unlink(part)
    except OSError:
        pass
    return None


def hook_state(cwd: str) -> str | None:
    """Claude Code's own per-session state (working/ready/blocked/ended), from
    the hook-published file keyed by cwd. None when no file exists."""
    safe = re.sub(r"^_", "", cwd.replace("/", "_"))
    try:
        data = Path(f"/tmp/claude-state/by-cwd/{safe}.json").read_text()
    except OSError:
        return None
    m = re.search(r'"state"\s*:\s*"([^"]*)"', data)
    return m.group(1) if m else None


def footer_running(pane: str) -> bool:
    """A turn is running iff Claude's bottom status bar shows 'esc to interrupt'.
    Scoped to the last few non-blank lines so scrollback can't match. This is
    the MAIN pane's turn — so subagent-only work with an idle main reads False."""
    try:
        out = subprocess.run(["tmux", "capture-pane", "-p", "-t", pane],
                             capture_output=True, text=True, timeout=2).stdout
    except Exception:
        return False
    lines = [ln for ln in out.splitlines() if ln.strip()][-4:]
    return any("esc to interrupt" in ln for ln in lines)


def run(args) -> None:
    try:
        os.setsid()      # own process group, so a toggle can group-kill the tree
    except OSError:
        pass
    src = for_pane(args.target)
    loc = src.locate()
    print(f"[source: {src.name}]  {loc}", file=sys.stderr)
    # A transcript nobody is writing to produces exactly the symptom "it stopped
    # streaming chunks". But COLD IS NOT WRONG: a correct session that has simply
    # been idle looks identical, and this warned on exactly that — the live loop
    # for this very pane, on the right file, after 38 quiet minutes. A diagnostic
    # that cries wolf on the healthy case is worse than none, because it is the
    # one you learn to ignore.
    #
    # locate() now knows which session Claude says is live (see
    # ClaudeCodeSource._live_session_id), so the warning can be precise: only
    # complain when the file is cold AND we could not confirm it is the live
    # one, i.e. we guessed by mtime.
    if loc is not None:
        try:
            age = time.time() - loc.stat().st_mtime
            confirmed = False
            getter = getattr(src, "_live_session_id", None)
            if getter:
                sid = getter()
                confirmed = bool(sid and loc.stem == sid)
            if age > 600 and not confirmed:
                print(f"[warning: that transcript was last written "
                      f"{int(age // 60)} min ago and is NOT the session Claude "
                      f"reports as live — this pane may be narrating the wrong "
                      f"conversation]", file=sys.stderr)
        except OSError:
            pass
    # Enable moment. Live-follow only speaks blocks written AFTER this, so
    # pressing Ctrl+b o "just starts listening and plays future messages" — the
    # block the agent was already finishing as you enabled (whose write can flush
    # right at start and otherwise leak in, sounding like a recap) is skipped.
    # --backlog N is an explicit request for history and bypasses this gate.
    enable_epoch = time.time()
    only_new = os.environ.get("SPEAKLOOP_ONLY_NEW", "1") != "0"

    # Pause channel: while this file exists, hold playback and interrupt the
    # in-flight chunk (the wake-listener touches it for "pause" / dictation so
    # the mic stays clean). Path shared with the toggle via env.
    safe = args.target.lstrip("%")
    pause_file = Path(os.environ.get(
        "SPEAKLOOP_PAUSE_FILE", f"/tmp/para-speakloop/{safe}.pause"))
    # Recap channel: the wake-listener touches this on "repeat"; the recapper
    # thread turns the recent transcript into a spoken "where things stand"
    # update and jumps it to the front of playback.
    _rp = str(pause_file)
    _base = _rp[:-6] if _rp.endswith(".pause") else f"/tmp/para-speakloop/{safe}"
    repeat_file = Path(os.environ.get("SPEAKLOOP_REPEAT_FILE", _base + ".repeat"))
    # Forward ("skip", flush pending to catch up to the latest) and rewind
    # ("replay", re-speak the last block) channels. Derived from the same base
    # so the listener and this loop agree without extra env wiring.
    skip_file = Path(os.environ.get("SPEAKLOOP_SKIP_FILE", _base + ".skip"))
    replay_file = Path(os.environ.get("SPEAKLOOP_REPLAY_FILE", _base + ".replay"))
    # "cancel": stop talking and throw away everything pending — queued audio,
    # text awaiting synthesis, and blocks still being rewritten. Distinct from
    # "pause" (which holds and can resume) and from "forward" (which skips to the
    # latest). Cancel means: I do not want any of this.
    cancel_file = Path(os.environ.get("SPEAKLOOP_CANCEL_FILE", _base + ".cancel"))
    # "repeat": say the current turn again from the start (or the previous turn
    # if this one has not begun). Verbatim — no model call, nothing summarised.
    # Distinct from "recap", which is a zoomed-out briefing across turns.
    replayturn_file = Path(os.environ.get("SPEAKLOOP_REPLAYTURN_FILE",
                                          _base + ".replayturn"))
    last_narr = [""]     # narration of the last completed block (for rewind)
    # Narration accumulated per TURN, so "repeat" can replay the whole exchange
    # rather than only the final block. `cur` is the turn in progress; `prev` is
    # the one before it. "Repeat" prefers `cur` — you missed part of what is
    # being said, or want it from the top — and falls back to `prev` once the
    # agent has finished and nothing new has started.
    turn_narr = {"cur": [], "prev": []}
    # Block history for "rewind", which means MINUS ONE BLOCK and has to keep
    # stepping: say it twice and you expect to be two blocks back, the way a
    # tape works. Replaying one fixed block forever — which is what it did —
    # makes the second "rewind" indistinguishable from the first.
    #
    # The cursor is an offset from the newest block. It resets whenever fresh
    # narration arrives, because "one block back" is relative to where the voice
    # actually is, not to wherever you last rewound to.
    block_hist: "deque" = deque(maxlen=30)
    rewind_at = [0]
    # Working heartbeat ("sticks"): plays while the agent is working but the
    # loop isn't speaking, so silence means "waiting for you" (or only subagents
    # are busy). Reads Claude's hook state + the live footer, same as old mode.
    spool_dir = Path(f"{TTS_DIR}/{safe}.stream")
    try:
        cwd = subprocess.run(
            ["tmux", "display-message", "-pt", args.target, "#{pane_current_path}"],
            capture_output=True, text=True, timeout=2).stdout.strip()
    except Exception:
        cwd = ""
    hb_enabled = os.environ.get("TTS_STREAM_WORKING_ENABLED", "1") != "0"
    hb_vol = os.environ.get("TTS_STREAM_WORKING_VOLUME", "1")
    try:
        hb_gap = float(os.environ.get("TTS_STREAM_WORKING_GAP", "1.1"))
    except ValueError:
        hb_gap = 1.1
    if loc is None:
        print("[no transcript for this target — nothing to tail]", file=sys.stderr)
        return

    chunk_q: "queue.Queue" = queue.Queue()
    synth_q: "queue.Queue" = queue.Queue()  # narration chunks awaiting synthesis
    audio_q: "queue.Queue" = queue.Queue()
    prio_q: "queue.Queue" = queue.Queue()   # recap audio, played before narration
    stop = threading.Event()
    speaking = threading.Event()   # true while the narration player has afplay live
    interrupt = threading.Event()  # set by cancel_speech(): stop the in-flight
                                   # chunk at once. The player clears it.
    preparing = threading.Event()  # true while the loop is generating/synthesizing
                                   # a recap or replay — the agent may be idle, but
                                   # WE are working, so the heartbeat should tick

    def feeder():
        if args.backlog > 0:
            for ch in src.backlog()[-args.backlog:]:
                chunk_q.put(ch)
        if not args.no_follow:
            print("[following live — new chunks will speak as the agent works; Ctrl+C to stop]",
                  file=sys.stderr)
            try:
                for ch in src.follow():
                    if stop.is_set():
                        break
                    # Skip a block the agent finished writing before enable (its
                    # append can flush right at start). Fail open if no timestamp.
                    if only_new and args.backlog == 0:
                        te = _ts_epoch(getattr(ch, "ts", ""))
                        if te is not None and te < enable_epoch:
                            print(f"  ⤼ skip pre-enable block ({ch.ts})", file=sys.stderr)
                            continue
                    chunk_q.put(ch)
            except Exception as e:
                print(f"[follow ended: {e}]", file=sys.stderr)
        chunk_q.put(None)

    def block_narration(text: str) -> str:
        """One agent block -> speakable narration. Short clean prose skips the
        ~20s LLM; longer/technical text is rewritten (huge blocks split first so
        no single `claude -p` prompt is enormous). Empty string on failure so the
        caller skips it — raw markdown + jargon is never spoken."""
        parts = []
        for pc in split_block(text, target=2500):
            if stop.is_set():
                break
            pt = pc.strip()
            if not pt:
                continue
            if len(pt) < REWRITE_MIN_CHARS and not _CODEY.search(pt):
                parts.append(despeak(pt))       # already speakable — no LLM
                continue
            narr = rewrite(pt, args.model)
            if narr:
                parts.append(despeak(narr))
            else:
                print(f"  ✗ rewrite failed, skipped ({len(pt)} chars)",
                      file=sys.stderr)
        return " ".join(p for p in parts if p).strip()

    executor = ThreadPoolExecutor(max_workers=REWRITE_WORKERS)
    pending: "deque" = deque()          # futures, consumed in submission order
    pcv = threading.Condition()         # guards `pending`
    CAP = REWRITE_WORKERS + 3           # how many blocks to rewrite ahead

    def submitter():
        # Submit each block for rewrite immediately (parallel), but cap how far
        # ahead so a burst doesn't spawn unbounded `claude` processes.
        while not stop.is_set():
            ch = chunk_q.get()
            if ch is None:
                with pcv:
                    pending.append(None)        # sentinel -> collector
                    pcv.notify_all()
                return
            if getattr(ch, "kind", "text") == "turn":
                # Pushed through the ORDERED queue rather than handled here, so
                # the boundary lands between the right blocks even though
                # rewrites finish out of order.
                with pcv:
                    pending.append("TURN")
                    pcv.notify_all()
                continue
            fut = executor.submit(block_narration, ch.text)
            with pcv:
                while len(pending) >= CAP and not stop.is_set():
                    pcv.wait(0.2)
                pending.append(fut)
                pcv.notify_all()

    def collector():
        # Consume rewrites strictly in order (even though they finish in
        # parallel) and hand ~1KB chunks to the synth stage.
        while not stop.is_set():
            with pcv:
                while not pending and not stop.is_set():
                    pcv.wait(0.2)
                if not pending:
                    continue
                fut = pending.popleft()
                pcv.notify_all()
            if fut == "TURN":
                if turn_narr["cur"]:
                    turn_narr["prev"] = turn_narr["cur"]
                turn_narr["cur"] = []
                print("  ⟦turn boundary⟧", file=sys.stderr)
                continue
            if fut is None:
                synth_q.put(None)
                return
            try:
                narr = fut.result()
            except Exception:
                narr = ""
            if not narr:
                continue
            g = gen[0]                          # generation this block belongs to
            last_narr[0] = narr                 # remember for "rewind"
            turn_narr["cur"].append(narr)       # remember for "repeat"
            block_hist.append(narr)             # remember for "rewind"
            rewind_at[0] = 0                    # new audio: rewind is relative to here
            for c in synth_chunks(narr):
                if stop.is_set():
                    break
                if g != gen[0]:          # cancelled while this was rewriting
                    break
                print(f"  ▶ {c[:90]}", file=sys.stderr)
                synth_q.put(c)

    def synthesizer():
        """Synthesize several chunks CONCURRENTLY, emit strictly in order.

        It used to be one call at a time, which made every gap in playback a
        direct function of one network round-trip. Measured on four chunks of
        similar size: 6.7s, 11.3s, 1.9s, 8.4s. That spread is jitter, not
        length, so no choice of chunk size removes it — a single slow call
        always outlasts the chunk currently playing and you hear the pause.

        A small ordered pool hides it: while one call is slow the others are
        already finishing, and results are still consumed in submission order so
        playback order is unchanged. Same shape as the rewrite pool above.
        """
        pool = ThreadPoolExecutor(max_workers=SYNTH_WORKERS)
        pend: "deque" = deque()
        drained = False
        try:
            while not stop.is_set():
                # Keep the pool fed, but only a little ahead — a deep backlog
                # would be work thrown away by the next "cancel".
                while not drained and len(pend) < SYNTH_WORKERS + 1:
                    try:
                        c = synth_q.get(timeout=0.05 if pend else 0.3)
                    except queue.Empty:
                        break
                    if c is None:
                        drained = True
                        break
                    if args.dry:
                        continue
                    pend.append((pool.submit(synth, c, args.engine), c, gen[0]))
                if not pend:
                    if drained:
                        audio_q.put(None)
                        return
                    continue
                fut, c, g = pend.popleft()
                try:
                    p = fut.result()
                except Exception:
                    p = None
                if not p:
                    continue
                if g == gen[0]:           # cancelled mid-synth -> discard
                    audio_q.put((p, c))   # carry the text so the player can
                                          # publish it for the mic echo guard
                else:
                    try:
                        os.unlink(p)
                    except OSError:
                        pass
        finally:
            pool.shutdown(wait=False)

    def _render_turn(turn, per_agent: int, cap: int | None = None) -> str:
        """One request/response turn as 'You: …' / 'Agent: …'.

        When `cap` is set and the turn is over it, agent blocks are dropped from
        the FRONT — the user's request and the agent's most recent work are what
        a "where are we" briefing needs; the middle of a long turn is the part
        that can go.
        """
        user = [t for r, t in turn if r == "user"]
        agent = [t if len(t) <= per_agent else t[:per_agent] + " …"
                 for r, t in turn if r == "agent"]
        head = ["You: " + u for u in user]
        if cap is not None:
            used = sum(len(h) + 2 for h in head)
            kept: list[str] = []
            for t in reversed(agent):          # newest agent block first
                line = "Agent: " + t
                if kept and used + len(line) > cap:
                    break
                kept.append(line)
                used += len(line) + 2
            agent_lines = list(reversed(kept))
        else:
            agent_lines = ["Agent: " + t for t in agent]
        return "\n\n".join(head + agent_lines)

    def latest_turn_text(budget: int = REPEAT_BUDGET) -> str:
        """The newest agent turn, raw, from the transcript on disk.

        The fallback for "repeat" when this process has narrated nothing. That
        is not an edge case: it is the normal state right after speak mode moves
        to a pane, after a restart, and whenever the loop starts with
        --backlog 0. "repeat" means the latest agent turn, and that turn exists
        on disk whether or not we happen to have spoken it, so answering
        "nothing narrated yet" was reporting our own bookkeeping as the user's
        reality.

        Budget is spent newest-first and then restored to order, for the same
        reason turn_context does it: the tail is the agent's most recent work,
        which is exactly the part you asked to hear.
        """
        try:
            events = src.recent_events(800)
        except Exception:
            events = []
        if not events:
            return ""
        last_user = max((i for i, (r, _) in enumerate(events) if r == "user"),
                        default=-1)
        blocks = [t for r, t in events[last_user + 1:]
                  if r != "user" and t.strip()]
        if not blocks:
            # A prompt with no answer yet (or a source exposing no prompts at
            # all): speak the trailing agent blocks rather than nothing.
            blocks = [t for r, t in events if r != "user" and t.strip()]
        if not blocks:
            return ""
        kept, total = [], 0
        for t in reversed(blocks):
            if kept and total + len(t) > budget:
                break
            kept.append(t)
            total += len(t)
        return "\n\n".join(reversed(kept))

    def turn_context(max_turns: int = RECAP_TURNS,
                     budget: int = RECAP_BUDGET) -> str:
        """The last `max_turns` request/response turns, formatted 'You:'/'Agent:'
        so the recap can anchor on what was actually asked — not just a tail of
        the agent's last few blocks (which is how the recap 'just sucked').

        This deliberately hands over MORE than the briefing needs; the model is
        told to find where the current thread of work begins and ignore what came
        before (see RECAP_PROMPT). Choosing that boundary here, mechanically, is
        what kept producing edge cases — any fixed turn count is wrong the moment
        a task spans more or fewer exchanges than the number picked.

        The newest turn is still never the part that gets cut. An earlier version
        selected a window and truncated it with `s[:budget]`, keeping the HEAD to
        protect the anchoring 'You:'. With more than one turn that is backwards:
        the head is the OLDEST request, so the text dropped off the end was the
        agent's most recent work — which is what "repeat isn't capturing the most
        recent AI turn" was, and why it simultaneously felt like it "started way
        before we want it to". Budget is therefore spent newest-first: latest turn
        complete, older ones while they fit, then restored to order. At a window
        this size that rule is a safety net rather than the main mechanism.

        Agent turns can also be enormous (Codex especially), so each agent block
        is capped individually and user prompts are always kept in full.
        """
        try:
            events = src.recent_events(800)
        except Exception:
            events = []
        if not events:
            return ""
        ui = [i for i, (r, _) in enumerate(events) if r == "user"]
        per_agent = 1400          # cap each agent block; user prompts kept in full
        if not ui:
            # No anchor at all (a source with no reachable prompts): fall back to
            # the most recent agent blocks rather than the oldest ones in the tail.
            return _render_turn([("agent", t) for _, t in events], per_agent,
                                cap=budget)

        starts = ui[-max_turns:]
        turns = []
        for k, st in enumerate(starts):
            end = starts[k + 1] if k + 1 < len(starts) else len(events)
            turns.append(events[st:end])

        kept, used = [], 0
        for i, turn in enumerate(reversed(turns)):
            # The newest turn is rendered first and is never dropped; if it alone
            # exceeds the budget it is capped internally instead of discarded.
            block = _render_turn(turn, per_agent,
                                 cap=budget if i == 0 else None)
            if kept and used + len(block) > budget:
                break                      # older turns are the optional part
            kept.append(block)
            used += len(block) + 2
        return "\n\n".join(reversed(kept))

    def enqueue_prio(text: str, marker: str):
        g = gen[0]
        for c in synth_chunks(despeak(text)):
            if stop.is_set() or g != gen[0]:
                break
            print(f"  {marker} {c[:90]}", file=sys.stderr)
            if args.dry:
                continue
            a = synth(c, args.engine)
            if a and g == gen[0]:
                prio_q.put((a, c))

    # Generation counter for "cancel". Draining the queues only removes work that
    # has already been produced; a rewrite or a synth already in flight would land
    # in the queue a moment later and start talking again. Every producer captures
    # the generation it started under and drops its result if `gen` has moved —
    # so "cancel" cancels the REQUESTS, not just the backlog.
    gen = [0]

    def skip_ahead():
        """"forward": drop what is SYNTHESISED and waiting, keep what is coming.

        The narrower of the two. Work already in flight — a block being rewritten,
        a chunk being synthesised — is deliberately left alone, because "forward"
        means get me to the current state, and that work IS the current state. So
        the generation is not bumped: those results still arrive and play.
        """
        interrupt.set()
        n = drain(audio_q)
        print(f"  ⏩ forward: dropped {n} synthesised chunk(s), "
              f"keeping work in flight", file=sys.stderr)

    def cancel_all(reason: str):
        """"cancel": clear the whole buffer and go quiet, but keep listening.

        Said when the narration has fallen behind and stopped being worth
        hearing, so everything ordered so far is dropped: the chunk playing, the
        synthesised queue, text awaiting synthesis, and blocks not yet rewritten.
        The generation bump is what makes it total — draining alone would let a
        rewrite or synth already running land a moment later and start talking
        again, which is exactly the "it kept going" feeling being cancelled.

        The loop itself keeps running. New blocks the agent writes after this
        still narrate; it is a clean slate, not an off switch — the same effect
        changing windows has.
        """
        gen[0] += 1
        interrupt.set()
        n = drain(prio_q) + drain(audio_q) + drain(synth_q) + drain(chunk_q)
        print(f"  ⛔ cancel ({reason}): dropped {n} queued item(s), "
              f"generation now {gen[0]}", file=sys.stderr)

    def cancel_speech():
        """Stop talking NOW and drop everything queued.

        "Repeat" means "get me up to speed on where we are, now". Queueing a
        fresh recap behind narration that is already playing — or behind a recap
        the previous Ctrl+b o started — makes the listener sit through stale
        audio to reach the thing they just asked for. So a repeat preempts:
        interrupt the current chunk, bin both queues, then build the new one.
        Draining BEFORE synthesis is what keeps the new recap from being eaten
        by its own flush.
        """
        interrupt.set()
        n = drain(prio_q) + drain(audio_q)
        if n:
            print(f"  ✂ cancelled {n} queued chunk(s)", file=sys.stderr)

    def controller():
        # Voice-command channels that produce priority (jump-the-queue) audio:
        #   repeat -> spoken "where things stand" recap of the recent transcript
        #   rewind -> replay the last block's narration verbatim
        while not stop.is_set():
            if cancel_file.exists():
                try:
                    cancel_file.unlink()
                except OSError:
                    pass
                # Checked before repeat/replay on purpose: if both are pending,
                # "cancel" is the later intent and must not be undone by a recap
                # that was already queued.
                cancel_all("voice command")
            elif repeat_file.exists():
                try:
                    repeat_file.unlink()
                except OSError:
                    pass
                cancel_speech()   # preempt: a recap is always about NOW
                preparing.set()   # keep the heartbeat ticking through the LLM
                try:              # + first synth so the wait isn't dead silence
                    ctx = turn_context()
                    if ctx:
                        print("  ⟳ recap requested", file=sys.stderr)
                        # Shorter than the old 60/90. On one turn of context a
                        # haiku recap lands in ~2-3s; a 60s first attempt only
                        # meant a stall cost 150s before you heard the failure.
                        narr = recap(ctx, RECAP_MODEL)
                        if narr:
                            enqueue_prio(narr, "⟳")
                        else:
                            print("  ✗ recap failed", file=sys.stderr)
                finally:
                    preparing.clear()
            elif replayturn_file.exists():
                try:
                    replayturn_file.unlink()
                except OSError:
                    pass
                cancel_speech()          # start it over, do not queue behind
                preparing.set()
                try:
                    blocks = turn_narr["cur"] or turn_narr["prev"]
                    if blocks:
                        which = "this turn" if turn_narr["cur"] else "the previous turn"
                        print(f"  ⟲ repeat {which}: {len(blocks)} block(s)",
                              file=sys.stderr)
                        enqueue_prio(" ".join(blocks), "⟲")
                    else:
                        raw = latest_turn_text()
                        if raw:
                            print(f"  ⟲ repeat: latest turn off the transcript "
                                  f"({len(raw)} chars)", file=sys.stderr)
                            narr = block_narration(raw)
                            if narr:
                                enqueue_prio(narr, "⟲")
                            else:
                                print("  ✗ repeat: rewrite failed",
                                      file=sys.stderr)
                        else:
                            print("  ⟲ repeat: no agent turn on the transcript",
                                  file=sys.stderr)
                finally:
                    preparing.clear()
            elif replay_file.exists():
                try:
                    replay_file.unlink()
                except OSError:
                    pass
                cancel_speech()          # same preempt rule as repeat
                preparing.set()
                try:
                    if not block_hist:
                        print("  ↺ rewind: nothing spoken yet", file=sys.stderr)
                    elif rewind_at[0] >= len(block_hist):
                        print(f"  ↺ rewind: already at the oldest of "
                              f"{len(block_hist)} blocks", file=sys.stderr)
                    else:
                        idx = len(block_hist) - 1 - rewind_at[0]
                        blk = block_hist[idx]
                        print(f"  ↺ rewind -{rewind_at[0]} block "
                              f"({rewind_at[0] + 1} of {len(block_hist)})",
                              file=sys.stderr)
                        rewind_at[0] += 1      # next rewind steps further back
                        enqueue_prio(blk, "↺")
                finally:
                    preparing.clear()
            else:
                time.sleep(0.3)

    def drain(q: "queue.Queue") -> int:
        n = 0
        while True:
            try:
                item = q.get_nowait()
            except queue.Empty:
                break
            if item:
                path = item[0] if isinstance(item, tuple) else item
                try:
                    os.unlink(path)
                except OSError:
                    pass
            n += 1
        return n

    # Mic self-echo guard: the TTS plays through the speakers, the mic hears it,
    # and a magic word in the narration ("window", "send") would actuate. We
    # publish the text we're saying RIGHT NOW to a file the wake-listener reads;
    # it drops a command word only while that word is actually audible. Publish
    # just the CURRENT chunk — keeping older chunks made the guard suppress a
    # command for ~40s of narration history, which false-blocked common words
    # like "send" when the agent was building a messaging feature.
    tts_speaking_file = spool_dir / "tts.speaking"

    def publish_speaking(text: str):
        try:
            spool_dir.mkdir(parents=True, exist_ok=True)
            tts_speaking_file.write_text(" ".join(text.split()).lower())
        except OSError:
            pass

    def player():
        while not stop.is_set():
            # A cancel that arrived while nothing was playing still has to be
            # consumed, or it would kill the very chunk it made room for.
            interrupt.clear()
            while pause_file.exists() and not stop.is_set():
                time.sleep(0.12)
            # "forward": drop the pending narration so we jump to the latest.
            # (prio_q recaps/replays are intentional and survive a skip.)
            if skip_file.exists():
                try:
                    skip_file.unlink()
                except OSError:
                    pass
                skip_ahead()
            # A recap/replay (prio_q) preempts pending narration; we check it
            # before each sentence, so "repeat"/"rewind" is heard right away.
            try:
                item = prio_q.get_nowait()
            except queue.Empty:
                try:
                    item = audio_q.get(timeout=0.3)
                except queue.Empty:
                    continue
            if item is None:            # worker done
                if args.no_follow:
                    return
                continue
            p, text = item
            if not stop.is_set():
                speaking.set()             # mute the heartbeat while we talk
                publish_speaking(text)     # ...and tell the mic listener what we say
                proc = subprocess.Popen(["afplay", p],
                                        stdout=subprocess.DEVNULL,
                                        stderr=subprocess.DEVNULL)
                last_touch = 0.0
                while proc.poll() is None:
                    if (stop.is_set() or pause_file.exists()
                            or skip_file.exists() or interrupt.is_set()):
                        proc.terminate()   # interrupt current chunk on pause/skip/cancel
                        break
                    now = time.time()
                    if now - last_touch > 0.4:
                        try:
                            os.utime(tts_speaking_file, None)  # keep "speaking" fresh
                        except OSError:
                            pass
                        last_touch = now
                    time.sleep(0.08)
                speaking.clear()
            try:
                os.unlink(p)
            except OSError:
                pass

    def voice_active() -> bool:
        try:
            return (time.time() - (spool_dir / "voice.active").stat().st_mtime) < 3
        except OSError:
            return False

    _wk = {"t": 0.0, "v": False}

    def is_working() -> bool:
        now = time.time()
        if now - _wk["t"] > 0.7:          # throttle the capture-pane check
            # hook_state reads Claude Code's per-cwd state file. Only trust it for
            # a Claude pane: a Codex pane in a worktree that once ran Claude finds
            # a STALE file (e.g. state "ended"), which would wrongly force the
            # heartbeat off. For Codex, the footer ("esc to interrupt") is the
            # signal. (BUG: Codex heartbeat silent.)
            st = hook_state(cwd) if (cwd and src.name == "claude") else None
            _wk["v"] = False if st in ("blocked", "ended") else footer_running(args.target)
            _wk["t"] = now
        return _wk["v"]

    def heartbeat():
        # Sticks while the agent is working and we're not speaking; silent when
        # it's the user's turn (or only subagents are busy).
        if not hb_enabled or args.dry:
            return
        sticks = ensure_sticks()
        if not sticks:
            print("[heartbeat: no sticks sound (sox missing?) — off]", file=sys.stderr)
            return

        def wanted() -> bool:
            # Tick while the agent is working OR we're preparing a recap/replay
            # (agent may be idle then, but the user should hear we're on it),
            # unless we're already speaking / paused / the mic is live.
            return (not pause_file.exists() and not speaking.is_set()
                    and not voice_active()
                    and (is_working() or preparing.is_set()))

        while not stop.is_set():
            if wanted():
                proc = subprocess.Popen(["afplay", "-v", hb_vol, sticks],
                                        stdout=subprocess.DEVNULL,
                                        stderr=subprocess.DEVNULL)
                while proc.poll() is None:
                    if stop.is_set() or not wanted():
                        proc.terminate()
                        break
                    time.sleep(0.05)
                time.sleep(hb_gap)
            else:
                time.sleep(0.25)

    def ownership():
        """Stop the moment this pane is no longer the one speak mode owns.

        THE LOOP HAD NO OWNERSHIP CHECK AT ALL. The wake-listener has always had
        one (`while mode_active`, comparing stream.pane to its own pane), but the
        narration loop only ever stopped when something killed it — and
        toggle-speak's read-PREV / evict / claim sequence is not atomic. Two
        overlapping hand-offs both read the same previous owner, both evict it,
        and both survive; whichever writes stream.pane last gets the purple pane
        while the other keeps narrating into the room. That is the "playback for
        sessions I'm not selected to" report, and repeating a command that seemed
        not to work is exactly what produces the overlap.

        Making the loop responsible for its own liveness closes it for good: a
        missed eviction, a lost race, a crashed teardown — whatever the cause, a
        loop that does not own stream.pane exits on its own within a second.

        An ABSENT stream.pane means nobody has claimed the mode (whisper missing,
        or the file was cleared by our own eviction), which is NOT a reason to
        die — only a file naming a DIFFERENT pane is. The grace period covers
        startup, where toggle-speak writes the claim moments after launching us.
        """
        grace = time.time() + 8.0
        while not stop.is_set():
            try:
                owner = Path(TTS_DIR, "stream.pane").read_text().strip()
            except OSError:
                owner = ""
            if owner and owner != safe:
                if time.time() > grace:
                    print(f"  ⨯ pane %{safe} no longer owns speak mode "
                          f"(now %{owner}) — stopping", file=sys.stderr)
                    stop.set()
                    with pcv:
                        pcv.notify_all()
                    return
            elif owner == safe:
                grace = 0.0          # claim seen; enforce strictly from now on
            time.sleep(0.5)

    def warm_tts():
        """Pay the WebSocket cold start on a throwaway phrase, not on your first
        sentence. Measured: a cold edge-tts call runs ~15s where a warm one runs
        ~1.5s, and that first call is exactly the one sitting between you and
        time-to-first-word."""
        if args.dry or args.engine != "edge":
            return
        p = synth("Ready.", "edge")
        if p:
            try:
                os.unlink(p)
            except OSError:
                pass

    threading.Thread(target=warm_tts, daemon=True).start()

    tf = threading.Thread(target=feeder, daemon=True)
    tsub = threading.Thread(target=submitter, daemon=True)
    tcol = threading.Thread(target=collector, daemon=True)
    tsyn = threading.Thread(target=synthesizer, daemon=True)
    tp = threading.Thread(target=player, daemon=True)
    tr = threading.Thread(target=controller, daemon=True)
    th = threading.Thread(target=heartbeat, daemon=True)
    town = threading.Thread(target=ownership, daemon=True)
    for t in (tf, tsub, tcol, tsyn, tp, tr, th, town):
        t.start()
    try:
        if args.no_follow:
            tsyn.join()        # ends after the None sentinel propagates through
            tp.join(timeout=120)
        else:
            tp.join()          # follow mode runs until Ctrl+C
    except KeyboardInterrupt:
        print("\n[stopped]", file=sys.stderr)
    finally:
        stop.set()
        with pcv:              # wake submitter/collector out of their waits
            pcv.notify_all()
        executor.shutdown(wait=False)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("target", help="tmux pane id (%%N) or a cwd")
    ap.add_argument("--backlog", type=int, default=0,
                    help="speak the last N existing chunks before following")
    ap.add_argument("--no-follow", action="store_true",
                    help="only the backlog, then exit (bounded run)")
    ap.add_argument("--model", default="haiku")
    ap.add_argument("--engine", default="kokoro", choices=["kokoro", "edge", "say"])
    ap.add_argument("--dry", action="store_true",
                    help="print narration only; no synth/play")
    run(ap.parse_args())


if __name__ == "__main__":
    main()
