# Debugging

## Overview
Tips and techniques for debugging para-llm-directory scripts and troubleshooting common issues.

## Diagnosing TTS Playback (Ctrl+b p) Hangs

When TTS "just beeps for a long time" without speaking, the prep phase is stuck.
A live indicator shows the current stage and a per-stage timer in the status
line, e.g. `TTS: summarizing via codex (14s)` — whichever stage the timer keeps
climbing on is the one hanging.

A timestamped trail of every stage is also written per pane:

```bash
cat /tmp/para-llm-tts/<pane>.progress.log
# %-stripped pane id, so pane %5 -> file 5.progress.log
cat /tmp/para-llm-tts/5.progress.log
```

Stages: either `using agent-authored script` (when the agent pre-wrote one via
`voice-script.sh`) **or** `extracting pane text` → `summarizing via <backend>`,
then both paths converge on `generating audio (edge-tts)` → `playing`. If you
expected the authored script but see `extracting pane text` instead, it was
missing or stale — check `plugins/tts/voice-script.sh --show` and
`TTS_AUTHORED_MAX_AGE`. Common culprits:
- **summarizing** stalls → the LLM backend (`codex exec`; `claude -p` was
  retired, see ADR-009) is slow or hung; capped by `TTS_SUMMARIZE_TIMEOUT`
  (default 60s), then falls back to raw pane text. Set `TTS_SUMMARIZE=0` to skip
  the LLM step entirely, or ensure `codex` is on PATH if summaries are missing.
- **generating audio** stalls → `edge-tts` is a **network** call to Microsoft
  (`wss://speech.platform.bing.com`), so check connectivity; capped by
  `TTS_SYNTH_TIMEOUT` (default 60s).
- The "preparing" beep itself is hard-capped by `TTS_AMBIENT_MAX_SECONDS`
  (default 120s) regardless of cause.

Disable the indicator with `TTS_PROGRESS_ENABLED=0`. See BUG-018.

**File**: `plugins/tts/toggle-tts.sh` (`set_phase`, `start_progress_loop`)

## Ctrl+b P (read selection) does nothing or reads the wrong text

- Its output goes to `/tmp/para-llm-tts/selection.log` (tmux would otherwise
  paint a run-shell's output over the pane). One line per reading: words,
  chunks played, whether it was stopped, and whether Kokoro was unavailable.
- **Reads old text** → the selection never reached the clipboard. Check
  `tmux show -s copy-command` is `pbcopy` (a drag in a non-Claude pane), or that
  Claude Code's `copyOnSelect` is not off (`/config`).
- **"Not reading the clipboard: it holds a concealed item"** → a password
  manager's item is on the clipboard; that refusal is deliberate.
- **Robot voice** → Kokoro did not answer within `TTS_SELECTION_KOKORO_WAIT`
  (12s); see `/tmp/para-speakloop/kokoro-daemon.log`.
- **Speak mode stays silent afterwards** → look for a leftover
  `/tmp/para-llm-tts/selection.hold`; the next Ctrl+b P lifts it, or delete it
  and `/tmp/para-speakloop/<pane>.pause`.
- **A reading went quiet mid-sentence and stays quiet** → it is paused:
  `/tmp/para-llm-tts/selection.paused` exists. Say "play", or press Ctrl+b P to
  stop it.
- **"read that" did nothing** → `grep "read" /tmp/para-llm-tts/stream.log`.
  - `read trigger:` means it fired; the reading's own result is in
    `selection.log` ("Nothing to read" means the clipboard was empty).
  - `no trigger ('read that' heard): …` gives the reason: usually extra words
    in the line, or the echo latch from the previous one.
  - Nothing at all means whisper never heard the phrase; say `diagnostic`.

**File**: `plugins/tts/speak-selection.py`, `plugins/stt/wake-listener.sh`

## Running Scripts in Debug Mode

### Bash Debug Output
Add debug flags to see what's happening:

```bash
# Run with verbose output
bash -x ~/code/para-llm-directory/tmux-new-branch.sh

# Or add to the script temporarily:
set -x  # Enable debug output
set +x  # Disable debug output
```

### Test Outside tmux Popup
Run scripts directly in terminal instead of via `Ctrl+b c`:

```bash
# Test the new branch script
~/code/para-llm-directory/tmux-new-branch.sh

# Test cleanup script
~/code/para-llm-directory/tmux-cleanup-branch.sh

# Test envs status
~/code/para-llm-directory/envs.sh -v
```

---

## Common Issues and Solutions

### fzf Not Found
**Symptom**: Script exits immediately with no UI
**Solution**: Install fzf: `brew install fzf`

### "No remote 'origin' found"
**Symptom**: Error when trying to clone
**Cause**: Base repo doesn't have a remote configured
**Solution**: Add remote to base repo: `git remote add origin <url>`
**File**: `tmux-new-branch.sh:143-151`

### Popup Doesn't Appear
**Symptom**: `Ctrl+b c` does nothing
**Cause**: tmux version < 3.2 (no `display-popup` support)
**Solution**: Update tmux: `brew upgrade tmux`
**Check version**: `tmux -V`

### "← Back" Doesn't Work
**Symptom**: Selecting back doesn't navigate
**Cause**: Script exiting early
**Debug**: Run script directly and check exit codes

### Clone Directory Already Exists
**Symptom**: Error about existing directory
**Solution**: Either resume existing clone or manually delete:
```bash
rm -rf ~/code/envs/ProjectName-feature/
```

### tmux Window Not Named Correctly
**Symptom**: Window has wrong name
**Debug**: Check window names:
```bash
tmux list-windows -a -F '#{session_name}:#{window_index} #{window_name}'
```

---

## Useful Debug Commands

### Check Environment State
```bash
# List all environments
ls -la ~/code/envs/

# Check specific environment
ls -la ~/code/envs/ProjectName-feature/

# Check git status in environment
git -C ~/code/envs/ProjectName-feature/ProjectName status
```

### Check tmux State
```bash
# List all windows
tmux list-windows

# List all sessions and windows
tmux list-windows -a

# Check tmux config
tmux show-options -g | grep bind
```

### Check Git Remote
```bash
# In base repo
git -C ~/code/ProjectName remote -v

# In cloned environment
git -C ~/code/envs/ProjectName-feature/ProjectName remote -v
```

---

## Logging

Scripts currently don't have built-in logging. To add temporary logging:

```bash
# Add to script
exec > >(tee /tmp/para-llm-debug.log) 2>&1

# Or redirect when running
~/code/para-llm-directory/tmux-new-branch.sh 2>&1 | tee /tmp/debug.log
```

---

## Testing Changes

When modifying scripts:

1. **Test outside popup first**: Run script directly in terminal
2. **Use echo debugging**: Add `echo "DEBUG: $VARIABLE"` statements
3. **Check exit codes**: Add `echo "Exit code: $?"` after commands
4. **Test fzf separately**: `echo -e "opt1\nopt2" | fzf`
5. **Test in fresh tmux session**: Reload config with `tmux source-file ~/.tmux.conf`

---

## Rollback

If something breaks:

```bash
# Restore original tmux.conf
cp ~/.tmux.conf.backup ~/.tmux.conf
tmux source-file ~/.tmux.conf

# Or remove para-llm bindings manually
# Edit ~/.tmux.conf and remove the para-llm-directory section
```

---

## Testing from Feature Branch Environments

When developing new features for para-llm-directory itself, you can test changes by pointing your tmux bindings to a feature branch's scripts.

### How It Works

The `install.sh` script writes **absolute paths** to `~/.tmux.conf`. Running install from a feature branch directory makes tmux use that branch's scripts:

```bash
# From your feature branch environment
cd ~/code/envs/paraLlmDirectory-feature-xyz/paraLlmDirectory
./install.sh
```

This will:
1. Backup your existing `~/.tmux.conf`
2. **Remove** any existing para-llm-directory bindings
3. **Add new bindings** pointing to the feature branch directory
4. Reload tmux config

### Verify Which Scripts Are Active

```bash
# Check where bindings point
grep "para-llm-directory" ~/.tmux.conf

# You should see paths like:
# /Users/.../envs/paraLlmDirectory-feature-xyz/paraLlmDirectory/tmux-command-center.sh
```

### Workflow

1. **Create feature branch environment**: `Ctrl+b c` → paraLlmDirectory → New → feature-name
2. **Make changes** to scripts in the feature branch
3. **Install from feature branch**: `./install.sh`
4. **Test** using `Ctrl+b v`, `Ctrl+b c`, etc.
5. **Iterate** - changes take effect immediately (no reinstall needed for most changes)
6. **When done**: Install from main repo to restore normal bindings

### Risks and Considerations

| Risk | Mitigation |
|------|------------|
| Bugs in dev code affect tmux | Backup is created; can restore with `cp ~/.tmux.conf.backup ~/.tmux.conf` |
| Forgetting which install is active | Check with `grep para-llm ~/.tmux.conf \| head -1` |
| Deleting feature env breaks bindings | Reinstall from main repo before cleanup |
| Multiple developers/envs | Each install overwrites; only one can be active |

### Restoring Main Repo Bindings

```bash
# Option 1: Reinstall from main repo
cd ~/code/paraLlmDirectory
./install.sh

# Option 2: Restore backup
cp ~/.tmux.conf.backup ~/.tmux.conf
tmux source-file ~/.tmux.conf
```

**File**: `install.sh:36-48`

## Speak Mode (Ctrl+b o) Debugging

State lives in `/tmp/para-llm-tts/`:
- `stream.pane` — SAFE pane id the mode is bound to (empty/missing = off)
- `<pane>.stream/` — spool: `watcher.pid` / `synth.pid` / `player.pid`,
  `cur.txt`+`prev.txt` (last two filtered captures), `spoken.count` (anchor),
  `pending.txt` (text awaiting a sentence end), `chunks/NNNNN.txt` (to
  synthesize), `audio/NNNNN.mp3|aiff` (to play), `events.log` (anchor/resync
  trail), `error.log` (synth/playback failures)

Quick checks:
- Nothing being spoken? `cat events.log` — repeated `resync` lines mean the
  screen keeps rewriting (alt-screen app in the pane?). Check `chunks/.next`
  is advancing; if chunks pile up unsynthesized, see `error.log` (edge-tts
  network failures fall back to `say`).
- Indicator stuck? `stream-status.sh` self-clears `stream.pane` when the
  watcher is dead, so a stale `🔊SPEAK` disappears on the next status refresh.
- Kill switch: press `Ctrl+b o` in the bound pane, or `echo -n > /tmp/para-llm-tts/stream.pane`
  — all three workers exit within ~1s (they re-check the mode file every loop).

**Narration rewrite failures** (the current speak loop, `prototype/speak_loop.py`):
every failed `claude -p` call is logged to `/tmp/para-speakloop/<pane>.log`
with the CLI's own error line, e.g.
`✗ claude -p --model haiku: API Error: Haiku 5.5 can't help with this...`
followed by `↻ retrying on sonnet`. `grep -E '✗|↻' /tmp/para-speakloop/*.log`
shows how often the narration model refuses or times out. A block that fails
on both models is skipped (`✗ rewrite failed, skipped`), never read out as an
error. `SPEAKLOOP_REWRITE_FALLBACK_MODEL` picks the second model (default
`sonnet`); set it to the narration model to turn the switch off. See BUG-082.
If refusals come back, check that `CLAUDE_ARGS` still keeps the narrator out of
your Claude Code setup (BUG-083). To reproduce one by hand, run
`echo hi | claude -p --model haiku --output-format json` and look at
`stop_reason`, `safety_stops` and `usage` (context tokens), then compare with the
same call plus `--safe-mode`.

**Known limitation — small panes**: Claude Code renders on the alternate
screen, so the watcher sees only the visible viewport. In a short
command-center tile (~15 rows), prose can scroll out within a couple of
seconds once a tool block renders; a line must survive two consecutive polls
(2 × `TTS_STREAM_POLL_INTERVAL`, default 0.4s) to be spoken. If speech drops
words in a busy pane, give the pane more height or lower the poll interval.

## Why didn't my voice command fire?

Every rejection path in the wake listener's dispatch chain used to be silent, so
the single most common complaint — "I said it and nothing happened" — left no
trace anywhere. Ten days of `stream.log` held 286 lines and not one record of a
command that was heard and dropped. Both the user and whoever debugs it were
guessing.

The listener now logs the reason. Grep for it:

```bash
grep 'no trigger' /tmp/para-llm-tts/stream.log
```

Each line names the command heard, the reason, and the raw transcript line:

```
no trigger ('play' heard): heard 'playing', which only starts with 'play' —
  'play' must be the whole word  [line: 'playing.']
no trigger ('send' heard): 'send' was inside a 5-word phrase — say it alone,
  or with at most one filler  [line: 'please send this over now']
no trigger ('transcribe' heard): echo latch for 'transcri' still armed —
  clears on the next line without it, or after 8s  [line: 'transcribe.']
```

Reasons, and what to do about each:

| Reason | Meaning |
|---|---|
| `echo latch … still armed` | The command just fired; its echo is still in whisper's window. Wait for the next non-blank line or `STT_WAKE_ECHO_LATCH_SECS` (8s). |
| `heard 'X', which only starts with …` | A whole-word command (`repeat`, `send`, `play`, `pause`) matched only as a prefix. Not a bug — it is the guard working. |
| `suppressed as echo` | The narration itself just said the word; the mic heard the speakers. |
| `narration is playing, so … must be the only word` | While audio plays, a command must be said alone. |
| `was inside a N-word phrase` | Commands take at most one filler word ("uh send"). |
| `within the 3s cooldown after dictation ended` | The dictation's own audio tail is still in the window. |
| `UNEXPLAINED` | **Bring this line to a bug report.** No guard accounts for it. |

Rate-limited per (command, reason) to `STT_WAKE_NEAR_MISS_QUIET` seconds
(default 6), because whisper's sliding window repeats each utterance across
several reads.
