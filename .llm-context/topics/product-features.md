# Product Features

## Overview
para-llm-directory is a tmux-based workflow manager for running multiple Claude Code sessions in parallel across different feature branches. It provides keyboard shortcuts for creating, resuming, and cleaning up isolated development environments.

## Core Features

### 1. Create/Resume Feature Environment (`Ctrl+b c`)
Opens an interactive popup to create or resume a feature branch environment.

**Workflow options**:
- **Plain terminal**: Open a bare shell in `CODE_DIR` (no project context, no Claude)
- **Resume**: Continue working on an existing local clone with `claude --resume`
- **Attach**: Checkout an existing remote branch into a new local environment
- **New**: Create a fresh feature branch from a new clone

**Process**:
1. Select a project from `~/code` (git repos without dashes in name)
2. Choose action (Resume/Attach/New)
3. Select existing branch or enter new branch name
4. Script clones repo to `~/code/envs/{Project}-{branch}/{Project}/`
5. Opens tmux window named after the branch
6. Starts Claude Code automatically

**File**: `tmux-new-branch.sh`

---

### 2. Cleanup Feature Environment (`Ctrl+b k`)
Safely removes a feature branch environment when work is complete.

**Safety features**:
- Warns about unpushed commits before deletion
- Requires confirmation before destructive action
- Runs project teardown hooks if defined

**Process**:
1. Select environment to delete
2. Confirm deletion
3. If unpushed commits exist, confirm again
4. Runs `paraLlm_teardown.sh` if present
5. Kills associated tmux window
6. Deletes environment directory

**File**: `tmux-cleanup-branch.sh`

---

### 3. Environment Status (`envs` command)
Shows status of all parallel development environments at a glance.

**Output columns**:
- Environment name
- Current branch
- Status (clean, modified files, unpushed commits)

**Flags**:
- `-v, --verbose`: Also show unpushed commit messages

**Example output**:
```
ENVIRONMENT                    BRANCH              STATUS
-----------                    ------              ------
MyApp-new-feature              new-feature         2 modified 1 untracked
MyApp-bugfix                   bugfix              ↑3 unpushed
```

**File**: `envs.sh`

---

### 4. Project Hooks
Optional scripts that run automatically during environment lifecycle.

**`paraLlm_setup.sh`**: Runs when creating or resuming an environment (before Claude starts)
- Install dependencies
- Open IDE
- Start local services

**`paraLlm_teardown.sh`**: Runs when cleaning up an environment (before deletion)
- Close IDE windows
- Stop local services
- Cleanup temporary files

**File**: `README.md:119-160`

---

## Navigation Features

All selection screens support:
- **← Back**: Return to previous step
- **Esc/Ctrl+c**: Cancel operation
- **Type "back"**: Go back when entering text input
- **fzf fuzzy search**: Quick filtering of long lists

---

### 6. Command Center (`Ctrl+b v`)
Tiled view showing all active feature windows for at-a-glance monitoring.

**Features**:
- Joins all session windows into a single **main-vertical** layout: the
  **focused agent gets a large main pane** (left), the rest are compact strips
  (right) you can still glance at
- **Active pane follows focus** — moving into any agent promotes it into the big
  main slot (`swap-pane -d` + re-layout), so the Claude Code input box in the
  pane you're typing in is always full height and never clipped. (Was a flat
  `tiled` grid, where short panes clipped the input — you'd lose sight of your
  typing.)
- Each tile shows the pane from one feature branch
- Pane borders display: `pane_index: project | branch`
- Direct interaction with any pane (keyboard input forwarded)

**Navigation**:
- Arrow keys / click to move between panes — the one you land on becomes the
  big pane automatically
- `Ctrl+b z` to zoom/unzoom a pane (manual full zoom; the auto-promote respects
  it and won't fight it)
- `Ctrl+b b` to toggle broadcast mode (type in all panes)

**Tuning**: `PARA_CC_MAIN_WIDTH` (default `60%`) sets the main pane's width.

**File**: `tmux-command-center.sh` (layout + hook install/teardown),
`tmux-cc-focus.sh` (`pane-focus-in` hook that promotes the focused pane to main;
self-guards to the command-center window, re-entrancy guard `@cc_promoting`)

---

### 7. Pane State Visual Indicators
Visual feedback showing whether each Command Center tile is waiting for input or actively working.

**Tile Title Bar Format**:
```
pane_index: status | directory | branch
```

Display files contain: `#[fg=<color>]<status> | <directory> | <branch>#[default]`

For non-git panes: `#[fg=default]No Git | <directory>#[default]` (no branch field)

Example titles:
- `0: Waiting for Input | myProject | feature-auth`
- `1: Working: Bash | myProject | bugfix-login`
- `2: Needs Action: Permission | myProject | feature-auth`
- `3: No Claude | myProject | main`
- `4: No Git | scripts`

**Active Pane Indicator**:
The currently selected pane is marked with asterisks (handled by tmux `pane-border-format`):
```
** 0: Waiting for Input | myProject | feature-auth **
```

**States**:
| State | Color | Meaning |
|-------|-------|---------|
| **Waiting for Input** | Green | Claude prompt visible, ready for user input |
| **Working** / **Working: \<tool\>** | Yellow | Claude actively processing or tool running |
| **Needs Action: Permission** | Cyan | Claude needs permission approval |
| **No Claude** | Green | Git pane with no Claude session running |
| **No Git** | Default | Pane not in a git repository |
| **♪ \<any state\>** | Magenta | TTS playback (or prep) active for this pane — overrides base color |

**TTS playback indicator**: When `Ctrl+b p` triggers playback in a pane, the
border + label switch to magenta with a `♪` prefix until playback finishes or
is stopped. Only one pane can play at a time — starting playback in a second
pane stops the first and "steals" the slot (a `TTS: stole playback from pane
%N` message is shown). The slot is tracked at `/tmp/para-llm-tts/active.pane`
and lifecycle is owned by `plugins/tts/toggle-tts.sh`. The indicator is
written by both `state-detector.sh` (polling) and the Claude state hook
(`state-tracker.sh`) so neither path strips it between events.

**Detection Method** (terminal-based, simple & reliable):

For Claude Code sessions:
- Checks if the Claude prompt (`❯`) is visible in the pane
- Prompt visible → "Waiting for Input"
- Prompt not visible → "Working"

For regular terminals (non-Claude):
- Checks if shell has child processes running
- No children → "Waiting for Input"
- Has children → "Working"

**Why terminal detection over hooks**:
- Claude Code's `Stop` hook doesn't fire reliably
- Prompt detection is simple and works consistently
- 0.3s polling provides responsive updates
- No complex state machine or priority logic needed

**Implementation** (plugin architecture):
- `plugins/claude-state-monitor/state-detector.sh` - Per-pane monitor using prompt/process detection
- `plugins/claude-state-monitor/monitor-manager.sh` - Starts/stops monitors with Command Center
- `plugins/claude-state-monitor/get-pane-display.sh` - Helper for tmux pane-border-format
- State written to `/tmp/claude-pane-display/<pane_id>`

**File**: `plugins/claude-state-monitor/`

---

### 8. tmux Status Line Integration
Shows aggregate Claude state across all active sessions in the tmux status bar.

**Display Format**:
```
Claude: 2 ready, 1 working
Claude: 1 blocked
Claude: idle
```

**Colors**:
| State | Color | Meaning |
|-------|-------|---------|
| ready | Green | Sessions waiting for input |
| working | Yellow | Sessions actively processing |
| blocked | Cyan | Sessions needing permission |

**Emoji Mode** (optional):
```
🤖 ✓2, ⚙1
🤖 idle
```

**Configuration** (in `$PARA_LLM_ROOT/config`):
```bash
# Disable status line
STATUS_LINE_ENABLED=0

# Custom prefix (default: "Claude")
STATUS_LINE_PREFIX="CC"

# Use emoji icons instead of text
STATUS_LINE_EMOJI=1
```

**Auto-refresh**: Status updates every 2 seconds via tmux's `status-interval`.

**Implementation**:
- `plugins/claude-state-monitor/tmux-status.sh` - Reads state files and outputs formatted status
- Automatically added to tmux status-right by install.sh

**File**: `plugins/claude-state-monitor/tmux-status.sh`

---

### 9. Remote Workspace Save/Restore

Periodically pushes workspace state to a remote storage backend so it can be restored on a fresh instance.

**What gets saved**: Session state file (window names, projects, branches, git remote URLs) + config (~1KB total)
**What does NOT get saved**: Cloned git repos (too large). On restore, repos are re-cloned from their git remotes.

**Trigger**: Automatic, piggybacking on existing 1-minute tmux-resurrect save cycle (when enabled).

**Remote Management** (`Ctrl+b t`):
- Add/remove SSH remotes
- Select active remote
- Test connection
- Toggle remote save on/off

**Remote Restore**:
- On tmux start with no local state: offered "Pull & Restore from remote"
- On tmux start with local state: offered "Restore (remote)" alongside local restore
- Full restore: pulls state, clones repos from git remotes, creates tmux windows, launches Claude

**State Format** (6 columns):
```
window_name|pane_path|project|branch|had_claude|git_remote
```

**Remote Config** (`$PARA_LLM_ROOT/remotes/<name>`):
```bash
REMOTE_BACKEND="ssh"
REMOTE_HOST="user@host"
REMOTE_DIR="/home/user/.para-llm-remote"
REMOTE_SSH_KEY=""
```

**Configuration** (in `$PARA_LLM_ROOT/config`):
```bash
REMOTE_SAVE_ENABLED=1  # On by default, disable via Ctrl+b t menu
```

**Plugin Structure**:
```
plugins/remote-save/
├── remote-save.sh           # Push state to active remote (called by save hook)
├── remote-pull.sh           # Pull state from remote
├── remote-restore-full.sh   # Full restore: pull + clone + windows + Claude
├── remote-manage.sh         # fzf UI for managing remotes
└── backends/
    └── ssh.sh               # SSH/rsync backend
```

**File**: `plugins/remote-save/`

---

### 10. Voice Playback & Agent-Authored Voice Scripts (`Ctrl+b p`)

`Ctrl+b p` speaks the latest readable pane output; press again to stop. The
default path captures the pane, summarizes it with `codex` into speakable prose,
synthesizes audio with `edge-tts`, and plays it with `afplay`. A live status-line
indicator shows the current stage and a per-stage timer (`TTS: <stage> (Ns)`);
a repeating click plays while preparing. See the `debugging` topic for hang
diagnosis and BUG-018 for the timeout/cap behavior.

**Agent-authored voice scripts**: instead of re-summarizing scrollback, the
coding agent running in the pane can write the spoken briefing itself (it has
full context of what it just did), and `Ctrl+b p` plays it directly — no
capture, no LLM summarize step. This is faster, cheaper (no metered summarizer
call), and more accurate.

- **Mechanism**: `plugins/tts/voice-script.sh` records speakable prose for the
  current pane (resolved via `$TMUX_PANE`) to `/tmp/para-llm-tts/<pane>.authored.txt`.
  Supports `--clear` (revert to live capture) and `--show`.
- **Agent integration** (installed by `install.sh`, both agents supported):
  - Claude Code skill `para-voice-script` → `~/.claude/skills/para-voice-script/SKILL.md`
  - Codex prompt `/voice-script` → `~/.codex/prompts/voice-script.md`
  - Both are templated with the absolute path to `voice-script.sh` at install time.
- **Playback preference**: on `Ctrl+b p`, if a fresh authored script exists it is
  played directly (phase `using agent-authored script`); otherwise the live
  capture+summarize path runs. Freshness window is `TTS_AUTHORED_MAX_AGE`
  (default 900s; `0` = never expires).
- **Usage**: ask the agent to "say that" / "make a voice script", then `Ctrl+b p`.

**File**: `plugins/tts/voice-script.sh`, `plugins/tts/agent-skill/`, `plugins/tts/toggle-tts.sh`

---

### 11. Speak Mode — Streaming Voice Playback (`Ctrl+b o`)

`Ctrl+b o` toggles **speak mode**: a per-pane mode that speaks the agent's
output as it streams into the pane, a few seconds behind the text. Unlike the
one-shot `Ctrl+b p`, it does not summarize — it reads the actual response
prose, skipping tool calls/results, spinners, echoed input, and other chrome.

- **Binding**: bound to exactly one pane at a time. Press in the bound pane to
  turn it off; press in a different pane to move the mode there. (Note:
  `Ctrl+b o` overrides tmux's default "cycle panes" binding.)
- **Indicators** (all focus-independent): the bound pane's background is
  tinted purple (`TTS_STREAM_TINT`, per-pane window-style), its border title
  shows a magenta `🔊 SPEAKING` chip, and the status line shows
  `🔊SPEAK <env-name>` (label = env dir name, resolved at enable time).
  Updates instantly on toggle via `tmux refresh-client -S`.
- **Pipeline** (three workers per bound pane, spool under
  `/tmp/para-llm-tts/<pane>.stream/`):
  - `stream-watcher.sh` polls `capture-pane` (default 0.7s), filters chrome
    via the shared `filter-pane-text.sh`, and runs `stream-step.py`, which
    speaks only *settled* lines (identical across two consecutive polls) and
    cuts them into sentence chunks.
  - `stream-synth.sh` converts chunks to audio in order (edge-tts, one retry,
    then local `say` fallback), running ahead of playback.
  - `stream-player.sh` plays chunks strictly in sequence with `afplay`.
- **Interplay**: speak mode owns the audio channel — enabling it stops any
  one-shot playback, and `Ctrl+b p` is refused while speak mode is on.
  Closing the bound pane tears the whole mode down automatically.
- **Config** (`$PARA_LLM_ROOT/config`): `TTS_STREAM_POLL_INTERVAL` (0.4),
  `TTS_STREAM_FLUSH_SECS` (4 — speak unterminated headers/bullets after this
  quiet period), `TTS_STREAM_ENGINE` (`edge-tts` | `say`),
  `TTS_STREAM_TINT` (bound-pane background colour, empty to disable).
- **Enable-time recap ("framing")**: on `Ctrl+b o`, the recent transcript is
  summarized (codex, same backend as `Ctrl+b p`) and spoken first — "Recap.
  …" — while a Tink cue plays during preparation; live streaming is gated
  behind it (`framing.lock`) and starts from the moment of enablement.
  `TTS_STREAM_FRAMING=0` disables. (`stream-framing.sh`)
- **Listenable rewrite phase**: settled text goes to a `raw/` queue and
  `stream-rewrite.sh` rewrites each batch into natural narration via codex
  before synthesis (paths/hashes/code become spoken references, not
  characters). Batching is self-pacing (~one codex call of lag); latency
  guards keep it honest: short plain-prose batches (< `TTS_STREAM_REWRITE_MIN_CHARS`,
  220) skip codex entirely, calls are capped at `TTS_STREAM_REWRITE_TIMEOUT`
  (20s), and any failure/timeout trips a `TTS_STREAM_REWRITE_COOLDOWN` (120s)
  circuit breaker during which batches pass through raw — a degraded codex
  taxes at most one batch, not every batch. `TTS_STREAM_REWRITE=0` reverts
  to raw + heuristics permanently.
- **Never repeats**: a rolling 400-line spoken memory guarantees a line heard
  once is not spoken again (BUG-023); lifecycle + anchor diagnostics persist
  in `/tmp/para-llm-tts/stream.log`.
- **Working heartbeat (the single ambient tone)**: a soft "sticks rubbing"
  scrape loops whenever the bound pane's Claude is working or thinking and the
  voice is silent — it fills the gap right after you send so, eyes-free, you
  know the prompt landed and needn't repeat "send". The design goal is one
  tone and silence *only* when the agent is idle/waiting for you:
  - It is the SAME sound during live work (`stream-watcher.sh` heartbeat) and
    during recap/digest preparation (`stream-framing.sh` "preparing" cue,
    which no longer uses the old Tink) — and the heartbeat suppresses itself
    while `framing.lock` exists so the two never double up.
  - It ducks out for narration (the voice is playing — not silence), for
    dictation (the mic is open, a beat would leak into whisper), and while
    paused; it stops the instant the pane goes ready/needs-action.
  - It is also silent while the agent is **blocked on your answer** — a
    permission prompt, the trust dialog, a plan/continue confirmation. This is
    read AUTHORITATIVELY from Claude Code's hook-published state (below), which
    marks these `blocked`; no dialog-chrome matching in the normal path.
  - The ready/needs-action **transition chimes** (`TTS_STREAM_READY_SOUND` /
    `TTS_STREAM_ACTION_SOUND`) are therefore optional and disabled in this
    user's config — the heartbeat *stopping* is the "your turn" cue, keeping
    idle truly silent. Set them back to sound paths to re-enable.
  - **State source (`is_working`)**: primary signal is Claude Code's own hooks
    (`state-tracker.sh` writing `/tmp/claude-state/by-cwd/<cwd>.json`:
    `working` / `ready` / `blocked` / `ended`). `blocked`/`ended` →
    authoritative silence. For "a turn is running right now" it reads Claude's
    `esc to interrupt` status text from the live footer — the one on-screen
    string still used — which survives both the unreliable `Stop` hook (stale
    `working` → footer already cleared → silence) and the absent
    `UserPromptSubmit` hook (initial thinking = stale `ready` → footer already
    shows the turn → plays). No hook file (older session) → degrades to a
    footer + `awaiting_user` dialog-pattern heuristic. See ADR-011.
  - Sounds are synthesized with `sox` into `/tmp/para-llm-tts/` on first use:
    `working-sticks.wav` (default) and a tonal `working-cricket.wav` alternate
    (`-t wav` forces the container so the atomic `.part` temp encodes).
  - Config: `TTS_STREAM_WORKING_ENABLED` (1), `TTS_STREAM_WORKING_SOUND` (own
    file; empty = sticks), `TTS_STREAM_WORKING_VOLUME` (1),
    `TTS_STREAM_WORKING_GAP` (1.1s). Owned by `stream-watcher.sh` as a child
    loop, torn down with the mode.
- **Hands-free voice commands** (`plugins/stt/wake-listener.sh`): while speak
  mode is on, `whisper-stream` (tiny.en, auto-downloaded) listens
  continuously for three single words (stem-matched on short utterances, so
  "transcription"/"transcribed" also work):
  - **"transcribe"** — toggles dictation. Start: chime, playback truly
    silenced (loop frozen + in-flight afplay killed), red `🎤DICTATE` chip,
    sox records. Again: chime, full-quality transcription (base.en), toggle
    word stripped from the edges (clipped/courtesy "stop" variants too),
    text injected into the bound pane WITHOUT Enter, playback resumes.
  - **"repeat"** — re-runs the recap (spoken summary of the pane), through
    the mode's own audio queue. Implies "play": a standing pause is cleared
    so the recap is always audible (BUG-026).
  - **"send"** — presses Enter in the bound pane (submits the dictation).
    Accepts the "sent" mishearing and repeated bursts ("send send send");
    confirms with its own distinct sound (`STT_WAKE_SEND_SOUND`, default
    Hero.aiff) so submission is unmistakable over narration (BUG-027).
  - **"diagnostic"** — speaks a pipeline health report (worker liveness,
    queue depths, pause/suspend state, edge-tts reachability, codex
    presence) via local `say`, deliberately bypassing the stream queue so
    it works even when the pipeline is what's broken.
  Feedback protection: while TTS audio is in flight only a one-word
  utterance triggers; 3s cooldown after each dictation; word-prefix matching
  (never substring). Safety: silence/RMS guard, 120s max dictation, listener
  dies with the mode, sox + whisper-stream mic sharing verified on macOS.
  Config: `STT_WAKE_ENABLED` (default 1), `STT_WAKE_TRANSCRIBE_WORD`,
  `STT_WAKE_REPEAT_WORD`, `STT_WAKE_SEND_WORD`, `STT_WAKE_MAX_DICTATION`.

**File**: `plugins/tts/toggle-stream.sh`, `plugins/tts/stream-watcher.sh`,
`plugins/tts/stream-step.py`, `plugins/tts/stream-synth.sh`,
`plugins/tts/stream-player.sh`, `plugins/tts/stream-status.sh`

---

## Key Bindings Summary

| Binding | Action |
|---------|--------|
| `Ctrl+b c` | Create/resume feature environment |
| `Ctrl+b k` | Cleanup feature environment |
| `Ctrl+b v` | Command Center (focused agent = big main pane) |
| `Ctrl+b t` | Remote management menu |
| `Ctrl+b r` | Manual restore Claude sessions |
| `Ctrl+b a` | Voice input: record, then transcribe into pane |
| `Ctrl+b p` | Voice playback: speak/stop latest pane output |
| `Ctrl+b o` | Speak mode: stream agent output as speech (one pane) |
| `Ctrl+b P` | Read what you just selected aloud, verbatim (again to stop); in speak mode, say "read that" |

---

## Directory Conventions

```
~/code/
├── ProjectName/              # Base repos (no dashes in name)
├── para-llm-directory/       # This tool
└── envs/                     # Feature environments
    └── ProjectName-feature/
        └── ProjectName/      # Cloned repo
```

### 12. "rewind" vs "repeat" vs "recap" — three scopes

Both are voice commands in speak mode (`Ctrl+b o`), and they deliberately do
different things:

Three commands, three scopes, smallest to largest:

| | `rewind` | `repeat` | `recap` |
|---|---|---|---|
| scope | **-1 block**, and it steps | the whole **latest agent turn** | last **5 turns**, both sides |
| what you hear | verbatim | verbatim | a new spoken briefing |
| model call | none | none | yes (sonnet) |
| latency | immediate | immediate | ~7s |
| use it when | you lost one sentence | you missed the exchange, or want it from the top | you stepped away |

**`rewind` steps.** Say it twice and you are two blocks back, the way a tape
works; replaying one fixed block forever made the second "rewind" identical to
the first. The cursor resets whenever fresh narration arrives, because "one
block back" is relative to where the voice actually is, not to wherever you last
rewound to. It bottoms out with "already at the oldest" rather than silently
repeating.

**`repeat`** replays the whole current turn rather than the last block. A turn
usually spans several narration blocks, so replaying only the last one — which
is what `rewind` did before — gave you the tail of the thing you missed. The loop
keeps `cur` and `prev` turn buffers, rotated on a turn boundary emitted by
`AgentSource.extract` as a `kind="turn"` chunk. `repeat` prefers `cur` (you are
mid-turn) and falls back to `prev` (the turn just finished).

**`rewind` is an alias for `repeat`.** Deliberate: "repeat" was renamed to
"recap" in the first place because the mic echo guard drops any command word the
narration is currently speaking, and narration says "repeat" often. `rewind` is
a word narration rarely uses, so it always gets through. Saying "repeat repeat"
also works — a clean burst bypasses the echo guard by design.

**`recap` narrowed from 12 turns to 5.** The wide window existed because recap
had to serve both needs at once and the model was left to find where the story
started (ADR-012). With `repeat` covering "say that again", recap can be what
its name suggests. The boundary-finding still runs, in a smaller window.

**Config**: `STT_WAKE_REPEAT_TURN_WORD` (repeat), `STT_WAKE_REPEAT_WORD` (recap),
`SPEAKLOOP_RECAP_TURNS` (5).

**File**: `plugins/stt/wake-listener.sh`, `prototype/speak_loop.py`,
`prototype/agent_source.py`

---

### 13. Read a Selection Aloud (`Ctrl+b P`)

Select any text, press `Ctrl+b P`, and it is read **verbatim** in the speak-mode
voice (Kokoro `am_michael`, falling back to `say`). Press `Ctrl+b P` again — or
`Ctrl+b p` — to stop. No summarizing: you chose exactly what to hear.

**By voice, in speak mode**: select, then say **"read that"** (or "read this").
- Light framing is fine: "okay, read that", "can you read that out loud".
- A sentence containing it is not a command: "did you read that" and "I read
  that one" do not fire.
- Saying it again reads the *new* selection, replacing the reading in progress
  (`--restart`) instead of toggling it off.
- While a selection is being read, **"pause"** pauses the reading and **"play"**
  resumes it from the start of the cut sentence. **"cancel"** stops it.
- Dictation pauses the reading while you talk.
- The phrases are configurable: `STT_WAKE_READ_PHRASES`, `|`-separated (empty
  disables the command).
- Matching detail: the phrase is bound into one token ("readthat") on both
  sides of the echo guard, so the narration saying "that" cannot eat yours.

- **Source is the macOS clipboard**, because it is the one place every way of
  selecting reaches. A drag in a **Claude Code pane never reaches tmux**: Claude
  Code turns on mouse tracking (`#{mouse_any_flag}` = 1), so tmux forwards the
  drag to it, and it copies on select (`copyOnSelect`, default on). A drag in
  any other pane is tmux copy mode, now piped to `pbcopy` (`copy-command`, set
  by `install.sh`, because iTerm2 ignores tmux's OSC 52 by default). Option+drag
  then Cmd+C (iTerm2's own selection) lands there too.
- **Passwords are never read.** A clipboard item a password manager marks with
  `org.nspasteboard.ConcealedType` (or `TransientType`, or a 1Password type) is
  refused with a message instead.
- **Cleanup only, same words**: terminal hard-wraps are rejoined; Claude Code's
  `⏺`/`⎿` glyphs, box-drawing borders and markdown marks are dropped; each list
  item becomes its own sentence so the voice pauses between them.
- **Fast first word**: a ~90-char opening chunk (`TTS_SELECTION_FIRST_CHARS`),
  the rest synthesized ahead on two workers while it plays. Measured 1.9s to
  first audio at load 12, versus 6.6s with speak mode's 240-char opener.
- **With speak mode on**, the narration is held through the speak loop's own
  pause file and released when the reading ends. A pause that was already yours
  is left alone. "Resume" during a reading (a "recap", say) means resume *after*
  it: the listener hands the pause to the reader rather than lifting it. The text is published
  to `<spool>/tts.speaking`, so the wake listener's echo guard does not hear a
  selection containing "send" as a command.
- One reading at a time; it also silences a `Ctrl+b p` playback in progress.
- Limits: `TTS_SELECTION_MAX_CHARS` (default 20000).

**File**: `plugins/tts/speak-selection.py`, `plugins/tts/kokoro-start.sh`
(shared with `toggle-speak.sh`), `plugins/tts/toggle-tts.sh` (Ctrl+b p stops a
reading), `install.sh` (binding + `copy-command`),
`plugins/stt/wake-listener.sh` ("read that", `do_read`, `matches_read`,
`bind_phrases`, and the reading's pause / play / cancel)
**Test**: `python3 tests/test-speak-selection.py` (36 cases, no audio, no
Kokoro); `/bin/bash tests/test-command-matching.sh` ("read that" sections)
