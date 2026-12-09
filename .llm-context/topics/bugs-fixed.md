# Bugs Fixed

## Overview
Log of bugs encountered and fixed in the para-llm-directory project. Each entry documents the cause, fix, and affected files.

## Entry Template

```markdown
### BUG-XXX: Brief Description
**Date**: YYYY-MM-DD
**Symptom**: What the user observed
**Cause**: Root cause of the issue
**Fix**: How it was resolved
**File**: path/to/file.ext:line
```

---

## Bug Log

### BUG-001: Auto-close cleanup window
**Date**: 2024 (from commit history)
**Symptom**: After cleaning up a feature branch, the tmux popup window remained open
**Cause**: Missing `tmux kill-window` after successful deletion
**Fix**: Added `tmux kill-window` at the end of successful cleanup flow
**File**: `tmux-cleanup-branch.sh:119`

### BUG-002: Session terminates when closing last window
**Date**: 2026-01-18
**Symptom**: When using `ctrl+b k` with only one window in the tmux session, selecting "Just close window" or completing a cleanup would kill the entire tmux session. Reopening and using `ctrl+b v` would show "there are no windows".
**Cause**: `tmux kill-window` was called unconditionally. When the last window in a session is killed, tmux terminates the entire session (default tmux behavior).
**Fix**: Added `safe_kill_window()` function that checks window count before killing. If it's the last window, displays a message instead of killing.
**File**: `tmux-cleanup-branch.sh:5-16` (new function), `tmux-cleanup-branch.sh:54`, `tmux-cleanup-branch.sh:132`
**PR**: #8

### BUG-003: New feature opens in separate window instead of command center
**Date**: 2026-01-18
**Symptom**: When in command center view (`ctrl+b v`) and creating a new feature with `ctrl+b c`, the new window opens separately instead of appearing as a new tile in the command center.
**Cause**: `tmux-new-branch.sh` always created new windows with `tmux new-window`, which creates a standalone window. The command center had no knowledge of newly created windows.
**Fix**: Added `create_feature_window()` helper function that checks if command center exists and, if so, joins the new pane to it with `tmux join-pane`, reapplies tiled layout, and sets the pane title.
**File**: `tmux-new-branch.sh:10-46` (new function), lines 158, 206, 235, 279

### BUG-004: Command center creates zombie window
**Date**: 2026-01-20
**Symptom**: After opening and closing command center, an extra window with wrong pane remained in `ctrl+b w` list
**Cause**: `create_command_center()` used `swap-pane` for the first pane, which left the original window alive with an empty shell. Remaining panes used `join-pane` which killed their windows.
**Fix**: Changed to use `join-pane` for ALL panes uniformly, then kill the auto-created empty shell pane
**File**: `tmux-command-center.sh:138-185`

### BUG-005: Command center freezes tmux on open
**Date**: 2026-01-20
**Symptom**: After `ctrl+b v`, tmux became completely unresponsive. Couldn't interact or even use `ctrl+b w`. Had to kill terminal and reattach.
**Cause**: Background processes started with `&` weren't fully detached. tmux's `run-shell` waits for child processes, and the state-detector processes inherited file descriptors that kept the connection open.
**Fix**: Start background processes with `nohup ... </dev/null >/dev/null 2>&1 &` to fully detach from parent
**File**: `tmux-command-center.sh:218-226`, `plugins/claude-state-monitor/monitor-manager.sh:92-95`

### BUG-006: State detector always shows "Waiting for Input"
**Date**: 2026-01-20
**Symptom**: Status indicator never changed to "Working" even when Claude was running commands
**Cause**: Prompt detection checked for `❯` anywhere in last 5 lines, but `❯` also appears in conversation history (user messages). Detector always found a match.
**Fix**: Changed to check for `❯` at the START of a line only (`grep -qE '^[[:space:]]*❯'`), which matches the actual prompt, not history
**File**: `plugins/claude-state-monitor/state-detector.sh:42-51`

### BUG-007: Claude Code Stop hook never fires
**Date**: 2026-01-20
**Symptom**: State stayed "working" after Claude finished its turn. "Waiting for Input" only appeared after polling delay.
**Cause**: Claude Code's `Stop` hook appears to not fire reliably (or at all). Hooks for `PreToolUse` and `PostToolUse` work, but `Stop` does not update state files.
**Fix**: Removed reliance on hooks for state detection. Simplified to pure terminal-based detection (prompt visibility for Claude, child processes for regular terminals).
**File**: `plugins/claude-state-monitor/state-detector.sh` (full rewrite), `.llm-context/topics/product-features.md` (updated docs)

### BUG-008: Ctrl+b k in command center kills all windows
**Date**: 2026-01-20
**Symptom**: In command center, selecting "Just close window" from `Ctrl+b k` killed all windows except command center
**Cause**: `safe_kill_window()` called `tmux kill-window` without checking if we're in command center. This killed the command center window which contained all joined panes.
**Fix**: Added `in_command_center()` check. When in command center, kill just the active pane and reapply tiled layout instead of killing the window.
**File**: `tmux-cleanup-branch.sh:8-49`

### BUG-009: Installation always uses hardcoded ~/code directory
**Date**: 2026-01-22
**Symptom**: When installing para-llm-directory, it always creates environments in `~/code/envs` regardless of where the user's repositories are actually located.
**Cause**: `CODE_DIR` and `ENVS_DIR` were hardcoded at the top of multiple scripts (`tmux-new-branch.sh:3-4`, `envs.sh:7`, `tmux-cleanup-branch.sh:3`) as `$HOME/code` and `$HOME/code/envs`.
**Fix**:
1. Created `para-llm-config.sh` - a configuration loader that reads from `~/.para-llm/config`
2. Updated `install.sh` to prompt user for their preferred directories during installation
3. Updated all scripts to source `para-llm-config.sh` instead of hardcoding paths
**Files**: `para-llm-config.sh` (new), `install.sh:6-60`, `tmux-new-branch.sh:3-7`, `envs.sh:7-11`, `tmux-cleanup-branch.sh:3-7`

### BUG-011: Ctrl+b k feature cleanup kills unrelated windows
**Date**: 2026-01-23
**Symptom**: When using `Ctrl+b k` from a non-feature window to clean up a feature environment, the current window (and potentially windows in other sessions) were also killed.
**Cause**: Two issues: (1) `safe_kill_window()` was called unconditionally after feature cleanup, killing whatever window the user was in regardless of whether it was the feature window. (2) `tmux list-windows -a` searched across ALL sessions, potentially killing same-named windows elsewhere.
**Fix**: (1) Only call `safe_kill_window()` if the current window's name matches the branch being cleaned up. (2) Removed `-a` flag to scope window search to current session only.
**File**: `tmux-cleanup-branch.sh:173-186`, `tmux-cleanup-branch.sh:196` (removed)

### BUG-010: Claude launched without --dangerously-skip-permissions on new branches
**Date**: 2026-01-22
**Symptom**: When creating a new branch or attaching to a remote branch, Claude was launched without the `--dangerously-skip-permissions` flag, requiring manual permission grants for every action.
**Cause**: Some `tmux send-keys` commands in `tmux-new-branch.sh` used just `claude` or `claude --resume` without the permissions flag, while others correctly included it.
**Fix**: Updated all Claude launch commands to consistently use `claude --dangerously-skip-permissions` (with `--resume` added where appropriate for existing sessions).
**File**: `tmux-new-branch.sh:234`, `tmux-new-branch.sh:263-265`, `tmux-new-branch.sh:307-309`

### BUG-012: Window titles become "unknown" after sleep/wake
**Date**: 2026-02-01
**Symptom**: Window titles in the command center become "unknown" after laptop sleep/wake cycles or terminal session changes.
**Cause**: Pane display files were stored in volatile `/tmp/claude-pane-display/` which gets cleared on system sleep/reboot or by OS cleanup processes.
**Fix**: Move pane display storage to persistent `$PARA_LLM_ROOT/recovery/pane-display/` using the existing bootstrap mechanism (`~/.para-llm-root`). All scripts now read the bootstrap file to find PARA_LLM_ROOT, with fallback to `/tmp` for uninstalled state.
**Files**: `plugins/claude-state-monitor/get-pane-display.sh`, `plugins/claude-state-monitor/state-detector.sh`, `plugins/claude-state-monitor/hooks/state-tracker.sh`, `tmux-command-center.sh`, `install.sh`

### BUG-013: Hooks-based state tracking never updates pane borders
**Date**: 2026-02-01
**Symptom**: When Claude Code hooks fire (PreToolUse, PostToolUse, Stop, etc.), the pane border status labels don't update. Only the polling-based state-detector updates work.
**Cause**: The `state-tracker.sh` script (called by Claude Code hooks) expected a pane mapping file at `/tmp/claude-pane-mapping/by-cwd/<cwd_safe>` containing PANE_ID, PROJECT, and BRANCH. However, this mapping file was never created by any script.
**Fix**: Modified `state-detector.sh` to create the pane mapping file when it starts monitoring a pane. The mapping is indexed by the pane's working directory (CWD) so that `state-tracker.sh` can look up which tmux pane corresponds to the CWD that Claude reports in its hook input.
**Files**: `plugins/claude-state-monitor/state-detector.sh:27-47` (new create_pane_mapping function), `plugins/claude-state-monitor/state-detector.sh:166-173` (cleanup)

### BUG-014: Default CODE_DIR uses ~/code instead of current directory
**Date**: 2026-02-20
**Symptom**: First install defaults `CODE_DIR` to `~/code` instead of the directory the user is currently in, forcing users to manually type their preferred path.
**Cause**: `DEFAULT_CODE_DIR` was hardcoded to `$HOME/code` in both `install.sh` and `para-llm-config.sh`.
**Fix**: Changed `DEFAULT_CODE_DIR` to `$(pwd)` so the installer defaults to wherever the user runs it from.
**Files**: `install.sh:43`, `para-llm-config.sh:10`
**Issue**: #43

### BUG-015: Tool only supports macOS (brew) for dependency installation
**Date**: 2026-02-20
**Symptom**: Linux users cannot install dependencies (fzf, sox, whisper-cpp) because the installer only uses `brew install`.
**Cause**: All package installation commands were hardcoded to use Homebrew (`brew install`).
**Fix**: Added `detect_package_manager()` and `pkg_install()` functions that support brew, apt, dnf, pacman, and apk. Replaced all `brew install` calls with `pkg_install`. Updated error messages in STT plugin scripts to suggest generic package manager usage instead of brew-specific commands.
**Files**: `install.sh:16-37` (new functions), `install.sh:140,148,182` (replaced calls), `plugins/stt/toggle-stt.sh:22,26`, `plugins/stt/transcribe.sh:34`
**Issue**: #44

### BUG-016: STT (Ctrl+b a) transcribes every recording as "you"
**Date**: 2026-05-17
**Symptom**: Every `Ctrl+b a` recording produced the literal string `you` (or sometimes `Thank you.`, `Thanks for watching.`), regardless of what was spoken.
**Cause**: Two layered issues. (1) The terminal app hosting tmux had no macOS microphone permission, so `rec` connected to CoreAudio successfully but received only silence — the WAV file was full-sized but contained ~0.000015 RMS amplitude (essentially noise floor). (2) Whisper's `ggml-base.en` model has a strong prior to emit "you" / "thank you" / "thanks for watching" when fed silent audio (a well-known artifact of its YouTube training data). The 1000-byte file-size floor in `toggle-stt.sh` only catches near-instantaneous taps; it does not catch silent-but-long recordings.
**Fix**: Three guardrails. (1) `toggle-stt.sh` now runs `sox <wav> -n stat` before invoking the transcriber and rejects audio with RMS below 0.003 with the message `STT: no audible audio (RMS=...; check mic permission for your terminal app)`. (2) `rec` stderr now goes to `/tmp/para-llm-stt/rec.log` instead of `/dev/null` so silent-failure modes leave a trail. (3) `transcribe.sh` filters known Whisper hallucination strings (case-insensitive, terminal-punctuation tolerant): `you`, `thank you`, `thank you for watching`, `thanks for watching`, `thanks`, `bye`, `[blank_audio]`, `(silence)`. The filter only matches whole-transcript equality so real speech containing the word "you" passes through. User-side remediation: enable mic permission for the terminal app in System Settings → Privacy & Security → Microphone and relaunch the terminal.
**File**: `plugins/stt/toggle-stt.sh:58-78`, `plugins/stt/transcribe.sh:66-83`

### BUG-017: TTS (Ctrl+b p) computes for a long time then plays two offset voices
**Date**: 2026-06-15
**Symptom**: Pressing `Ctrl+b p` to read a pane aloud would "compute" far longer than normal, then start two overlapping playbacks of the same text offset by a few seconds.
**Cause**: Re-entrancy race in `toggle-tts.sh`. The slow step is an LLM call in `summarize-for-speech.sh` (`claude -p`/`codex exec`) plus `edge-tts`, taking 15–60s. Seeing nothing happen, the user naturally presses `Ctrl+b p` again, and the script had no protection against running `start_playback` twice for the same pane: (1) the start-vs-stop decision (`is_playing`) and the prep claim (`echo $$ > PREP_PID_FILE`) were separated by `acquire_playback_slot`, and that slot logic only steals from *other* panes, so a same-pane re-entry wasn't deduped (TOCTOU); (2) the `TERM`/`INT` trap (`cleanup_on_exit`) never called `exit`, so a prepping instance killed by a second press would, after its foreground child returned, *resume* and fall through to `afplay`; (3) `stop_playback` killed only the bash PID, not its descendants, so the orphaned summarizer/`edge-tts` kept computing. Two concurrent LLM calls also explained the extra-long compute.
**Fix**: (1) Added an atomic per-pane toggle lock (`mkdir`-based mutex at `$TTS_DIR/<pane>.toggle.lock`) around the start-vs-stop decision; the prep slot is now claimed (`echo $$ > PREP_PID_FILE`) *while still holding the lock*, before any slow work, so a second press reliably sees the first as already-preparing and treats its press as a stop. (2) Split the signal trap into `cleanup_on_signal` (TERM/INT) which tears down and `exit 0`s, vs `cleanup_on_exit` (EXIT) — a killed prepping instance can no longer resume into `afplay`. (3) Added `kill_tree()` (recursive `pgrep -P`) used by `stop_playback`/`stop_playback_for_pane` so a stop interrupts the in-flight summarizer/`edge-tts`. (4) Added `still_owner()` guards before `edge-tts` and before `afplay` so an instance stopped/stolen mid-prep aborts without playing. Net effect: one playback per logical start; a second press during prep cleanly stops the first (standard toggle semantics).
**File**: `plugins/tts/toggle-tts.sh:46-90` (helpers), `:191-213` (traps), `:266-294` (ownership guards), `:303-315` (locked dispatch)

### BUG-018: TTS (Ctrl+b p) hangs — "just beeps for a long time"
**Date**: 2026-06-16
**Symptom**: After pressing `Ctrl+b p`, the "preparing" indicator beep (`/System/Library/Sounds/Tink.aiff`) loops for a very long time and speech never starts, so it sounds like a hang.
**Cause**: The ambient beep loop (`start_ambient_loop`, `while true` over `afplay`) runs for the *entire* preparation phase and had no time cap of its own. The prep phase itself had no timeout on either of its slow steps: the LLM summarizer in `summarize-for-speech.sh` (`claude -p`/`codex exec`, normally 15–60s) or the `edge-tts` audio synthesis (a network call to Microsoft). If the summarizer backend hung or the network stalled, the beep looped indefinitely because nothing ever ended the prep phase. BUG-017 fixed double-firing but not the unbounded duration of a *single* prep.
**Fix**: Added timeouts at three layers, using a portable `timeout`/`gtimeout` lookup (GNU coreutils installs it as `gtimeout` on macOS; calls run uncapped if neither is present). (1) `summarize-for-speech.sh` wraps the `claude`/`codex` call in `timeout -k 5 $TTS_SUMMARIZE_TIMEOUT` (default 60s) and, on any non-zero exit, removes the (possibly truncated) output and exits 1 so the caller falls back to the raw pane text instead of speaking a half-finished sentence. (2) `toggle-tts.sh` wraps `edge-tts` in `timeout -k 5 $TTS_SYNTH_TIMEOUT` (default 60s) — note `edge-tts` is **not** local: it opens a `wss://speech.platform.bing.com/...` WebSocket to Microsoft's online read-aloud service (`edge_tts/constants.py`, `communicate.py` via `aiohttp`), so a network stall genuinely hangs here. (3) `start_ambient_loop` gained a hard cap (`$TTS_AMBIENT_MAX_SECONDS`, default 120s, via the subshell's `SECONDS` builtin) as a final safety net so the beep can never loop forever regardless of cause. All three are configurable in `config` (0 disables each cap). Also added a live progress indicator (`set_phase`/`start_progress_loop`) that shows `TTS: <stage> (Ns)` in the status line with a per-stage timer and appends a timestamped trail to `/tmp/para-llm-tts/<pane>.progress.log`, so a hang is now visible and you can tell *which* stage stalled. Verified the timeout with a fake backend that hangs and ignores SIGTERM (SIGKILLed after the grace period, script exits 1, stale output discarded) and the progress loop in isolation (correct per-stage timers; ordering bug found+fixed where `start_progress_loop`'s internal `stop_progress_loop` wiped the just-set phase).
**File**: `plugins/tts/summarize-for-speech.sh:11-37` (timeout helper), `:48-58` (capped backends), `:71-84` (fallback on failure); `plugins/tts/toggle-tts.sh:43-60` (config + timeout lookup), `:223-285` (set_phase / progress loop), `:300-314` (ambient cap), `:333-352` (phases), `:365-378` (edge-tts timeout); defaults in `install.sh:180-195`

### BUG-019: STT (Ctrl+b a) stuck — orphaned recorder holds the mic, every press starts a new recording
**Date**: 2026-06-16
**Symptom**: "STT is broke." `Ctrl+b a` no longer toggles cleanly — a `rec` process stays alive holding the microphone, and pressing the key again starts *another* recording instead of stopping the first. Observed live: `rec -b 16 -c 1 -r 16000 /tmp/para-llm-stt/audio.wav` running with **no** `recording.pid` file present.
**Cause**: `is_recording()` keyed the start-vs-stop decision *solely* on the existence of a valid PID file. If the PID file is removed while the `rec` process is still alive — a desync that can arise from a stop path where `kill` fails but `rm -f "$PID_FILE"` still runs, a rapid double-press race between two backgrounded `run-shell -b` invocations, or an external `kill` of the shell but not its `rec` child — the toggle permanently believes nothing is recording. Every subsequent press then takes the `start_recording` branch, stacking orphaned recorders that each hold the mic. The rest of the pipeline (`rec`→16 kHz WAV→`whisper-cli`) was verified healthy; the WAV is correctly 16 kHz mono despite the `can't set sample rate 16000` *input-device* warning, and mic permission was granted — the failure was purely this state-machine desync.
**Fix**: (1) `is_recording()` gained an orphan-adoption fallback: when no live PID file is found, it `pgrep`s for a running `rec -b 16 -c 1 -r 16000 $AUDIO_FILE` and, if found, writes that PID back to `recording.pid` and returns "recording" — so the next press *stops* the orphan instead of stacking a new one. (2) `start_recording()` now `pkill`s any pre-existing recorder on `$AUDIO_FILE` before spawning a fresh `rec`, as a belt-and-suspenders guard so a stray can never accumulate. (3) Fixed `stt-status.sh` reading the PID from `/tmp/claude-stt/recording.pid` while everything else uses `/tmp/para-llm-stt/` — the `REC` status indicator could never have lit. User-side remediation for an already-stuck session: `kill <pid>` the orphaned `rec` once (`pgrep -fl 'rec -b 16'`); after this fix the toggle self-heals.
**Follow-up**: A wedged orphan (`STAT=S`, alive ~24h) survived the in-script `kill` — sox installs its own SIGTERM handler and can ignore TERM during CoreAudio teardown, so adoption alone didn't clear it. Added `kill_recorder()` which sends SIGTERM, waits ~3s, then escalates to an uncatchable `kill -9`. Used by both `stop_and_transcribe` and the pre-start orphan guard (the guard now loops `pgrep`→`kill_recorder` instead of a single `pkill -TERM`). User-side: a stuck pre-fix orphan needs `kill -9 <pid>` once (`kill` alone won't take it).
**File**: `plugins/stt/toggle-stt.sh:38-54` (orphan adoption), `:57-72` (kill_recorder), `:84-91` (escalating orphan guard), `:104-108` (stop path)

### BUG-020: Speak mode (Ctrl+b o) silent on real Claude Code panes
**Date**: 2026-07-14
**Symptom**: Speak mode showed its 🔊SPEAK status indicator but never spoke anything from a pane running Claude Code, even as responses streamed. Worked fine in plain shell panes during development testing.
**Cause**: Two compounding issues. (1) Claude Code's TUI runs on the **alternate screen** (`alternate_on=1`, empty history), so `capture-pane -S -` returns only the ~viewport, and every line **shifts position** as output scrolls — the index-based common-prefix anchor could never hold. (2) The current Claude Code chrome (spinner `✶ Working… (12s · ↓ 6.1k tokens)`, `❯` prompt, `──` separators, live tool timers) was not filtered before diffing, so 4–5 tail lines churned every poll; the churn always exceeded the 3-line tail tolerance, so every poll took the "screen rewrite" resync path and re-anchored past all new text — swallowing everything.
**Fix**: `stream-step.py` rewritten: (1) all churn-prone chrome is dropped **before** diffing (spinners, prompts, separators, tool lines, token counters, keyboard hints), so cur/prev only contain speakable transcript lines; (2) anchoring is now by **content** — the last ≤8 consumed lines are located as a block (last occurrence, progressively shorter suffixes for scroll-off) in each new capture, making the diff immune to line-index shifts from alternate-screen scrolling. Verified by replaying real Claude Code captures and an alt-screen fake-TUI simulator end-to-end.
**Gotcha for future capture work**: `tmux display-message -pt <dead-pane>` exits 0 (falls back to another target) — pane liveness needs `list-panes -a` + exact match (already handled in `stream-watcher.sh`).
**File**: `plugins/tts/stream-step.py`, `plugins/tts/stream-watcher.sh`

### BUG-021: Speak mode turned ALL pane borders magenta
**Date**: 2026-07-14
**Symptom**: Pressing `Ctrl+b o` painted every pane border in the command-center window magenta, not just the bound pane.
**Cause**: `pane-border-style` / `pane-active-border-style` are **window** options; `tmux set-option -pt <pane>` silently stores them at window scope (verified empirically on tmux 3.6a), so "per-pane" border styling colored the whole window.
**Fix**: The toggle only sets `@speak_on` (a real pane-scoped user option); the magenta styling lives in GLOBAL `pane-border-style` / `pane-active-border-style` values as `#{?#{@speak_on},fg=colour201 bold,...}` format conditionals evaluated per pane at draw time — the same pattern as tmux's default active-border conditionals, which the fallback branch preserves.
**File**: `plugins/tts/toggle-stream.sh` (mark_pane/unmark_pane), `install.sh` (global styles)

### BUG-022: Speak mode workers died at startup — status-script race
**Date**: 2026-07-14
**Symptom**: `Ctrl+b o` showed the indicator, but nothing was ever spoken; all three workers were dead with no logs, an intact spool, and `stream.pane` cleared.
**Cause**: `toggle-stream.sh` wrote `stream.pane` first, then `mark_pane` — whose pane-option change triggers a status-line redraw. `stream-status.sh` ran in that window, found `stream.pane` set but `watcher.pid` not yet written, declared the mode stale, and deleted `stream.pane`. Every worker then exited on its first mode check. The race window was widened by mark_pane's tmux round-trips sitting between the two writes.
**Fix**: Three layers: (1) workers and their PID files are set up BEFORE `stream.pane` is announced; (2) each worker waits up to ~2s for the mode file instead of exiting on a not-yet-on mode; (3) the status script only treats `stream.pane` as stale after a 15s grace period.
**File**: `plugins/tts/toggle-stream.sh`, `plugins/tts/stream-watcher.sh`, `plugins/tts/stream-synth.sh`, `plugins/tts/stream-player.sh`, `plugins/tts/stream-status.sh`

### BUG-023: Speak mode looped the same messages repeatedly
**Date**: 2026-07-14
**Symptom**: Speak mode re-spoke the same Claude messages over and over instead of only new text.
**Cause**: When the anchor's newest lines flicker (overlay, re-render, expanding tool output pushing prose out of the viewport and back), the anchor match falls back to an earlier block and still-visible text "re-settles" — every flicker cycle replayed it.
**Fix**: Rolling spoken-lines memory (`spoken.recent`, last 400 lines) in `stream-step.py`: a settled line heard before is never queued again, so anchor confusion degrades to a silent no-op. The anchor still advances over ALL settled lines to track screen position. Suppression/resync events are mirrored to the persistent `/tmp/para-llm-tts/stream.log` (the in-spool events.log dies with the spool on teardown, which had destroyed post-mortem evidence twice).
**Trade-off**: an identical line genuinely repeated within recent memory stays silent.
**File**: `plugins/tts/stream-step.py`

### BUG-024: Speak indicator — frame vanished on focus change; label showed an unknown branch
**Date**: 2026-07-14
**Symptom**: The magenta frame disappeared as soon as another pane was focused, leaving no way to tell which pane was bound; the status chip read "SPEAK accounts-local-identity", a name the user didn't recognize.
**Cause**: (1) Tiled pane borders are SHARED between neighbours; on focus change the active pane's frame overpaints the shared segments, so a border is inherently focus-dependent. (2) The label used `git branch --show-current`, but agents switch branches inside env worktrees mid-session — the chip showed the agent's transient branch, not the env.
**Fix**: (1) The bound pane gets a purple background tint via per-pane `window-style` (verified truly pane-scoped, unlike `pane-border-style`/BUG-021; applied with `set-option -p`, not `select-pane -P`, which can move focus). Focus-independent; `TTS_STREAM_TINT` configures it, empty disables. (2) Label priority is now env dir name > branch > basename, resolved once at enable time.
**File**: `plugins/tts/toggle-stream.sh`, `plugins/tts/stream-watcher.sh`

### BUG-025: Speak mode went permanently silent — anchor pinned to the tab bar
**Date**: 2026-07-14
**Symptom**: `Ctrl+b o` played its recap, then never spoke again as Claude streamed new text. No resyncs, no errors; the watcher just never settled anything (`raw/.next` stayed 1).
**Cause**: Two compounding issues. (1) Claude Code's bottom tab bar (`⧉ coverage · …`) and todo chrome (`✔ …`, `… +77 completed`) weren't filtered, and the tab bar is always the LAST captured line. (2) The anchor-shrink path (`anchor = matched` when nothing settled) let repeated trims whittle the 24-line anchor down to just that tab-bar line — whose last occurrence is the end of the transcript, so "after the anchor" was permanently empty and nothing could ever settle.
**Fix**: `⧉ ✔ ✖ ✗` and leading-`…` lines added to the streaming drops; the anchor no longer shrinks on no-settle polls (find_anchor_end re-trims stale lines each poll anyway — the anchor only advances when text is consumed). Regression case "tabbar" pins the scenario.
**File**: `plugins/tts/stream-step.py`

### BUG-026: "repeat" while paused played beeps but no recap
**Date**: 2026-07-19
**Symptom**: Saying "repeat" played the ack and the preparing Tinks, the recap was generated and enqueued ("enqueued recap: 2 chunk(s)" in stream.log) — but nothing was ever spoken.
**Cause**: The user had said "pause" minutes earlier (player SIGSTOPped, `paused` flag set) and never "play". `do_repeat` didn't check `PAUSED` — it enqueued the recap into a frozen player. The beeps come from the listener/framing processes directly, so they play regardless, which made the mode look alive while its output channel was suspended.
**Fix**: Asking to hear the recap is an unambiguous request for audio: `do_repeat` (also serving "digest") now clears the pause and resumes playback before framing runs.
**File**: `plugins/stt/wake-listener.sh` (do_repeat)

### BUG-027: "send" often didn't fire — and when it did, the tone was inaudible
**Date**: 2026-07-19
**Symptom**: Saying "send" frequently produced no tone, so eyes-free there was no way to know whether the prompt was submitted. Repeating "send" in frustration ("Send. Send. Send. Send.") never triggered either — the words landed inside the dictation as content. Historical log check: every send that *triggered* also sent Enter and acked (94/94), so all silent failures were recognition misses.
**Cause**: Four compounding issues. (1) whisper-stream noise annotations (`[BLANK_AUDIO]`, `[MUSIC PLAYING]`, `(clicking)`) were counted as words, so the strict one-word-while-speaking rule rejected real sends (and `[MUSIC PLAYING]` once *triggered* "play"). (2) Whisper renders clipped "send" as "sent"/"sand" etc.; the word-prefix stem match rejected all of them — the mishearing-alias treatment existed for "transcribe" ("subscrib") but not for the shortest, most collision-prone word in the set. (3) The dictation-close rule required ≤2 words ending in "send", while transcribe-end tolerates ≤6 — a same-segment close ("...make it purple. Send.") or any send-burst could never match. (4) `do_send` was the only command whose ack plays while narration continues (pause/forward/rewind silence the player first), and Pop.aiff is the subtlest of the system sounds — masked.
**Fix**: `normalize()` strips bracketed/parenthesized annotations before matching; "sent" accepted as an exact-word alias (never a prefix — "sentence" must not submit); all-send bursts match in any state except while TTS audio is in flight (narration about the send command must never press Enter — the a028ec9 cascade class); dictation close additionally accepts the raw segment ending with "Send."/"Sent." as its own punctuated sentence (≤12 words); send confirms with its own louder sound (`STT_WAKE_SEND_SOUND`, default Hero.aiff). Verified with a 28-case extraction harness against the real functions.
**File**: `plugins/stt/wake-listener.sh`

### BUG-028: Narrator read the user's own queued messages back to them
**Date**: 2026-07-19
**Symptom**: While a long agent turn ran, speak mode spoke the user's own dictated/queued messages (observed live: a queued "…Send. Send. Send. Send." tail was narrated).
**Cause**: `❯`-prefixed rows are dropped per-line, but long user messages **wrap**, and the wrapped continuation rows carry no marker — a 2–3 space indent that per-line patterns can't distinguish from agent-prose wraps (which must be spoken). The input-box structural cut (BUG-020 era) doesn't cover the queued-messages region above it.
**Fix**: Block-aware `filter_speakable()` in `stream-step.py`: a continuation line belongs to whatever opened its block — `❯`/`⎿` blocks suppress their continuations, `⏺` prose keeps its own; a blank line ends suppression (keeps plain-shell panes mostly narratable). Trade-off: in a bare shell pane, command output that immediately follows a `❯` prompt with no blank line is no longer spoken.
**File**: `plugins/tts/stream-step.py`

### BUG-029: Speak mode truncated responses mid-sentence (freshness cap vs pause-batching)
**Date**: 2026-07-20
**Symptom**: Live narration "talks for a little while and then just stops" — spoken responses are shorter than the agent's actual output and cut off mid-sentence.
**Cause**: The synth AND player both skip any chunk whose audio file is older than `TTS_STREAM_MAX_LAG_SECS` (was 30s in stream mode). The pause-batched emission (c05af95) hands the pipeline a whole turn as ONE block of ~8-10 chunks enqueued at the same instant; the player plays them strictly in order at ~12-14s of speech each, so the block's tail chunks are legitimately 40-120s old by the time they are due — well past a 30s cap — and get skipped. So every multi-chunk turn lost its tail. The 30s cap was tuned for the retired per-sentence trickle (chunks created ~as fast as played); it was never resized when batching concentrated output into blocks. NOT rewrite-shortening (verified: codex passes conversational text through at ~100%) and NOT a settling bug.
**Fix**: Raised the stream-mode default cap to 180s (synth + player + install + live config), sized to fit a full `TTS_STREAM_MAX_PENDING` (1500-char) batch plus margin, so coherent turn-batches play to completion. Catch-up/sprint rates still bound the lag within a batch, and inter-turn quiet drains it. Trade-off: on a genuinely long turn, playback can now lag further behind the screen rather than dropping content — the opposite of the old "freshness beats completeness" default, matching the user's repeated preference for completeness. `0` disables skipping entirely; lower values trade completeness for freshness.
**File**: `plugins/tts/stream-player.sh:24-33`, `plugins/tts/stream-synth.sh:34-39`

### BUG-030: Dictation stranded UNSENT — "send" pressed Enter before large text landed
**Date**: 2026-07-20
**Symptom**: On an idle Claude Code pane, a dictated message sat in the input box never submitted (observed live on thread2: `❯ Yes, pull the 6 defects and 8 golden-updates`). Eyes-free the user reported "send doesn't work… I transcribe things and then they vanish." The wake log confirmed the pattern: large combined dictate+send takes (419, 520, 648 chars) logged `injected` then `Enter sent` in the SAME second, immediately followed by a frustrated repeat "Send." a few seconds later — while small takes (21, 122 chars) submitted on the first try and drew no repeat.
**Cause**: The `send-end` path injected the transcript with `tmux send-keys -l "$text"`, waited a **fixed `sleep 0.4`**, then pressed Enter. Claude Code ingests a big paste asynchronously (materializing it into the input model / a "[Pasted text]" chip); under machine load 0.4s often expired before the text had landed, so the Enter submitted an empty box and the transcript was stranded. The lag scaled with dictation size — exactly matching "big takes fail, small takes work." (Ruled out: inject and Enter always target the same fixed per-listener `$PANE_ID`, so a mid-flow "window" move can't split them — no cross-pane divergence.)
**Fix**: Replaced the blind `sleep 0.4` with `wait_input_ready`, which polls `capture_input_region` — the text between Claude Code's bottom-most pair of `─` rules, prompt/nbsp stripped — and returns only once the input box is non-empty AND unchanged across two reads (done streaming), capped at 2.5s so a busy/streaming pane still submits best-effort. Enter now fires after the whole message has verifiably landed. Also collapse stray CR/LF in the transcript to spaces before injecting so a newline can't fragment the message. Returns in ~0.25s on a settled box (faster than the old fixed sleep). Verified with a function-extraction harness against live panes (non-empty box → text; empty box → returns best-effort at the cap). Window-while-talking, send-burst matching, voice.active ducking, and the "sent" alias are untouched.
**File**: `plugins/stt/wake-listener.sh` (end_dictation, capture_input_region, wait_input_ready, send-end branch)

### BUG-031: New speak loop spoke raw markdown/jargon "not meant to be spoken"
**Date**: 2026-07-23
**Symptom**: The new tail→rewrite→speak prototype loop (`Ctrl+b o`, `prototype/speak_loop.py`) narrated "a ton of technical details clearly not meant to be spoken." The live log's `▶` lines still carried `**bold**`, `` `day_coverage` ``, `expected_count`, and `-` bullet markers — i.e. the raw transcript block, not rewritten speech.
**Cause**: The worker did `narr = rewrite(ch.text, args.model) or ch.text` — on a rewrite failure it fell back to speaking the **raw** agent text (markdown + identifiers), the exact opposite of the loop's purpose. And failures were frequent: `claude -p --model haiku` takes 18–30s on a ~2.5k-char block (measured: 20/26s from project/empty cwd; MCP/CLAUDE.md loading was NOT the cost) and hit the 30s timeout on ~half of large blocks. No API key is set, so the streaming-API path from MIGRATION-DESIGN isn't available — the rewrite is stuck on the slow CLI.
**Fix**: Three changes in `prototype/speak_loop.py`. (1) **Never speak raw** — on failure, retry once with more time, then *skip* the block (silence beats gibberish; text is still on screen). (2) **`split_block()`** breaks a large block into ~700-char pieces on paragraph→sentence boundaries; each rewrites in ~8–14s instead of ~25s, so it rarely times out and pipelines properly (piece N+1 rewrites while piece N plays, and rewrite time < speech duration so lag doesn't grow). (3) **`despeak()`** strips residual markdown (`` ` `` `*` `#` `|` `>` `~`, list markers) as a safety net so TTS never reads a symbol aloud even if a rewrite leaves one. Timeouts raised to 45s primary / 75s retry to absorb `claude -p` variance (an occasional ~34s outlier regardless of size). Verified offline: a 2586-char block → 5 pieces → clean natural speech, no markdown left.
**File**: `prototype/speak_loop.py` (worker, `split_block`, `despeak`)

### BUG-032: New loop — "repeat" played the sticks (no recap) and lost the indicators
**Date**: 2026-07-23
**Symptom**: Under the new speak loop, saying "repeat" produced the "sticks rubbing together" sound but never a recap; and the bottom-right status chip plus the pane-border "🔊 SPEAKING" indicator were gone. User: "repeat should reach back and basically give me framing on where the conversation stands."
**Cause**: Two gaps between the new loop and the old machinery. (1) `wake-listener.sh do_repeat` always launched the OLD `stream-framing.sh` recap worker — its "preparing" beeper is the sticks, and its audio is enqueued into the old player, which isn't running under the new loop, so nothing was spoken. (2) `toggle-speak.sh` set only `@speakloop` + a window tint; it never set `@speak_on` (which drives the magenta border + "🔊 SPEAKING" chip) nor wrote `stream.pane` + `<spool>/watcher.pid` that `stream-status.sh` needs for the bottom-right chip. Worse, `stream-status.sh` deletes `stream.pane` after 15s when no live `watcher.pid` is found — which would also have killed the wake-listener's `mode_active()` gate.
**Fix**: (1) **Native recap** in `speak_loop.py`: a `recapper` thread watches `SPEAKLOOP_REPEAT_FILE`; on touch it pulls the last ~6 transcript blocks (~3.5k chars), asks `claude -p` (new `RECAP_PROMPT`) for a 2–4 sentence spoken "where things stand" update, and plays it via a new `prio_q` the player drains before pending narration. `do_repeat` now, when `SPEAKLOOP_PAUSE_FILE` is set (new loop), just touches the repeat file + acks — no stream-framing, no sticks. Verified: ~8s, clean spoken framing. (2) **Indicators**: `toggle-speak.sh` now points the wake-listener spool at `/tmp/para-llm-tts/<safe>.stream`, writes `watcher.pid` (the speak_loop pid) + `label` there, sets `@speak_on 1`, and writes `stream.pane` — so the existing `stream-status.sh` chip, magenta border, and PAUSED/DICTATE states all light up (and `stream.pane` is no longer reaped as stale).
**File**: `prototype/speak_loop.py` (`recap`, `recapper`, `prio_q`, `player`), `prototype/toggle-speak.sh`, `plugins/stt/wake-listener.sh` (`do_repeat` new-loop branch)

### BUG-033: New loop — voice commands still wired to the broken old system
**Date**: 2026-07-23
**Symptom**: Saying "window" exited the command center. More broadly, several voice commands still drove the retired poll-based stream workers, which aren't running under the new loop — so they either did nothing or hijacked the tmux view.
**Cause**: The wake-listener's command handlers predate the new loop. `do_window` called `tmux select-window`/`select-pane` (yanking the user out of the command-center window) and then launched the OLD `toggle-stream.sh` on the target (starting old-mode there, not moving the new loop — this is what left an orphaned `%7` old-mode listener). `do_forward`/`do_rewind` wrote `$SPOOL/player.cmd` for the old player, a dead no-op. `do_diagnostic` inspected old worker pids + queue dirs (`raw`/`chunks`/`audio`) that don't exist in the new loop, so it reported "all workers dead" while the new loop was healthy.
**Fix**: Audited all 11 commands and got the broken ones off the old system, gated on `SPEAKLOOP_PAUSE_FILE` (set only under the new loop). `do_window`, `do_forward`, `do_rewind` are disabled under the new loop (buzz + log) until reimplemented as new-loop operations — no more view hijack or dead-file writes. `do_diagnostic` gets a new-loop branch reporting honest state: narration loop alive?, voice listener (whisper) alive?, paused?, speech service reachable?. Working commands (transcribe, send, pause, play, text-box, repeat, digest) were already correct — pause/play bridge via the shared pause file; repeat/digest via the recap file (BUG-032); send/clear are tmux-level. Also swept orphaned `stream-framing`/old-mode workers.
**File**: `plugins/stt/wake-listener.sh` (`do_window`, `do_forward`, `do_rewind`, `do_diagnostic` new-loop branches)

### BUG-034: New loop — two panes could be active at once; window/forward/rewind + working heartbeat missing
**Date**: 2026-07-23
**Symptom**: Two panes could both be in speak mode (both purple) at the same time. "window" made a bad sound and did nothing useful. "forward"/"rewind" were disabled. And the "sticks rubbing together" working heartbeat — audible whenever the model is working but not speaking, so silence means "it's your turn" — was gone.
**Cause**: `toggle-speak.sh` was a pure per-pane toggle with no global-owner concept, so starting it on a second pane left the first running (the old poll mode enforced a single owner via `stream.pane`; the new one didn't, and the wake-listener's `cleanup()` never cleared `@speak_on`/`window-style`). window/forward/rewind were stubbed off the old system (BUG-033) but never reimplemented. The heartbeat lived only in the retired `stream-watcher.sh`.
**Fix**: (1) **Single owner** — `toggle-speak.sh stop_pane()` fully tears down ANY pane (loop + wake-listener + whisper + indicators + spool); starting on a pane first evicts the previous `stream.pane` owner, so only one pane is ever purple. (2) **window** — `do_window` cycles narration through the **panes of the bound pane's own window** (the user's agents are 7 panes in one `command-center` window plus a few single-agent windows; the user chose to cycle the command-center panes only). Cycling by tmux *window* was the bug: it only ever hit each window's active pane, so it reached ~4 things and skipped the other command-center panes ("cycles a subset"), and `select-window` jumped out of the command grid ("kills the command view"). Now it lists the current window's panes, picks the next, `select-pane`s it (focus + purple visible in the grid) — **never `select-window`**, so the command view survives. It speaks the target agent's label (instant cue), and launches `toggle-speak.sh` on the target fully detached (subshell double-fork -> reparented to init) so single-owner teardown of the old stack can't kill the launcher; `stop_pane` dropped its `pkill -P "$w"` for the same reason. `SPEAKLOOP_RECAP_ON_START` frames the new pane with a recap. (3) **forward/rewind** — new shared files: forward touches `.skip` (player flushes `audio_q` to jump to the latest), rewind touches `.replay` (controller re-speaks the last block's cached narration via `prio_q`). (4) **Heartbeat** — a thread in `speak_loop.py` reuses the proven signals: Claude's hook state (`/tmp/claude-state/by-cwd/<cwd>.json`; `blocked`/`ended` = silent) with the live footer (`esc to interrupt`) as the arbiter, ducking while speaking / paused / dictating / voice-active. Plays `working-sticks.wav` (sox-generated, reused from old mode). `TTS_STREAM_WORKING_ENABLED=1`.
**File**: `prototype/speak_loop.py` (heartbeat thread, `ensure_sticks`, `hook_state`, `footer_running`, skip/replay channels, `speaking` flag), `prototype/toggle-speak.sh` (`stop_pane`, single-owner, recap-on-start), `plugins/stt/wake-listener.sh` (`do_window`, `do_forward`, `do_rewind`)

---

### BUG-035: New loop — playback "very spotty… talk then pause… not reliable"
**Date**: 2026-07-29
**Symptom**: Narration kept stalling — a few seconds of speech, then a gap, then more speech. Choppy and unreliable throughout, not just occasionally.
**Cause**: Measured the two critical-path costs on this machine: `claude -p --model haiku` ≈ **20s per call** (it boots a full agent per invocation; `claude --version` is 0.06s, so it's the agent loop, not the binary) and `edge-tts` ≈ **5s of fixed overhead per call**. The worker fought both: (1) `split_block` chopped each agent block into ~700-char pieces and ran a **separate 20s rewrite for each, serially** — a 2.1KB block = 3×20s = 60s of rewriting before its audio; (2) it synthesized **per sentence**, so every 2-4s sentence paid ~5s of synth (5s synth for ~2s of audio → guaranteed stutter after every sentence). Single-threaded, the buffer drained on every short block and every sentence boundary.
**Fix**: Three decoupled stages with the costs amortized. (1) **One rewrite per block** — `block_narration` rewrites the whole block in a single `claude -p` call (only genuinely huge blocks pre-split at 2500 chars), and a **fast path** speaks short (<`REWRITE_MIN_CHARS`=160) clean prose directly with no LLM (regex `_CODEY` forces a rewrite on any code/path/markdown residue — correctness-first). (2) **Batch synth** — narration is packed into ~1100-char chunks (`synth_chunks`) and each is **one** edge-tts call, so the 5s overhead amortizes over ~20s of audio (measured 7.5s synth for 7.2s of a 4-sentence block, vs 5s for a single ~2s sentence). Recaps/rewinds (`enqueue_prio`) batch the same way. (3) **Ordered parallel rewrite pool** — a `ThreadPoolExecutor(max_workers=2)`; a submitter feeds blocks (capped `REWRITE_WORKERS+3` ahead) and a collector consumes futures **strictly in submission order**, so the ~20s latency hides behind playback and a buffer builds during the agent's tool pauses without ever reordering narration. Stages: rewrite pool → `synth_q` → single synth thread → `audio_q` → player. Tunables: `SPEAKLOOP_SYNTH_CHARS`, `SPEAKLOOP_REWRITE_WORKERS`, `TTS_STREAM_REWRITE_MIN_CHARS`.
**File**: `prototype/speak_loop.py` (`block_narration`, `synth_chunks`, `_CODEY`, `submitter`/`collector`/`synthesizer` threads replacing the old `worker`, `enqueue_prio` batch synth)

---

### BUG-036: Ctrl+b o still ran the OLD stream mode; its start recap "just sucked"
**Date**: 2026-07-30
**Symptom**: The catch-up spoken on `Ctrl+b o` ("get me up to speed on the previous turn(s)") truncated and was low quality — "it gave a full analysis but it just was not good". None of the new-loop fixes (BUG-031..035) seemed to take effect.
**Cause**: Two things. (1) **The binding was stale.** `install.sh` source binds `o → prototype/toggle-speak.sh` (new loop), but the user's `~/.tmux.conf` (written by an older install) and therefore the running tmux server still had `o → plugins/tts/toggle-stream.sh` — the OLD poll-based mode. Every recent fix landed in a code path no key launched; the user was on the old system the whole time (voice at old `TTS_STREAM_RATE=+10%`, recap from old `stream-framing.sh`). The old framing recap is a **summary hard-capped at `TTS_STREAM_RECAP_CHARS=400`** (~3 sentences) — the truncation. (2) **Even the new loop's recap was weak**: it fed only the last few *assistant text blocks*, tail-truncated to 3500 chars (no user prompt, no turn boundary), and summarized on haiku with a "2-4 sentences" prompt — so it captured only the end of a long turn with no anchor to what was asked.
**Fix**: (1) **Rebind** — updated `~/.tmux.conf` and the live server so `o → toggle-speak.sh` (new loop). Per the user, the old mode is **not** kept as a fallback: removed the `O` binding (live `unbind-key O` + `~/.tmux.conf` + `install.sh`) and killed the lingering old workers/keeper. (2) **Turn-aware catch-up** — `agent_source.recent_events()` now interleaves real user prompts with agent text (skipping tool-results and `<task-notification>`/system-injected user records via `_SYS_USER`); `turn_context()` formats the last 2 turns as `You:` / `Agent:` (≤6000 chars) so the recap anchors on what was actually asked. (3) **Better briefing** — rewrote `RECAP_PROMPT` (concrete "what you asked / what it did / status / what's next", 4-8 sentences, no char cap) and run it on **sonnet** (`SPEAKLOOP_RECAP_MODEL`, ~9s — same latency as haiku, markedly better). (4) **Recap on start default ON** — `toggle-speak.sh` defaults `SPEAKLOOP_RECAP_ON_START=1`, so every `Ctrl+b o` opens with the catch-up. Verified end-to-end on a 20k-record transcript: the briefing correctly says what was asked, what shipped, that it's done, and the one open item it's waiting on.
**File**: `~/.tmux.conf` + `install.sh` (binding: `o`→new, `O` removed), `prototype/agent_source.py` (`recent_events`, `_SYS_USER`), `prototype/speak_loop.py` (`RECAP_PROMPT`, `RECAP_MODEL`, `turn_context`), `prototype/toggle-speak.sh` (recap-on-start default)

---

### BUG-037: Agent's own narration actuated voice commands (mic self-trigger)
**Date**: 2026-07-30
**Symptom**: While the agent was speaking, the narration said "window" and it changed the window — the TTS coming out of the speakers was heard by the mic and fired a voice command. "We never want the agent speech to actuate the workspace."
**Cause**: The wake-listener HAD a self-echo guard — `matches_word`/`matches_send` fall back to a stricter "lone word only" rule while `player_speaking()` is true. But `player_speaking()` only knew the OLD stream mode: it checks `$SPOOL/player.pid` for an afplay child. The NEW loop (`speak_loop.py`) is a single Python process that spawns afplay from a thread and never writes `player.pid`, so `player_speaking()` was **always false** under the new loop, the strict branch never engaged, and a lone narrated "window"/"send" fired.
**Fix**: Content-aware self-echo suppression, because we KNOW the narration text. (1) **Publish what's being said** — `speak_loop.py`'s player writes the current text (last 2 chunks) to `$SPOOL/tts.speaking` and refreshes its mtime every 0.4s while afplay runs (audio queue items became `(path, text)` tuples so the player has the text). (2) **Consume it** — `player_speaking()` now also returns true when `tts.speaking` is fresh (≤1s); new `tts_recently_said(stem)` returns true if that file is fresh within `STT_WAKE_ECHO_COOLDOWN` (4s, absorbs whisper's detection lag) and contains a word starting with the stem. `matches_word`/`matches_send` drop a match when `tts_recently_said` — i.e., the agent is narrating that word. (3) **Repeat-to-force override** — `is_burst` (a clean burst of the same word, e.g. "window window", "send send send") always fires, bypassing the echo guard, since narration never repeats a lone command word. This kills self-triggers of words the agent is speaking while preserving barge-in for any OTHER word, and gives a reliable manual override (say it twice). Verified with a matcher harness: narrated "window" → lone "window" dropped, "window window" fires, lone "window" fires when narration isn't saying it or once the file goes stale.
**File**: `prototype/speak_loop.py` (`publish_speaking`, `tts.speaking`, `(path,text)` audio items), `plugins/stt/wake-listener.sh` (`player_speaking`, `tts_recently_said`, `is_burst`, `matches_word`, `matches_send`)

---

### BUG-038: Command-center big pane didn't follow the selected pane
**Date**: 2026-08-05
**Symptom**: The "focused agent becomes the big main pane" feature (BUG added in product-features) didn't rotate — selecting a different agent left the big pane where it was.
**Cause**: Two independent problems. (1) **`focus-events off`** — the whole feature hangs off a `pane-focus-in` hook, and tmux never fires that hook unless `focus-events` is on. The user's config had it off, so the hook was installed but never ran. (2) **swap-pane oscillation** — even with the hook firing, `promote()` does `swap-pane` to move the focused pane into the main slot, and tmux emits a `pane-focus-in` for the *displaced* (old main) pane. That echo re-fired `promote` and swapped the old main straight back. The re-entrancy guard (`@cc_promoting`) was cleared synchronously on return — far too early, since the echo is async and arrives after `promote` exits. Confirmed with a logging wrapper: promote X → echo focus-in for old-main → promote old-main → settles on the original pane.
**Fix**: (1) `tmux-cc-focus.sh enable` now `set -g focus-events on` (also persisted in `~/.tmux.conf` + `install.sh`). (2) The guard is held by a **background timer** (`( sleep $PARA_CC_COOLDOWN(0.4s); set @cc_promoting 0; promote )&`) instead of cleared on return, so it outlives the swap's echo focus-ins. After the swap, `select-pane -t <intended>` re-asserts the focused pane as active (swap can drift focus). The timer also **re-checks on release**: if focus moved to another pane during the cooldown (fast arrowing, whose focus-in was absorbed), it promotes whatever is active now — converging once active == main. Verified: spaced selections each promote correctly; rapid `%15→%11→%17` settles on `%17`.
**File**: `tmux-cc-focus.sh` (`promote` cooldown+settle, `enable` focus-events), `~/.tmux.conf` + `install.sh` (`set -g focus-events on`)

---

### BUG-039: Ctrl+b o "doesn't work well" on Codex panes
**Date**: 2026-08-10
**Symptom**: Speak mode on a Codex pane misbehaved — little/no live narration, a recap about the wrong session, no working heartbeat.
**Cause**: Three Codex-specific gaps in the new speak loop. (1) **Source mis-routing (the big one)** — `for_pane()` chose the adapter by which transcript FOLDER exists: `if ClaudeCodeSource.locate(): return it`. A worktree that ever ran Claude keeps its `~/.claude/projects/<enc-cwd>` dir forever, so a Codex pane there routed to the STALE, ended Claude transcript (last touched days earlier) instead of the live Codex rollout — it tailed a file that never grows (no narration) and recapped the wrong session. (2) **Heartbeat forced off** — `is_working()` reads `hook_state(cwd)` from Claude Code's per-cwd state file; for a Codex pane that file is stale (`"state":"ended"` from the prior Claude session), and `st in ("blocked","ended")` hard-forced the heartbeat off even while Codex was actively working. (3) **Recap degraded** — `recent_events()` was only overridden in `ClaudeCodeSource`, so Codex fell back to the agent-text-only base impl and the turn-aware catch-up couldn't say "you asked X".
**Fix**: (1) **Route by the running REPL, not folder existence** — new `_repl_in_pane()` walks the pane's process tree (`pane_pid` → descendants) and matches `codex` vs `claude` in the command line (verified signal: `node …/codex` vs `claude …`); `for_pane()` picks the source matching the live REPL even when the other framework left a stale transcript, falling back to folder-existence only when the REPL is indeterminate (raw cwd). (2) **Gate hook_state on source** — `is_working()` only consults `hook_state` when `src.name == "claude"`; Codex relies on the footer, whose "esc to interrupt" text it shares (verified). (3) **`CodexSource.recent_events()`** — interleaves real user `input_text` prompts (skipping `<environment_context>`/`<turn_aborted>` system injections) with agent text. Codex rollouts interleave ~16 noise records per message, so the last two prompts sit ~900 lines deep; the tail floor is raised to 8000 lines so the recap reaches them. Also hardened `turn_context()` (speak_loop): keep every user prompt in full and cap each agent block (1400 chars), truncating from the HEAD-preserving side so a huge Codex turn can't bury the anchoring "You:". Verified end-to-end on a live Codex pane: routes to the rollout, narration extracts, footer→heartbeat tracks real state, and the sonnet recap anchors on the real question with concrete status.
**File**: `prototype/agent_source.py` (`_repl_in_pane`, `for_pane`, `CodexSource.recent_events`), `prototype/speak_loop.py` (`is_working` source gate, `turn_context` head-preserving cap)

---

### BUG-040: "send" voice command "really not working"
**Date**: 2026-08-14
**Symptom**: Saying "send" did nothing — even repeated many times. Whisper transcribed the "Send." lines fine (confirmed in the wake log), but `do_send` never fired.
**Cause**: The mic self-echo guard (BUG-037) over-blocked. `speak_loop` published the **last 2 narration chunks** (~40s of text) to `tts.speaking`, and `matches_send` dropped any "send" while that text contained a send-word within a 4s cooldown. The user was watching an agent **build a messaging feature**, so the narration said "send"/"sent" constantly (72× in the session) — meaning "send" was "recently said" almost continuously and the real command was suppressed nearly all the time. Repeats didn't help: the only burst override (`all_words_send && count>=2`) needs multiple send-words in **one** whisper line, but a frustrated "Send. Send. Send." arrives as **separate** one-word lines, each blocked individually.
**Fix**: (1) **Narrow the guard to what's audible now** — `speak_loop` publishes only the **current** chunk (dropped the 2-deep deque), so a command word blocks only while the chunk actually containing it is playing, not for ~40s of history; echo cooldown cut 4s→2s. (2) **Lone-"send"-twice force** — a real "send" lingers in whisper's window so it lands on ≥2 consecutive reads, while a narration echo is embedded in a sentence (`count>1`) and never counts as *lone*; so two consecutive lone-"send" reads (`SEND_FORCE`, ~0.7–1.4s) fire the command even past the echo guard, without re-enabling sentence-embedded echoes. Verified in simulation: lone "send" fires when the current chunk isn't about sending; when it is, the 2nd consecutive read forces it; a "send" embedded in a narrated sentence never fires. Manual escape hatch unchanged: "pause" → "send" → "play".
**File**: `prototype/speak_loop.py` (`publish_speaking` current-chunk only), `plugins/stt/wake-listener.sh` (`is_lone_send`, `SEND_FORCE`, `TTS_ECHO_COOLDOWN` 4→2)

---

## Known Bug-Prone Areas

### Live narration starves during long tool-heavy agent turns
During a long single turn with dense tool calls, the viewport is dominated by
tool chrome and redraws; prose scrolls off before it can settle (2 identical
polls) and the pause-batch quiet window rarely arrives. The filtered capture
can flap between ~1 and ~15 lines, so nothing settles and the stream goes
quiet for minutes even though the pipeline is healthy ("agent is slow or audio
is broken" reports). Recap/digest ("repeat") still works — it reads the pane
directly. A real fix likely needs a capture-stability heuristic or a
scrollback-aware capture. The "diagnostic" voice command reports
workers/queues/network to distinguish this from genuine breakage.

### Git Remote Detection
The scripts assume all base repos have an `origin` remote configured. If a repo doesn't have a remote, the clone operation will fail.
**File**: `tmux-new-branch.sh:143-151`, `tmux-new-branch.sh:209-216`

### Branch Name Extraction
The cleanup script extracts branch name by taking everything after the first dash (`${ENV_NAME#*-}`). This works for standard patterns but could fail for edge cases.
**File**: `tmux-cleanup-branch.sh:92`

### Unpushed Commits Detection
The `@{u}` reference requires an upstream branch to be set. New branches without an upstream will show errors (suppressed with `2>/dev/null`).
**File**: `tmux-cleanup-branch.sh:74`, `envs.sh:48`

---

## Notes for Future Bug Entries

When fixing bugs, document:
1. How the bug was discovered (user report, testing, etc.)
2. Steps to reproduce
3. The actual vs expected behavior
4. Any related issues or PRs

## BUG-034: "repeat" recapped from far too early, and was slow to speak

**Reported**: "the repeat function is not accurately capturing the most recent AI
turn, so it ends up starting way before we want it to" + "the spoken voice TTS
is really slow".

**Three independent causes**, all confirmed against real transcripts:

1. **`turn_context(max_turns=2)`** anchored on the SECOND-to-last user message,
   so every recap opened on the previous question. Measured on a live session:
   `turns=2` opened with "You: is this PR"; `turns=1` opened with the request
   actually being asked about. Default is now 1 (`SPEAKLOOP_RECAP_TURNS`).

2. **`_SYS_USER` only matched tags at the START of the text**, so two common
   machine-injected `user` records counted as real requests and became false
   anchors: skill injections ("Base directory for this skill: …") and peer
   messages ("Another Claude session sent a message: <cross-session-message…").
   On one live transcript this inflated 6 genuine requests to 11. Now matched
   anywhere in the opening stretch, plus by name.

3. **`CodexSource` never overrode `recent_events`** — it inherited the base
   implementation, which returns agent text ONLY. With zero `user` rows the
   anchor fell to index 0 and the recap covered the entire 800-record tail.
   Claude panes had a turn-aware recap; Codex panes never did. Fixed with a
   Codex `recent_events` that interleaves user turns and filters Codex's own
   injected preambles (AGENTS.md block, `<INSTRUCTIONS>`, environment context).

**Latency** — measured, not estimated. Time-to-first-word went 28.24s → 11.86s:
- The opening synth chunk was ~1100 chars. edge-tts is roughly LINEAR in length,
  not "5s fixed overhead", so the lead cost ~19.6s. `SPEAKLOOP_FIRST_CHUNK_CHARS`
  (240) makes only the FIRST chunk short; later chunks stay large so the
  per-call overhead still amortises and they synthesize while the lead plays.
- Sentence boundaries alone don't bound the lead — a single 360-char opening
  sentence defeated the ramp entirely. `_split_lead` cuts at the last clause
  break before the limit, and returns nothing when there is no defensible break
  (a cut mid-phrase is worse to listen to than a slower start).
- Recap timeouts 60/90 → 25/40: a stall used to cost 150s before you heard it.

**A measured non-fix**: switching `RECAP_MODEL` to haiku for speed is a
regression. Same context, 3 runs each — haiku median 8.92s, sonnet 6.96s, and
sonnet returned more briefing. The wall clock is dominated by `claude -p`
process start-up, not inference, so a cheaper model buys nothing and reads
worse. Left on sonnet deliberately.

**Cancel-on-request**: "repeat"/"rewind" now preempt instead of queueing behind
whatever is playing — `cancel_speech()` interrupts the in-flight chunk and drains
both queues before synthesising, so a recap is always about NOW. `Ctrl+b o`
teardown also `pkill -x say`, because the "window" hand-off announcement is
deliberately detached and otherwise talks over the pane you just switched to.

**Files**: `prototype/speak_loop.py`, `prototype/agent_source.py`,
`prototype/toggle-speak.sh`

## BUG-035: the recap budget truncated away the NEWEST turn

**Reported**: "on 'repeat' it does need to go back several turns" — a refinement
of BUG-034, which had over-corrected to a single turn.

**Cause**: `turn_context` selected a window and then capped it with
`s[:budget] + " …"`, keeping the HEAD. The intent (comment: "keep the HEAD (the
anchoring 'You:'), not the tail") was to protect the anchor, and with ONE turn
that is right. With several turns it is backwards: the head is the OLDEST
request, so the text dropped off the end was the agent's most recent work.

That single line explains both halves of the original report — you got the
previous question in full and the current one cut off, which reads as both
"starts way before we want it to" AND "isn't capturing the most recent AI turn".

**Fix**: budget is spent newest-first. Group the window into turns, render the
latest one complete (capped internally if it alone exceeds budget, shedding
agent blocks from the FRONT so the request and the latest work survive), then
add older turns while they fit, then restore chronological order. Older context
is the optional part. `RECAP_TURNS` default 1 -> 3.

**Demonstrated** on a synthetic 4-turn transcript, budget 3000:
- old: 3002 chars, most recent turn **absent**
- new: 1965 chars, most recent turn **present**, older turns shed instead

**Cost of the wider window**: measured 12.46s to first word at 3 turns vs 11.86s
at 1 — 0.6s for 3x the context. Consistent with BUG-034's finding that
`claude -p` wall clock is dominated by process start-up, not input size.

**Note**: the effective turn count is budget-bound. On a live transcript,
asking for 3 fit 2 within 6000 chars because the third had 19 agent blocks —
that is the intended degradation, oldest-first.

**File**: `prototype/speak_loop.py` (`turn_context`, `_render_turn`)

## BUG-036: "window" ping-ponged between two panes, stranding the rest

**Reported**: "because of the way that we're rotating tmux screens to make the
selected one big is causing the window command to cycle between 2 windows."

**Cause — two features that are each correct and together are not**:
- `do_window` picked the next pane by walking `tmux list-panes`, which returns
  panes in **pane_index** order: a POSITIONAL list.
- `tmux-cc-focus.sh promote` (the command-center's "focused agent gets the big
  main pane" hook) implements promotion with `swap-pane -d -s <active> -t
  <index 0>` — which exchanges exactly those positions.

So every hand-off rewrote the ordering the next hand-off was about to read.
Move to index 1, promote swaps it to index 0 and puts the pane you left at
index 1, and the next "window" walks straight back into it.

**Measured on the live six-pane grid** (`%13` main, then `%20 %21 %12 %10 %11`),
simulated over 8 hops:
- before: `%13 -> %20 -> %13 -> %20 -> …` — **2 of 6 panes reachable**
- after:  `%13 -> %20 -> %21 -> %10 -> %11 -> %12 -> %13 -> …` — **6 of 6**

Confirmed independently: `list-panes` output for that window changed between two
reads seconds apart (`%13 %20 %21 %12 %10 %11` -> `%12 %20 %21 %13 %10 %11`)
with no user action — the promote hook shuffling positions underneath.

**Fix**: cycle in **pane-id order** (`sort -t% -k2 -n`), not list order. Pane ids
are assigned at creation and never move, so `swap-pane` cannot disturb the
sequence. It is also creation order, which is a more meaningful cycle than a
layout order the promote hook is actively rewriting. Applied to both cycle sites
in `do_window` (the speak-loop branch and the legacy single-window fallback).

**Not fixed by changing promote**: `swap-pane` is how `main-vertical` promotion
works; there is no non-mutating variant. The rotation had to stop depending on
positional order.

**File**: `plugins/stt/wake-listener.sh` (`do_window`)

## BUG-037: speak mode narrated the WRONG session, so nothing ever streamed

**Reported**: "it doesn't seem to be streaming chunks as they publish."

**Not a streaming bug.** The running loop on pane `%12` was tailing
`~/.codex/sessions/2026/08/22/rollout-…jsonl` — a Codex rollout from a
different project, last written three days earlier. `tail -F` on a file nobody
writes yields nothing, forever, and looks exactly like a broken pipeline.

**Chain of two faults:**

1. **`ClaudeCodeSource._project_dir()` under-encoded the cwd.** It replaced only
   `[/.]` with `-`; Claude Code replaces anything outside `[A-Za-z0-9-]`. The
   pane sat in a worktree named `fix+transient-retry-excludes-deliberate-cancels`
   — the `+` survived our encoding and the real directory (with `-`) was never
   found. `locate()` returned None though the transcript existed.
2. **`CodexSource.locate()` fell back to `files[0]`** — the newest rollout
   ANYWHERE on the machine — when no rollout matched the cwd. So the failed
   Claude lookup silently handed the pane an unrelated project's dead session.

**Fixes:**
- Encode with `[^A-Za-z0-9-] -> '-'`. Verified against three real project dirs
  including the `+` case; 0 misses.
- When a cwd is known and no rollout matches it, return None. `files[0]` is now
  reachable only from the cwd-less `--codex` demo path. A wrong transcript is
  worse than none: none says so (`run()` prints "no transcript for this target"
  and exits), a wrong one is indistinguishable from a broken pipeline.
- Warn at startup when the located transcript is already >10 min cold — the
  signature of having resolved to the wrong session.

**Verified**: pane `%12` now resolves to its live Claude transcript (written
0.3 min ago) instead of a 3-day-old Codex rollout; an unknown cwd yields
`CodexSource.locate() -> None` and degrades to the honest "no transcript" exit.

**File**: `prototype/agent_source.py`, `prototype/speak_loop.py`

## BUG-038: "window" stopped announcing which agent you landed on

**Reported**: "when I say the window word, it doesn't announce which window I'm
in anymore."

**Cause — a regression from BUG-034's `pkill -x say`.** That fix added a `say`
kill to `stop_pane` so a detached announcement could not keep talking after the
user pressed Ctrl+b o to turn speak mode OFF. But `stop_pane` has **two callers
with opposite needs**:

| Caller | Intent | Should kill `say`? |
|---|---|---|
| toggle-off (`is_running` -> stop_pane -> exit) | "quiet now" | **yes** |
| eviction of the previous owner during a `window` hand-off | move narration | **no** |

`do_window` starts the announcement and then launches `toggle-speak.sh` on the
target, which evicts the old owner — so the kill landed on the announcement that
had started milliseconds earlier. A 4.36s label was silenced almost instantly.

**Fix**: move `pkill -x say` out of `stop_pane` and into the toggle-off branch
only. Turning the mode off still silences a `say` mid-word; a hand-off no longer
kills the cue for the pane you are moving to.

**Verified** by extracting the real `stop_pane` and running the eviction path
against a live `say`:
- deployed code (`b13f039`): `survives eviction: NO`
- this fix: `survives eviction: YES`

**Lesson worth keeping**: a shared teardown helper is the wrong home for a
"silence everything" action when one of its callers is a hand-off. The check
that would have caught this is "does every caller of stop_pane want this?" —
the answer was no, and the second caller was two lines further down the file.

**File**: `prototype/toggle-speak.sh`

## BUG-039: narration kept playing for panes that no longer owned speak mode

**Reported**: "playback is not strictly linked to the purple screen — I'm getting
confusing playback for sessions I'm not selected to" and "figure out how a
duplicate process got started."

**Root cause: `speak_loop.py` had NO ownership check.** The wake-listener has
always self-terminated (`while mode_active`, comparing `stream.pane` to its own
pane); the narration loop only ever stopped when something killed it. Combined
with an unsynchronized claim in `toggle-speak.sh`:

```
PREV=$(cat stream.pane)        # read
stop_pane "%$PREV"             # evict
   ...25 lines later...
echo "$SAFE" > stream.pane      # claim   <- inside the whisper branch
```

Read/evict/claim was not atomic, so two overlapping hand-offs both read the same
previous owner, both evicted it, and **both survived**. Whichever wrote
`stream.pane` last got the purple pane; the other kept narrating into the room.

Evidence found in the wild: stale `29.pid` / `29.wake.pid` for a dead process —
`stop_pane` never ran on `%29`, i.e. it left ownership without eviction. Its
loop only stopped by luck (no transcript: `[source: poll] None`). A pane WITH a
transcript would still have been talking.

**Amplifier**: a command that seems not to work gets re-said, and every repeat
fired. Three "window"s meant three hand-offs — exactly the overlap that races
two loops into existence.

**Fixes:**
1. **Ownership watchdog** (`speak_loop.py`): a thread compares `stream.pane` to
   its own pane every 0.5s and stops the loop when it names someone else. An
   ABSENT file means nobody claimed the mode (whisper missing, or our own
   eviction cleared it) and is not a reason to die. 8s startup grace, dropped as
   soon as the claim is observed. This closes the hole regardless of cause —
   missed eviction, lost race, crashed teardown.
2. **Atomic claim** (`toggle-speak.sh`): `mkdir` lock around read/evict/claim,
   and the claim hoisted OUT of the whisper branch so ownership is meaningful
   even when voice commands are unavailable.
3. **Debounce** (`wake-listener.sh`): the same command re-said within
   `STT_WAKE_DEBOUNCE_SECS` (4) is swallowed. Applied to recap/digest/window/
   cancel/forward/rewind/diagnostic/clear. NOT to `transcribe` (start/stop
   asymmetry — swallowing one strands a dictation) and NOT to `send` ("send send
   send" is the documented escape hatch, BUG-027).

**Verified** by running the real loop against a throwaway `stream.pane`:
- new code: `loop exited on ownership loss: YES`
- deployed code: `NO — still narrating`

**File**: `prototype/speak_loop.py`, `prototype/toggle-speak.sh`,
`plugins/stt/wake-listener.sh`

## BUG-040: "repeat" was suppressed by the echo guard; renamed to "recap"

`tts_recently_said()` drops any command word the narration is currently
speaking, for `STT_WAKE_ECHO_COOLDOWN` (4s) after each mention — the mic-echo
defense. While working ON the repeat feature, the agent's own narration said
"repeat" constantly, so the command refused to fire exactly when it was wanted.

Renamed to **"recap"**, a word the narration does not reach for. `digest` still
triggers the same action. Default changed in `wake-listener.sh`, the config
template in `install.sh`, and the live config.

**Also added**: **"cancel"** — stops playback and discards queued audio, text
awaiting synthesis, AND blocks still being rewritten. Distinct from `pause`
(holds, resumable) and `forward` (skips to latest). Implemented with a
generation counter so work already in flight is dropped when it completes rather
than played: draining queues alone would let an in-flight rewrite or synth land
a moment later and start talking again.

**File**: `plugins/stt/wake-listener.sh`, `prototype/speak_loop.py`,
`prototype/toggle-speak.sh`, `install.sh`

## BUG-041: rapid "window" announcements overlapped; ack fired too late

**Reported**: "if I say window rapidly it doesn't cancel, so they overlap each
other" and "it would reduce the need for a debounce if you played the acceptance
tone as soon as the voice command was recognized — it does it sometimes, but not
always."

**Overlapping announcements.** BUG-038 moved `pkill -x say` off the eviction path
so the announcement for the pane you are moving TO survives. Correct, but it also
let announcements from EARLIER hand-offs survive: each label is ~4s and rapid
hand-offs are ~1s apart, so three names talk over each other. Both blunt fixes
are wrong — killing all `say` silences the new one, killing none lets them stack.

Fixed with a tracked pid in a GLOBAL file (`$TTS_DIR/announce.pid`): each
hand-off kills the previous announcement before starting its own. Global because
every hand-off is announced by a DIFFERENT listener process, so the new one needs
to find the old one's pid. Exactly one label speaks, and it is always the newest
— the one that describes where you actually are.

**Late acknowledgement.** `ack` fired inside each handler, i.e. AFTER the work:
instant for a channel-file touch, ~3s for `send` (which waits for the input box
to settle first). An acknowledgement that sometimes lands and sometimes does not
is worse than none — you assume it was not heard and say it again, which is what
made repeats pile up. Moved to the dispatch site: the tone now fires the instant
a command is recognised, before any handler runs. `send` acks on recognition and
still plays Hero only on confirmed submission, so it is a two-stage signal.

It also acks a **debounced** command. A swallowed command that made no sound is
precisely the case that provokes another repeat; the tone says "heard you",
separately from whether it acted.

**Debounce re-tuned** now that feedback is immediate — it is protection against
duplicated work, not a general input filter:

| command | window | why |
|---|---|---|
| recap / digest / diagnostic | 4s | each repeat spawns a model call |
| window | 1s | cycling agents by repeating it is a REAL sequence |
| cancel / forward / rewind / clear | none | cheap, and repeating them is meaningful |
| send / transcribe | none | "send send send" is the escape hatch (BUG-027) |

**`cancel` vs `forward`, settled** (it took two clarifications to land):

| | drops | keeps | meaning |
|---|---|---|---|
| `forward` | synthesised audio waiting to play | work in flight (rewrites, synths) | get me to the current state — the in-flight work IS the current state |
| `cancel` | everything ordered: playing chunk, synthesised queue, text awaiting synthesis, blocks not yet rewritten | the loop itself | clean slate; said when narration has fallen behind and stopped being worth hearing |

`cancel` bumps a generation counter as well as draining. Draining alone would
let a rewrite or synth already running land a moment later and start talking —
exactly the "it kept going" feeling being cancelled. It is NOT an off switch:
blocks the agent writes afterwards still narrate, the same effect changing
windows has.

Measured on the same queue shape (3 unrewritten blocks, 2 awaiting synthesis,
4 synthesised): `forward` drops 4 and in-flight work survives; `cancel` drops 9
and it does not.

**File**: `plugins/stt/wake-listener.sh`, `prototype/speak_loop.py`

## BUG-042: "send" felt dead — no tone, and long dictations silently failed

**Reported**: "the Send command is very difficult, I have to say it multiple
times… it is not playing the acceptance tone even when it accepts."

**Cause 1 — the dictating branch had NO ack.** BUG-041 moved `ack` to the
dispatch site, but only in the `listening` branch. The path used every time you
dictate and finish with "Send." lives in the `dictating` branch
(`ends_with_send` → `end_dictation` → `do_send`) and had none. Timeline of the
first sound you actually heard:

```
t=0      send-end trigger              (silence)
t=?      end_dictation: kill recorder, RMS check, base.en on the WHOLE file
t≈2-3s   Bottle  (injection landed)
t≈3-6s   Hero    (submit verified)
```

Three seconds of silence after a command reads as failure, so it gets said
again. `ack` now fires before any of that work, in both dictating-branch paths.

**Cause 2 — `wait_input_ready` was capped at a flat 2.5s.** Claude Code ingests
a large `send-keys` paste asynchronously; on a timeout, Enter fires before the
text has landed and nothing submits ("Enter pressed but input still non-empty").
Today's two failures were 933 and 818 chars, while a 1022-char one that happened
to settle in time succeeded — the signature of a cap that is too tight, not a
broken paste. The cap now scales with what was injected (2.5s + 5ms/char, 12s
ceiling). It is only a CEILING: `wait_input_ready` returns as soon as the box is
stable across two reads, so a longer cap costs nothing when things settle fast.

**Not a bug — the "randomly lost voice commands" report.** The mode had drifted
to `%40` via earlier `window` hand-offs while the user was working in `%43`, so
commands were landing on a pane they were not attending to. `Ctrl+b o` on the
intended pane rebound it, which is why that appeared to fix it. Nothing crashed.
The real gap is that eyes-free there is no way to ask where the binding is — the
purple pane and status chip are both visual. Worth a "where" command.

**File**: `plugins/stt/wake-listener.sh`

## BUG-043: "speaks a chunk then pauses a loooong time" — large chunks failed outright

**Reported**: chunk size on the Ctrl+b o path felt too large — one chunk, then a
very long pause.

**Measured, and it was worse than sizing.** At `SYNTH_CHARS=1100`:

```
 240 chars   synth  1.2s  ->  11.2s of audio   ratio 0.10
 600 chars   FAILED — 40s timeout, no audio
1100 chars   FAILED — 40s timeout, no audio
```

Large chunks were not slow, they were **failing**. So playback was: chunk one
(~11s), then a 40s timeout producing nothing, then the next block. Exactly the
reported symptom.

**Three defects, each hiding the next:**

1. **`SYNTH_CHARS` 1100 → 400.** Small chunks synthesize an order of magnitude
   faster than they play, which is the margin that keeps playback continuous.
2. **The `say` fallback was unreachable.** Both calls sat in ONE `try`, so a
   `TimeoutExpired` from edge-tts jumped to `except Exception: return None` and
   skipped the fallback — it only ran when edge-tts failed *quickly*, the rare
   case. Timeout is the common one, and it dropped the chunk to silence. The
   edge call now has its own try/except and logs the fallback.
3. **The fallback wrote to the wrong extension.** `say -o file.mp3` produces a
   **16-byte** file rather than failing; that passed the `size > 0` check and was
   returned as valid audio, so afplay played nothing. Measured: `say -o x.mp3` →
   16 bytes, unreadable; `say -o x.aiff` → 91408 bytes, 1.98s of speech. The
   fallback now writes its own `.aiff`, and `MIN_AUDIO_BYTES` (1024) rejects a
   stub that is "non-empty" but not audio.

**And a fourth, which chunk size cannot fix: jitter.** Four chunks of similar
size measured 6.7s, 11.3s, 1.9s, 8.4s. A single-threaded synthesizer turns any
slow call into a gap. `SYNTH_WORKERS` (3) synthesizes concurrently and consumes
futures in submission order, so a slow call hides behind the others and playback
order is unchanged — verified with a jittered fake synth: 12/12 chunks, order
preserved.

**File**: `prototype/speak_loop.py`

## BUG-044: the local fallback voice kept taking over

**Reported**: "it's using the fallback voice which is total shit and I hate it —
what is the problem? Can we not get what we need on edge-tts?"

**Yes we can.** It was never edge-tts's capability, and it was neither chunk size
nor our concurrency. Both were measured and cleared:

```
3 CONCURRENT 380-char calls  ->  all ok, 2.1s wall
SERIAL 380-char calls        ->  15.3s, then 1.7s, then 1.2s
```

**The real mechanism**, measured IN-PROCESS under python3.11 so process spawning
is excluded — four sequential synths of identical text:

```
call 1  13.27s      call 2  0.83s
call 3  14.93s      call 4  0.87s
```

Every OTHER connection stalls ~14s. That is edge-tts retrying its own 403 /
clock-skew handshake against Microsoft, inside the library. `EDGE_TIMEOUT=20`
sat directly on top of that stall, so ordinary variance abandoned calls that
were going to succeed and dropped to the local voice.

**Fixes:**
- `EDGE_TIMEOUT` 20 → **45**, clearing the ~14s stall with headroom. It costs
  nothing when calls are fast, because `SYNTH_WORKERS=3` keeps three in flight —
  a straggler overlaps the others instead of stopping playback.
- **3 attempts** before degrading (was 2).
- The fallback names **Samantha** explicitly. Of 37 local voices all the others
  are novelty ("Bells", "Bubbles", "Bad News"); inheriting the system default was
  leaving it to chance.
- **Blank text short-circuits.** It used to burn the whole retry cycle against
  edge-tts and then produce a silent `say` file that the player "played".

**Verified**: 8 real 380-char chunks through the parallel pipeline —
**8/8 kept the edge voice, 0 fallbacks, 3.8s wall, slowest call 1.4s.**

**File**: `prototype/speak_loop.py`

## BUG-045: narrated the wrong session — right pane, wrong conversation

**Reported**: "it's speaking the wrong pane, it's supposed to speak the purple
one."

**The purple was correct.** Ownership all agreed: `@speak_on` on `%54`,
`stream.pane = 54`, loop bound to `%54`. What was wrong was WHICH TRANSCRIPT
inside that pane's project directory it had opened.

`ClaudeCodeSource.locate()` picked the newest `.jsonl` by **mtime**. That is only
a proxy for "the session this pane is running", and this project directory holds
**34 transcripts** — one per session ever started in that cwd. The loop had
opened `5709bcb8`, the third-newest, while the pane's live session was
`88b9aeb5`. Right pane, someone else's conversation.

**Claude publishes the answer.** `state-tracker.sh` (the hooks this repo already
installs, and the same source ADR-011 uses for working state) writes
`/tmp/claude-state/by-cwd/<cwd_safe>.json` containing `session_id`. `locate()`
now reads it and opens that transcript, falling back to mtime only when the hook
file is missing (older session, or hooks not installed).

**Second defect: it never re-checked.** `follow()` resolved once at start-up and
tailed that file forever, so a `/clear`, a resume, or a second session in the
same directory left it reading a transcript nobody writes to — indistinguishable
from "it stopped talking". `follow()` now re-locates every `RELOCATE_SECS` (5s)
and restarts the tail when the live file changes.

**Verified**: on this project's 34 sessions, `locate()` now returns the
hook-reported live session (mtime happened to agree at that instant and would
not have minutes earlier); with the hook file removed it still falls back to
mtime. And a simulated mid-follow switch was picked up — heard "session A", saw
the switch, heard "session B".

**File**: `prototype/agent_source.py`

## BUG-046: the acknowledgement tone was inaudible under narration

**Found by watching the live logs**, not reported directly:

```
14:10:27  wake[%40]  repeat trigger: '(buzzing) Recap.'   -> fired, acked
14:10:30  wake[%40]  repeat trigger: 'recap.'             -> debounced
```

The command was said again three seconds after it had already fired and acked.
Narration was playing at the time (`tts.speaking` live, a recap mid-flight), and
`chime()` called `afplay` with **no `-v`** — so Pop.aiff, a short quiet click,
simply disappeared under continuous speech.

This is the same complaint as BUG-041/042 surviving both fixes: the tone was
firing at the right *moment*, it just could not be heard. Since the tone is the
entire mechanism that stops commands being repeated — and repeats are what
stack hand-offs and race the pipeline — it has to win against the voice.

`chime()` now takes a volume; `ack` and `buzz` use `STT_WAKE_ACK_VOLUME` (2.5,
an afplay multiplier where 1.0 is as-recorded). The dictation pair (Glass /
Bottle) deliberately stays at unity — nothing is playing then, by construction.

**Also observed working in production** in the same log window:
`edge-tts rc=1 on 85 chars — retry 1` followed by `recovered on retry`. Before
BUG-044 that was a drop to the local voice.

**File**: `plugins/stt/wake-listener.sh`

## BUG-047: "send" pressed Enter on a half-arrived paste (53% failure rate)

**Found in the monitor**, then confirmed against the day's tally:

```
submitted=37   not-submitted=42   never-settled=5     -> 53% of sends failed
```

A representative failure:

```
12:04:28  dictation injected: 329 chars
12:04:29  send: Enter pressed but input still non-empty — not submitted
```

One second, against a budget of `2500 + 329*5 = 4145ms`. `wait_input_ready`
returned EARLY.

**Cause**: "unchanged across two reads" is not sufficient on its own.
`capture_input_region` reads the RENDERED box, and while a large `send-keys`
paste is still arriving two consecutive reads can return the SAME partial text.
That looks stable and is not, so Enter fired against a box that was still
filling — and the leftover text is exactly what the post-check then reports as
"still non-empty".

**Fix**: stability must also clear a FLOOR that scales with what was injected
(`300ms + 2ms/char`, capped at 4s), alongside the existing ceiling
(`2500ms + 5ms/char`, capped at 12s). The rendered box wraps and truncates, so
its character count is NOT comparable to the injected length — a length check
would be the obvious signal and is the wrong one. Time is the honest proxy.

**Verified** by replaying a paste that reads identical twice and then completes:
- old: returned after **223ms**, accepting the partial box
- new: returned after **1105ms**, once the rest had landed

**Caveat**: validated in isolation only. The machine was at load ~100 with swap
97% exhausted when this was written, so the end-to-end rate needs re-measuring
after a reboot. Load makes the false-stable read far more likely (capture-pane
lags) but is not the cause — the heuristic was always able to be fooled.

**File**: `plugins/stt/wake-listener.sh`

## BUG-048: nothing ever checked whether the microphone was working

**Reported three separate times** as "voice commands don't work", "the magic
words aren't working", "transcription keywords are not working". Every time the
cause was the same one line: macOS input volume sitting at **27**.

**Why it kept costing 20 minutes**: a deaf microphone and a broken pipeline are
indistinguishable from the outside. `wake.state` says `listening`, all workers
are alive, whisper is running and writing to `wake.log`, nothing errors — and
`do_diagnostic` reported exactly that: workers alive, queues empty, speech
service reachable. It never looked at whether AUDIO WAS ARRIVING, which was the
only thing wrong.

The first two times this was misdiagnosed here as an AirPods routing problem,
then as mic contention with `rec`. Both were guesses at a mechanism when the
input level was one `osascript` call away.

**Fix, two halves:**
- `mic_health()` — of the last 40 whisper segments, how many contain speech?
  Judged by `normalize()`, the same function the command matcher uses, so
  `[BLANK_AUDIO]` and `(birds chirping)` correctly count as NOT speech. Reports
  the input volume alongside, because a person not talking produces the same
  silence as a dead mic — the volume is what separates them. Wired into
  `diagnostic`.
- A start-up warning when input volume is below `STT_WAKE_MIN_INPUT_VOLUME`
  (40): logged, shown in tmux, and SPOKEN, so an eyes-free user hears it at the
  moment they enable the mode rather than discovering it later.

**Deliberately warns rather than raising the volume itself.** Silently
rewriting a system audio setting is the kind of thing that surprises someone
mid-meeting; being told is enough, since the fix is one slider.

Sample output, live: `I can hear you: 31 of the last 31 segments had speech.
Input volume is 75.` And on the failure: `I am hearing silence: none of the last
2 segments contained speech. Input volume is 27 out of 100, which is too low to
hear you — raise it in Sound settings.`

**File**: `plugins/stt/wake-listener.sh`

## BUG-049: input volume is PER DEVICE — nothing was "resetting" it

**Reported** a fourth time, this time by the new start-up warning itself:
"microphone input volume is too low to hear commands".

**The mechanism, finally.** macOS stores input volume **per input device**. The
default input had switched to **AirPods Pro**, which carries its own stored
level of 27. Raising the level in an earlier session only ever raised the
MacBook Pro Microphone — so the moment AirPods became the default input again,
the reading was 27 and voice commands went dead.

Nothing was resetting anything. A different device was selected, with its own
gain. Three sessions were spent hunting for a culprit that did not exist, and
the reason the search went nowhere is that the diagnostic reported a bare
number: "Input volume is 27" invites the question "what keeps changing it?",
where "Input is AirPods Pro at volume 27" answers it outright.

**Fix**: `input_device()` reports the current default input, and both the
`diagnostic` sentence and the start-up warning now name it. The low-volume
message also suggests switching input to the MacBook microphone, which is the
durable fix for this setup.

**Worth knowing for AirPods specifically**: using them as the INPUT device forces
the low-quality bidirectional codec, degrading both the microphone and the TTS
audio you hear. AirPods for OUTPUT with the MacBook microphone for INPUT gives
better speech recognition *and* better narration audio, and sidesteps the
per-device volume trap entirely.

**File**: `plugins/stt/wake-listener.sh`

## BUG-050: stop warning about the quiet mic and just raise it

**Fifth occurrence.** The warning from BUG-048/049 worked exactly as designed —
it named the cause the instant speak mode started, instead of costing twenty
minutes of pipeline archaeology. But the remaining step was still a human
walking to Sound settings, every time.

Levels found when broken: **27, 27, 29**. Once raised it holds — watched for 25s
with no drift — so whatever sets it low is an EVENT (device switch, a call,
sleep/wake), not a process continuously fighting us. That also means raising it
once per speak-mode start is sufficient.

**Reversing an earlier call, deliberately.** BUG-048 chose to warn rather than
raise, on the grounds that silently rewriting a system audio setting could
surprise someone mid-meeting. That reasoning does not survive contact with the
fifth repeat, and it was wrong in a specific way: this code runs ONLY when
speak mode is deliberately switched on. Voice mode with an inaudible microphone
is not a state anyone has ever wanted. The risk it was guarding against —
changing audio behind someone's back — is not what happens when the user just
asked for voice control.

Guard rails kept: raises only to a floor and never lowers, announces out loud
what it changed, logs it, and `STT_WAKE_AUTO_RAISE_INPUT=0` restores
warn-only behaviour.

**Verified** all three branches: raises 25 -> 75 when low; leaves the level
untouched and warns when opted out; does nothing at all when already fine.

**File**: `plugins/stt/wake-listener.sh`

## BUG-051: "rewind" replayed the same block forever

Introduced by me one commit earlier: having built turn-level `repeat`, I aliased
`rewind` to it, which left no way to step back a single block. And the original
`do_rewind` was not much better — it replayed `last_narr[0]`, one fixed block, so
saying "rewind" twice did exactly the same thing twice.

Aaron's spec settled the three scopes: `recap` = 5 turns both sides, `repeat` =
latest agent turn, `rewind` = **minus one block**. The first two already
behaved that way; `rewind` did not.

`rewind` now walks a 30-block history with a cursor. Each invocation replays the
block at the cursor and steps further back; the cursor resets to the newest
whenever fresh narration arrives, since "one block back" is relative to where
the voice is now rather than to wherever you last rewound to. Bottoming out says
"already at the oldest of N blocks" instead of silently repeating.

**Verified**: four blocks narrated, then rewind yields B4, B3, B2, B1, then
"already at the oldest" twice; narrating B5 resets the cursor so the next rewind
gives B5, then B4.

**File**: `prototype/speak_loop.py`, `plugins/stt/wake-listener.sh`

## BUG-052: the echo latch wedged armed, killing every voice command

Symptom, as Aaron put it: "voic commands not working." The mic was fine (75%),
the workers were up, the owner pane was right. The evidence was in
`wake.log`: **"transcribe" spoken four consecutive times, no trigger**, and the
last successful trigger hours earlier at 11:21.

This was my own regression, introduced by the BUG-042 fix. The echo latch exists
because a spoken command keeps reappearing in whisper's 6s sliding window, so
after firing `transcribe` the listener refuses to fire it again until a line
arrives *without* that stem. BUG-042 correctly stopped `[BLANK_AUDIO]` from
clearing the latch — silence is not evidence the word has left the window.

But silence is also the **normal state**. When nothing but blanks arrive, which
is what happens whenever you stop talking, the latch never cleared, and that
command was dead for the rest of the session. The narrow fix for a 6-second race
became a permanent wedge.

The latch now also expires on time: `STT_WAKE_ECHO_LATCH_SECS` (default 8s,
comfortably past whisper's `--length 6000` window, where a genuine echo can no
longer exist). Blank lines still do not clear it; the clock does.

**Verified**: replayed the exact scenario — trigger word, then only blank lines,
then the same word again. Without the expiry the second utterance is ignored;
with it, it fires.

## BUG-053: "adjudicated repeatedly" replayed the last turn

Found in the same log sweep: `repeat-turn trigger: 'adjudicated repeatedly.'`
The new `repeat` keyword went through `matches_word`, which matches by **word
prefix** so that "transcription" still fires "transcribe". That is right for
`transcribe` and wrong for `repeat` — "repeatedly", "repeated" and "repeats" are
ordinary words the agent narrates, and one of them hijacked playback mid-sentence.

`repeat` now gets the whole-word treatment `send` already has (`word_is_send`
exists for exactly this reason — "sending"/"sentence" must not submit): a new
`matches_repeat_turn` accepts only `repeat` and `repeats`.

**Verified**: fires on "repeat", "repeats", "please repeat"; ignores
"adjudicated repeatedly", "it repeated the query", and long sentences containing
the word.

**File**: `plugins/stt/wake-listener.sh`

## BUG-054: "repeat is not repeating" — it only knew what it had already said

`repeat` replayed `turn_narr`, an in-memory record of blocks **this speak_loop
process** had narrated. The log said it plainly:

```
  ⟲ repeat: nothing narrated yet
```

The loop had started 6 seconds earlier with `--backlog 0`. So the keyword
worked, the channel file worked, the handler ran — and it had nothing to give,
because it was reporting our own bookkeeping as the user's reality.

Aaron's spec is `repeat` = **the latest agent turn**. That turn is on disk
whether or not we have spoken it. And the empty case is not an edge case: it is
the normal state right after speak mode moves to a pane, after any restart, and
whenever the loop starts with `--backlog 0` — which is exactly when you most
want to catch up. "A lot of times I just miss it and want to hear it."

`repeat` now falls back to `latest_turn_text()`: the agent blocks after the last
user prompt, read from the transcript and pushed through the normal
`block_narration` rewrite. If a prompt has no answer yet (or the source exposes
no prompts), it speaks the trailing agent blocks instead of nothing.

`SPEAKLOOP_REPEAT_BUDGET` is 6000, far below the 20000 recap budget, on purpose:
this text is rewritten block-by-block, sequentially, so every extra 2500 chars
is another LLM round-trip before you hear anything — and `repeat` exists to get
you up to speed fast. Budget is spent newest-first, like `turn_context`, since
the tail is the most recent work.

**Verified**: 8 cases pass (normal turn, unanswered prompt, no prompts, empty,
prompts only, blank blocks, budget keeps the newest two of four, one oversized
block never dropped to silence), plus a run against the live transcript, which
hit the unanswered-prompt path and produced 3653 chars of real agent prose.

**File**: `prototype/speak_loop.py`

## BUG-055: "playing." resumed playback; the prefix rule had spread

From the same log: `play trigger: 'playing.'` at 19:58. `play` and `pause` both
went through `matches_word`, which matches by word **prefix** so "transcription"
fires "transcribe". Useful there; wrong for any command whose stem also starts
an ordinary English word — and "playing", "playback", "player", "paused",
"pausing" are words this system narrates *about itself*, so it was interrupting
its own narration.

This is the third instance of one rule: `send` got a bespoke whole-word matcher
("sending"/"sentence"), then `repeat` got another ("repeatedly"). Rather than a
third copy, that rule is now `matches_exact_word`, and `repeat`, `play` and
`pause` all use it. It keeps the repeat-to-force burst escape hatch, but the
burst must be the command word only.

**Verified**: ignores "playing", "playback paused", "the player stopped",
"paused", "pausing now"; fires on "play", "uh play", "play play play", "pause";
repeat's cases still pass.

**File**: `plugins/stt/wake-listener.sh`

## BUG-056: "send did not submit" on messages that HAD submitted

Aaron's dictation, as it reached the agent:

```
17:47:25  (61 ch)  'What work is in flight again? Send. Send. Send. Motherfucker.'
```

The listener logged `send: Enter pressed but input still non-empty — not
submitted` at **the same second**. The message was in the agent's transcript. The
send worked; we buzzed and said it failed.

Cause: `capture_input_region` found the input box as "the content between the
last two lines containing `──────────`". A rendered **table** border
(`┌───┬───┐`, `├───┼───┤`, `└───┴───┘`) contains that run too. So whenever a
table — or any bordered block — rendered BELOW the input box, the "last two
rules" bracketed table rows, the region came back non-empty, and a good submit
was reported as a failure. On the live pane, 12 of the 14 matching lines were
table borders. That is the intermittency: the old note recorded "42 failed
submits against 37 successful ones", which tracked whatever happened to render
rather than whether the send worked.

Junction characters are the discriminator — the input box's own rules never
contain them.

The check was also asking the wrong question. "Is the box empty?" is not "did my
text submit?" `do_send` now captures the box *before* Enter and polls up to 2.5s
for **our text to leave it**, so a box that clears on the next render, or is
replaced by other content, both read as success; only the same text still
sitting there after 2.5s is a failure. A single 0.3s sample was too eager
regardless.

**Verified**: with a table below an empty box, the old region returns
`│ 1 │ homeserver pytest │` (→ false failure) and the new one returns empty
(→ correct). With text genuinely stranded, the new one returns
`merge 2003 with the guard`. Unchanged on the live pane. The decision logic
passes 4 cases: clears on the 3rd render, replaced by other content, genuinely
stranded, empty immediately.

**File**: `plugins/stt/wake-listener.sh`

## BUG-057: repeated "send" ended up inside the message

Direct consequence of BUG-056. A false failure buzz makes you say "send" again —
the only sane response — and the repeats are in the recording tail, so they get
transcribed into the message: *"What work is in flight again? Send. Send. Send."*

The tail strip was a single `re.sub` anchored at `$`, so it removed one trailing
command word and left the earlier ones in the text. It now applies until the
text stops changing.

A `send` that is part of the sentence is still kept: "please send the email.
Send." → "please send the email."

**Verified**: 5 cases, including the real failure above and the content-`send`
case.

**File**: `plugins/stt/wake-listener.sh`

## BUG-058: every send wait ran ~5x longer than its budget said

This is most of what "I'm having a lot of trouble with the voice shit" actually
was. `wait_input_ready` polled `capture_input_region` and counted **100ms per
iteration**, on the assumption that its own `sleep 0.1` dominated. It does not:

```
tmux capture-pane alone : 554ms
awk | sed | tr | sed    : ~930ms
full old pipeline       : 474-856ms per call (varies with tmux server load)
```

Every tmux command is a round-trip to a single-threaded server busy with the
other panes, so one capture cost around half a second. The loop therefore ran
about 5x its nominal budget:

| budget | real |
|---|---|
| 2500ms | ~13s |
| 6020ms (a 704-char dictation) | ~32s |
| 12000ms (the cap) | ~64s |

So saying "send" could sit there doing nothing for 13 seconds, or half a minute
after a long dictation, and then log `input never settled ... submitting
best-effort` — which reads like a fault and is not one. The post-Enter poll
added in BUG-056 did 25 of the same captures, up to another 13s.

Three fixes: budgets are measured on the wall clock (`now_ms`, from bash 5's
`EPOCHREALTIME`) instead of counted iterations; `capture_input_region` is one
awk instead of a six-process pipeline; and the loop no longer adds a `sleep 0.1`
on top of a call that already takes half a second.

**Measured after**: bare send on an empty box 1460ms (was ~13000ms), 704-char
dictation 7893ms (was ~32000ms).

## BUG-059: a bare "send" waited on a budget from the previous dictation

`INJECTED_CHARS` was set when dictation injected text and never reset. A plain
"send" — with nothing dictated, or after a send that already worked — inherited
the last dictation's size, so after a 704-char take it computed a 6-second
budget and spent it all waiting on an empty box. `wait_input_ready` also treated
an empty box as "not ready" (only non-empty text could be "stable"), so it could
never finish early.

`do_send` now passes what it actually injected; with nothing pending an empty
box returns ready immediately. When text *was* injected, an empty box still
means the paste has not rendered and the wait continues as before.
`INJECTED_CHARS` is reset at the end of every send.

## BUG-060: pressing Enter on an empty box reported "Sent"

Mine, from BUG-056. The new check asked whether our text had left the box, via a
needle taken from the box before Enter. On an empty box the needle is empty, so
the first poll saw "the text is gone" and chimed success for a send that did
nothing. This is the common case of saying "send" a second time after one that
already worked.

Empty box with nothing injected is now reported as `nothing to send — the input
box is empty`, with a buzz and no Enter. Injected-but-unrendered text (the
BUG-030 phantom paste) still gets its Enter, logged as `UNCONFIRMED` rather than
as a clean send, because the screen genuinely cannot tell.

**Verified**: 5 scenarios — nothing to send, unconfirmed phantom, box cleared,
box replaced, genuinely stranded.

## BUG-061: the junction test broke region detection in the C locale

Also mine, from BUG-056. Excluding table borders with the character class
`/[┌┬┐├┼┤└┴┘│]/` is byte-wise outside a UTF-8 locale, and every box-drawing
glyph — including `─` itself — starts with byte 0xE2. So in `LC_ALL=C` a plain
rule matched the junction class, both rules were discarded, and the function
returned nothing at all: every send would have read as an empty box.

The listener currently inherits `LANG=en_US.UTF-8`, so this was latent rather
than live, but it is one `LC_ALL=C` away from breaking sends completely.

Tested positively instead: a plain rule is a line containing nothing but `─` and
whitespace. That holds byte-wise and character-wise alike. The NBSP strip had
the same flaw — `gsub(/\302\240/...)` removed the lead byte and left `0xA0`
behind, one orphan byte that made an **empty box test as non-empty** — and now
uses a literal NBSP.

**Verified**: identical results under `LC_ALL=en_US.UTF-8` and `LC_ALL=C`, for
text in the box and for an empty box with a table below; empty box returns
exactly 0 bytes.

**File**: `plugins/stt/wake-listener.sh`

## BUG-062: the recovery prompt reported a fresh save as "-239m ago"

`para-llm-save-state.sh` writes `# saved:` with `date -u` (UTC).
`para-llm-recovery-prompt.sh` parsed it back with `date -j -f` — **as local
time**. On UTC-0400 that put every save four hours in the future, so the
restore menu read:

```
Para-LLM Recovery: 9 session(s) from -239m ago
```

...seventeen seconds after the save.

Worse than cosmetic: the staleness guard is `AGE_HOURS -gt 48`, and the age was
understated by the whole UTC offset, so a state that was genuinely two days old
presented itself as 44h and skipped the `WARNING: ...h old` banner. The one
safeguard against restoring a stale layout was disarmed by a timezone.

The save now also records `# saved_epoch:`, and the prompt prefers it, so the
age never depends on anyone agreeing about timezones. The string fallback
remains for state files written before this, parsed with `-u` as it always
should have been. Both `para-llm-restore.sh` and `para-llm-do-restore.sh` skip
`^#` lines, so the extra field is inert for them.

**Verified**: fresh/3h/50h with the epoch, and fresh/50h on a legacy
epoch-less file — `0m ago`, `3h ago`, `WARNING: 50h old` in both paths.

## BUG-063: the resurrect prune was fixed in the repo and never installed

`install.sh` **copies** scripts into `$PARA_LLM_ROOT/scripts/`, so a repo commit
does not reach the running system until install.sh runs again. The pruning added
to `para-llm-save-state.sh` in September was therefore never live: the installed
copy was still **Jul 16**, and the save directory had regrown to **1771 files /
7.2 MB** after being cleaned to ~54 by hand.

Deploying the current script and triggering one save brought it to **49 files /
456 KB**, and growth is now bounded because the prune is the post-save hook.

This is the same shape as the wake-listener staleness: a fix that exists on disk
in one place while the system runs another copy. Checked the rest of the
installed tree at the same time — only `para-llm-save-state.sh` and
`plugins/claude-state-monitor/state-detector.sh` had drifted.

**File**: `scripts/para-llm-save-state.sh`, `scripts/para-llm-recovery-prompt.sh`

## BUG-064: a long dictation silently stopped recording at the cap

Aaron: *"when I speak for a long time, the transcription just turns off
randomly... I don't realize that it's turned off and I keep talking."*

`STT_WAKE_MAX_DICTATION` (120s) called `end_dictation`. The take ended, whatever
had been said was injected, and **everything spoken after that went nowhere** —
with nothing but the ordinary inject chime to mark it, which is
indistinguishable from the chime you get on purpose. Confirmed in the log:

```
08:10:52  dictation started
08:12:53  dictation timeout after 120s
08:12:55  dictation injected: 922 chars
```

...and then silence, because he was still talking.

The cap now **rolls** the take instead of ending it: `roll_dictation` closes the
current segment, starts a fresh recorder, injects the segment's text, and stays
in dictating state. A long take is a sequence of segments rather than a cliff,
and `send` still ends it.

Order matters — the new recorder starts **before** the old segment is
transcribed. whisper-cli on a two-minute take is seconds of work, and anything
spoken during it would be exactly the speech this is meant to stop losing.

`wav_speech_text` and `strip_edges` were factored out of `end_dictation` so both
paths share one implementation, including the silence guard. `INJECTED_CHARS`
now accumulates across a take (reset in `begin_dictation`) so the send wait
budget reflects everything injected, not just the final segment.

**Verified** end to end with real audio: 5.6s of synthesized speech, rolled at
3s. Segment 1 injected as "first part of this ... before the roll boundary.",
recorder restarted, `.part` cleaned up, and the remaining audio still
transcribed to "and the second part comes after the roll boundary." Nothing lost
across the boundary.

## BUG-065: a dead recorder mid-dictation was completely invisible

Nothing watched the `rec` pid. If the recorder died — mic contention, a device
change — `state` stayed `dictating`, the chip still said so, and the microphone
went nowhere until the take ended. The main loop already restarted
`whisper-stream` on death; the dictation recorder had no such guard.

It now rolls to a fresh recorder on death, keeping whatever was captured, and
**says so out loud** ("recording restarted, please repeat the last sentence")
plus a buzz. A dictation that stops recording silently is the worst failure in
this system, because you only discover it after the fact.

## BUG-066: whether "send" worked depended on whisper's punctuation

Aaron: *"the send button isn't working. I have to say send 10 fucking times."*

`ends_with_send`'s third rule required punctuation immediately before the word:
`[.!?,;:][[:space:]]*[Ss][Ee][Nn][DdTt]`. The theory was that a real command
trails a finished sentence. But whisper's punctuation is arbitrary, so identical
intent worked or didn't depending on whether a comma happened to appear:

```
FIRE    "can you work on those things? Send."
ignore  "can you work on those things send"
ignore  "lets do that send."
ignore  "ok thats the plan send"
```

Every repeat was a coin flip. The 12-word cap also rejected a clear "... Send."
on a longer line, which whisper's 6s window produces constantly during
continuous speech.

Now: the last word being the send word closes the take, within
`STT_WAKE_SEND_END_MAX_WORDS` (20), minus the readings where "send" is a verb
rather than a command — `SEND_VERB_BEFORE` rejects "...want you to send", "...I
think you should send", "...see if the agent will send".

**Verified**: 16 cases — the four that used to fail now fire, the five that
worked still do, and four verb readings plus three non-command lines stay
ignored.

**File**: `plugins/stt/wake-listener.sh`

## BUG-067: commands were unsatisfiable while the agent was talking

Aaron: *"transcribed doesn't work while the agent is talking."* The near-miss log
named it outright:

```
no trigger ('transcribe' heard): narration is playing, so 'transcribe' must be
  the only word — heard 9
  [line: '- Transcribe. - Nothing new to report. My question still stands.']
no trigger ('send' heard): narration is playing, so 'send' must be the only word
  — heard 14  [line: '...from the last day. So, okay, send it.']
```

`matches_word` and `matches_exact_word` required `count == 1` while
`player_speaking`. But the microphone hears **both** parties, so whisper's 6s
window is never a single word while narration is playing — the rule was
unsatisfiable in exactly the situation it governed. One day's log: **5 sends
fired, 39 rejected**, a 11% hit rate, which is "I have to say send 10 times".

Length was never the discriminator. **Position** is: you just spoke, so your
word bounds the window, while the narration's own words sit mid-sentence (`the
gate sends any`, `files and sending. No`). The rule is now "first word, or
within the last two", and `tts_recently_said` — which reads the real TTS text
rather than guessing from the shape of the line — still vetoes anything the
narration actually said.

**Verified** against the real log lines: all five previously-blocked commands
fire, all three narration mid-sentence lines stay rejected, the echo guard still
vetoes a command the narration genuinely spoke, and the same word fires when it
did not.

## BUG-068: the dictating state reported no near-misses at all

`log_near_miss` only ran in the listening branch. A "send" that failed to close
a take left no trace, so the log showed only the attempt that finally worked —
`send-end trigger: 'Send send send send.'` — with the three rejections before it
invisible. Exactly the half of "send is not working" that could not be seen.

`log_near_miss_dictating` now reports why a take did not close: the echo latch,
`'send' was not the last word (heard 'thing' last)`, the word cap, or
`'to send' reads as a verb, not the command`.

**Note on the root cause underneath both.** Output was `MacBook Pro Speakers`
while input was `MacBook Pro Microphone` — the narration playing into the mic
from inches away. This machine has exactly one real microphone (the other input
is a virtual Teams device), so the two uses cannot be split across devices.
Routing narration to headphones removes this whole class of bug at the source
instead of filtering it downstream; `whisper-stream -c ID` and sox's `AUDIODEV`
would allow per-device pinning if a second real mic were ever present.

**File**: `plugins/stt/wake-listener.sh`

## BUG-069: stop guessing which voice is which — subtract the agent's own words

Aaron: *"commands are fucked again can you fix this like for good... so that I
don't have to keep coming back to you every five seconds."*

He was right that the pattern was the problem, not any single bug. My previous
fix had made things worse in a new direction — the agent's own narration started
firing commands:

```
17:26:08  forward trigger: 'The planter has finished. The plan is on forward request, 22.58.'
11:50:17  send trigger: 'Send transcribed.'
11:50:18  transcribe trigger: 'Send transcribed.'
```

### Why every fix traded one failure for another

One microphone hears both parties, so a line can be any mixture of the two. The
listener had been **guessing** which words were whose from the shape of the
line, and each guess fixed one case while breaking another:

| guess | fixed | broke |
|---|---|---|
| `count == 1` while speaking | narration firing commands | unsatisfiable — blocked 39 of 44 sends |
| first word or within last two | commands during narration | `on forward request` fired `forward` |
| `tts_recently_said` veto | the agent's echo | **your** word, whenever the agent used it too |

None of that guessing was ever necessary. `speak_loop` writes the exact text of
each chunk to `tts.speaking` as it plays it — **the system knows precisely what
it is saying**. So subtract it, and what remains is the user.

### The fix

`narration_update` keeps a rolling record of what the agent has said in the last
`STT_WAKE_NARRATION_WINDOW` seconds (12 by default; whisper's `--length 6000`
window can straddle a chunk boundary, so one chunk is not enough history).
`subtract_narration` removes those words from each line before anything looks at
it.

Subtraction is by **count, not set membership**: if the narration said "send"
once and the microphone heard it twice, one survives — and that one is the user.
Set membership threw away both, which is exactly what `tts_recently_said` did.

Everything downstream then works on the user's words alone, so the matchers no
longer need to know whether narration is playing. `matches_word` and
`matches_exact_word` collapse to **one rule** — a command is a lone word, with
at most one filler — and the `tts_recently_said` veto is gone, superseded.

### Why this one should hold

`tests/test-command-matching.sh`: 49 cases, each a bug that actually happened,
using the line whisper really produced. Wired into CI
(`.github/workflows/tests.yml`), which previously only echoed "Branch is up to
date" — nothing had ever checked this code.

Proven to catch regressions, not just pass. Reintroducing three earlier bugs:

```
prefix-matching 'play' again          -> 4 failures
removing narration subtraction        -> 5 failures
restoring the send punctuation rule   -> 4 failures
```

### The acoustic root cause, named

Output was `MacBook Pro Speakers` with input `MacBook Pro Microphone` — the
narration playing into the microphone from inches away. Subtraction handles what
we *said*, but whisper mangles what it *hears* ("playing" → "you're", "rule
sends" → "Fending sends"), and a mangled word cannot be subtracted because it is
not what we said. Headphones remove the class instead of filtering it.

`warn_if_echoing_setup` now says this once at startup, spoken and logged, when
input is the built-in mic and output the built-in speakers. This machine has one
real microphone (the other input is a virtual Teams device), so the two uses
cannot be split across devices; `whisper-stream -c ID` and sox's `AUDIODEV`
would allow it if a second real mic appeared.

**File**: `plugins/stt/wake-listener.sh`, `tests/test-command-matching.sh`,
`.github/workflows/tests.yml`

## BUG-070: `matches_send` was missed in the collapse — and the first tests for it proved nothing

Two mistakes of mine, caught immediately after BUG-069 shipped.

**The matcher I missed.** There are *three* command matchers, not two.
`matches_word` and `matches_exact_word` were collapsed to one rule; the
listening-state `send` goes through a third, `matches_send`, which still had the
unsatisfiable `count == 1` while speaking **and** the `tts_recently_said` veto
after both were removed everywhere else. So the single most used command kept
the exact bug that had just been fixed around it. There are now zero live
`tts_recently_said` calls; the near-miss reporter's "suppressed as echo" reason
is replaced by one that can actually happen ("every word on this line was the
agent's own narration").

**The tests that proved nothing.** The first `matches_send` cases I added passed
*with the bug reintroduced*. Every while-narrating case left a **single-word**
residue, and `count == 1` satisfies that just as well as `count <= 2` — so none
of them could tell the rules apart. The discriminating case is a **two-word**
residue while the agent talks, which is also how people actually speak (nobody
says a bare "send"):

```
narration : the message to three is ready
heard     : uh send the message to three is ready
residue   : [uh send]
  old rule (count==1 while speaking) -> ignore   FAIL
  new rule (count<=2)                -> FIRE
```

Lesson worth keeping: a regression test is only worth the bug it can reproduce.
Each of the three matchers now has a case that fails when its rule is reverted,
verified by reverting it.

60 cases total.

**File**: `plugins/stt/wake-listener.sh`, `tests/test-command-matching.sh`

## BUG-071: the voice was the plain macOS default because edge-tts is 403ing

Aaron: *"The voice is the max default text to speech. Can you figure out why?"*

`edge-tts rc=1`, every call. The real error, which the `rc=1` hid:

```
aiohttp.client_exceptions.WSServerHandshakeError: 403, message='Invalid response status'
  wss://speech.platform.bing.com/.../edge/v1?...&Sec-MS-GEC-Version=1-143.0.3650.75
```

Ruled out, each by measurement rather than assumption:

- **Not the edge-tts version** — 7.2.8 installed, and 7.2.8 is the newest on PyPI.
- **Not clock skew** (the usual cause; the `Sec-MS-GEC` token is time-derived) —
  measured **+0.8s** against Microsoft's own `Date` header.
- **Not the token** — `--list-voices` sends the same `Sec-MS-GEC` and succeeds.
- **Not the client version string** — probed `1-144`, `1-145`, `1-146` and
  `1-130`: all 403.
- **Not the voice or the rate flag** — every voice, with and without `--rate`.
- **Not the network** — the voices endpoint over plain HTTPS works.

So Microsoft is refusing the synthesis WebSocket for this client, full stop.
Nothing to fix locally. That is the standing risk in depending on an
unauthenticated reverse-engineered endpoint, and it came due.

Which left `say` — and **no Premium or Enhanced voice is installed** on this
machine (`say -v '?' | grep -ci 'premium|enhanced'` → 0), so the only
non-novelty voice present is Samantha. Hence "the max default text to speech".

### Two fixes

**The fallback voice is now chosen, not hardcoded.** `_best_say_voice()` ranks
what is actually installed — Premium, then Enhanced, then the decent compacts —
so downloading a voice in System Settings is the whole fix, with no code change.
Verified: picks `Samantha` today, honours `SPEAKLOOP_SAY_VOICE`, and would pick
`Ava (Premium)` the moment it exists.

**A circuit breaker, because retrying a hard 403 is pure waste.** Every chunk
was paying three failed attempts forever. Measured steady state over 12 chunks:

```
always 3 edge attempts (before)      3.63s per chunk
circuit breaker (after)              1.02s per chunk
  -> 2.61s saved per chunk (3.6x), ~26s less dead air on a 10-chunk turn
```

After `EDGE_FAIL_LIMIT` consecutive failures it stops asking for
`EDGE_COOLDOWN` (10 min), then re-probes with a *single* attempt and resets on
success ("edge-tts is back"). Verified both the trip and the recovery.

It also now explains itself once instead of silently degrading the voice and
leaving it to be discovered: that this is Microsoft refusing rather than a local
fault, and where to install a better local voice.

**Correction to an earlier figure in this file**: a first measurement of "21.9s
for 3 failed attempts" did not reproduce — it included interpreter and DNS
warm-up. The repeatable cost is ~2.6s of waste per chunk.

**File**: `prototype/speak_loop.py`

## BUG-072: a local neural voice, served by one daemon for the workspace

edge-tts is gone and not coming back (BUG-071): a reverse-engineered Microsoft
endpoint, refused with a flat 403, surviving four days of near-total silence, so
not a rate limit that cools off. There is no account to attach and no paid tier
for *that* endpoint — it is the private WebSocket behind Edge's "Read Aloud"
button, authenticated by a `TrustedClientToken` compiled into Edge. Which is
also why there is no deprecation notice to find: there was never a published API
to deprecate. The official equivalent is Azure AI Speech (key, 0.5M neural
chars/month free), and `en-US-AndrewNeural` is an Azure voice — but that is a
third-party dependency again.

So: **Kokoro, locally.** Aaron picked `am_michael` by ear.

`plugins/tts/kokoro-daemon.py` is one service for the whole workspace. The model
costs ~5s to load and ~160MB resident, so it loads once and every pane shares
it; `toggle-speak.sh` starts it with a port-busy check, which makes a second
start a no-op and lets every pane's toggle just try. One ONNX file plus one
28MB voices file covers **54 voices**, switchable per request at no cost,
because the voices are style embeddings rather than separate models.

ONNX, not the torch `kokoro` package that was already installed: torch managed
**0.3x realtime with the model resident** — unusable at any level of
persistence. ONNX dropped model load from 39.6s to 2.4s.

Two of my own assumptions were measured and wrong:

- I shipped the daemon serialised, reasoning that the intra-op pool already
  uses every core so concurrency would only contend. Measured: 0.74x at one
  worker, 1.13x at two, **1.66x at three**. Serialising put it *under* the 1.0x
  that keeping up with playback requires. Default is now 3.
- I told Aaron "~2.4x aggregate, ~5s to first word" before measuring. The real
  figures were 1.66x and worse-than-quoted latency.

### The numbers are not trustworthy yet, and the reason matters

Latency came back erratic and mostly sub-realtime (0.22x on a 69-char chunk,
0.96x on 138, 0.57x on 552). The cause is not Kokoro:

```
load averages: 113.31 96.91 87.27   on 10 cores (8 perf + 2 efficiency)
```

**11x oversubscribed**, with fseventsd at 76%, a Virtualization VM at 44%, and
two Ingestscale apps at 32%/23%. No synthesis benchmark means anything in that
environment. It also casts doubt on the earlier conclusion recorded in
`tmux-calls-are-expensive` — a ~525ms `tmux capture-pane` was attributed to
tmux's single-threaded server, and sustained load above 100 is at least as
likely an explanation.

Shipped anyway because it degrades safely: unreachable daemon or failed
synthesis falls through to `say` (verified: 2.26s, `.aiff`), and `say` now picks
the best installed voice (BUG-071). Re-measure on an unloaded machine before
trusting any figure here.

**File**: `plugins/tts/kokoro-daemon.py`, `prototype/speak_loop.py`,
`prototype/toggle-speak.sh`

## BUG-073 (correction): the bad numbers in BUG-058 and BUG-072 were machine load

Re-measured on the same machine while it was quiet. Two earlier conclusions in
this file were drawn from measurements taken at load averages above 100 on 10
cores, and both were wrong.

**BUG-058 said** a `tmux capture-pane -p` costs ~525ms because tmux's server is
single-threaded, and that every poll budget therefore ran ~5x long.

```
under load (113-387):  ~525ms per call
quiet machine:         < 1ms per call
```

The premise was contention, not tmux. The *fix* in BUG-058 stands and should
stay — budgeting a poll loop on the wall clock rather than `waited += 100` is
right whatever the reason an iteration is slow, and it is the difference between
a budget meaning what it says and silently running long. But tmux is not
inherently expensive here, and nothing should be designed around the belief that
it is.

**BUG-072 said** Kokoro's throughput was "erratic and mostly sub-realtime" and
flagged the figures as untrustworthy. They were, and here is the same benchmark
quiet:

| chunk | at load 113-387 | quiet |
|---|---|---|
| 69 chars | 15.58s (0.22x) | **0.94s (3.58x)** |
| 138 chars | 7.16s (0.96x) | **2.54s (2.71x)** |
| 276 chars | 17.97s (0.77x) | **4.20s (3.30x)** |
| 552 chars | 48.54s (0.57x) | **9.26s (3.01x)** |
| 3 workers, aggregate | 1.66x | **5.45x** |

Model load also fell from 4.92s to 1.26s.

So Kokoro is roughly **3x realtime single-threaded and 5.45x aggregate** —
faster than `say` (1.6x), and time-to-first-word on a short chunk is under a
second rather than the 4-5s predicted. It is comfortably the right default, and
the concern recorded in BUG-072 about it being too slow to keep up with playback
was an artefact.

The machine was running 28 concurrent `claude` processes, a Virtualization VM at
182% of one core, and 645 processes total. **Record the load average next to any
timing measurement in this repo**, and do not draw architectural conclusions
from one taken above ~10x oversubscription.

**File**: documentation only; no behaviour change.

## BUG-074: saying "transcription" ended the dictation

Reported as "I talked for minutes and then it cut me off ... it is by itself
stopping my transcription" — a take ending on its own, mid-sentence, submitting
a half-finished thought. Two instances, both in `stream.log`, with the trigger
line naming its own cause:

```
08:35:28  transcribe-end trigger: 'transcription.'
08:35:46  transcribe-end trigger: 'by itself stopping my transcription.'
```

**Cause.** `stem8` truncates each command word to 8 characters, so
`TRANSCRIBE_STEM` is `transcri`, and every matcher tested membership with
`[[ "$w" == "$stem"* ]]`. The end-of-take rule is "the last word matches, within
6 words". `transcri` also prefixes **transcription, transcriptions, transcript,
transcripts, transcribing** — which is the vocabulary of talking about
dictation. Discussing the feature therefore ended the dictation.

The comment above `stem8` presented this as the point of stems ("so
'transcribe' also matches whisper renderings like 'transcription'/'transcribed'")
and `tests/test-command-matching.sh` asserted it outright:

```bash
# transcribe KEEPS prefix matching on purpose: "transcription" should fire it
expect FIRE   word  transcri "transcription"
```

so the suite could not have caught it — 60 green tests included a green test
for this bug. **A test that asserts current behaviour is documentation, not a
regression test.**

**Fix.** The rule `send` has always had, generalised. `send` never
prefix-matched, because "sending"/"sentence" would fire it, and BUG-053/055 gave
`play`/`pause` the same treatment after `"playing."` resumed playback.
Transcribe was the command left out — and the worst one to leave out, since the
feature's own name is a noun form of its command word.

Each stem now registers the forms that may fire it via `register_cmd`: the word,
`+s`, `+d`, `+ed`, plus whisper mishearings observed in real dictations
(`subscribe` for transcribe, `sent` for send). `word_is_cmd` tests membership of
that list; an unregistered stem falls back to the old prefix test so a custom
`STT_WAKE_*_WORD` still matches something. Stems remain the index for the echo
latch and the near-miss reporter, where generosity is free.

The same trap was live in every other prefix-matched command and is now covered:
`cancellation` fired `cancel`, `forwarding` fired `forward`, `recapture` fired
`recap`, `windowless` fired `window`.

A rejected trailing word now reports what it actually was instead of
`UNEXPLAINED`, so the next member of this class is one grep away.

Suite: **90 cases, 0 failures**. With the registry disabled — the documented
fallback, which reproduces the old prefix behaviour exactly — **44 fail**.

**File**: plugins/stt/wake-listener.sh (`stem8` comment, `cmd_forms`,
`register_cmd`, `word_is_cmd`, `matches_word`, `is_burst`, `log_near_miss`,
`log_near_miss_dictating`); tests/test-command-matching.sh

## BUG-075: silence closed the take (a regression from BUG-074)

Same report as BUG-074 — "it's still cutting me off halfway through, it's
ending the transcription session by itself" — with a different cause, created by
the BUG-074 fix. The log line is unambiguous:

```
16:36:48  transcribe trigger: 'transcribe.'
16:36:48  dictation started
16:36:56  transcribe-end trigger: '[BLANK_AUDIO]'    <- 8s in, nobody spoke
16:36:57  dictation injected: 33 chars
```

**Cause.** whisper emits `[BLANK_AUDIO]` continuously while nobody is talking,
and `normalize()` strips it to the empty string, so an empty normalized line is
the hot path during every pause in a dictation.

`cmd_forms()` printed its forms padded with a space at **both** ends, and
`register_cmd` concatenated one call per registered word. Registering
`transcribe` together with its `subscribe` alias therefore produced:

```
 transcribe transcribes transcribed transcribeed  subscribe subscribes ...
                                                ^^ double space
```

`word_is_cmd` tests membership as `[[ "$forms" == *" $w "* ]]`. For an empty
`$w` that reduces to `*"  "*`, which matched the junction. The empty string
became a form of "transcribe"; end mode tests only the **last** word; so a line
of pure silence closed the take.

The matcher BUG-074 replaced tested `[[ "$w" == "$stem"* ]]`, which is false for
`""`. **Replacing a prefix test with a membership test made the empty string a
member.** `all_words_send` already guarded this with `(( count >= 1 ))`, two
functions away in the same file.

**Fix**, at every level, because one guard in the wrong place is what caused it:

| function | guard |
|---|---|
| `cmd_forms` | no edge spaces, so joins cannot create a double space |
| `register_cmd` | collapses whitespace, pads exactly once |
| `word_is_cmd` | rejects an empty word outright, whatever the list holds |
| `matches_word` | rejects an empty line in either mode |

Both of the only two end-of-take paths are now verified against silence:
`transcribe-end` through `matches_word`, `send-end` through `ends_with_send`.
The 120s cap and recorder death call `roll_dictation`, which keeps recording and
cannot end a take.

**The process failure worth keeping.** BUG-074 was verified by checking that
the mechanism I had theorised about was gone — "transcription" no longer ends a
take — and that check passed on the live file. It was never verified against the
symptom the user reported, which is that a take runs to completion. Verify the
complaint, not the diagnosis.

Suite: **101 cases, 0 failures**; with the four guards removed, the 4 silence
cases fail.

**File**: plugins/stt/wake-listener.sh (`cmd_forms`, `register_cmd`,
`word_is_cmd`, `matches_word`); tests/test-command-matching.sh

## BUG-076: every status line lied about silence (`normalize` never trimmed)

`mic_health` said *"I can hear you: 40 of the last 40 segments had speech"* while
the raw spool held 180 frames, 8 of them non-blank, and all 8 were noise
annotations — `(water splashing)`, `(birds chirping)`. Both numbers came from the
same log, so one of them had to be a lie.

**Cause.** whisper writes a leading space on every line. `normalize()` stripped
bracketed and parenthesised annotations and squeezed runs of spaces, but `tr -s
' '` squeezes without trimming:

```
" [BLANK_AUDIO]"  ->  " "        # non-empty!
```

Four guards test that result with `[[ -n ... ]]`, so all four were inverted for
silence, which is the normal state between words:

| guard | what it actually did |
|---|---|
| `mic_health` | counted every silent frame as speech |
| echo latch | cleared on silence, defeating the guard whose own comment records the cost: "a dictation ended one second after it started" |
| `voice.active` | marked the user as permanently talking, so the working heartbeat never played and `stream-watcher` ducked forever |
| near-miss reason | could never report a line that was entirely the agent's own narration |

The **matchers** were unaffected, because they word-split and a lone space
yields no words. That is exactly why this survived so long: commands kept
working while every line that explained them was wrong, so each debugging
session was steered away from the truth.

**Fix.** `normalize` trims, at the source: `sed -E 's/^ +//; s/ +$//'`. One
change, all four guards correct. Covered by the `norm_is_empty` / `norm_is_speech`
cases in `tests/test-command-matching.sh`, which assert the exact bytes whisper
writes, leading space included.

**File**: plugins/stt/wake-listener.sh (`normalize`)

## BUG-077: one missed probe pinned the voice to the robot for good

Report: *"what happened to my tts? It's using fallback."* The daemon was up the
whole time — `/health` answered 200 in 53ms while the complaint was being typed.

**Cause.** `kokoro_ready()` cached its probe, which is correct for the hot synth
path. But a `False` never expired:

```python
_kokoro = {"up": None}          # None = unknown, True/False = last probe

def kokoro_ready() -> bool:
    if _kokoro["up"] is not None:
        return _kokoro["up"]    # a False returns here, forever
```

The **only** code that reset the cache was in `kokoro_synth`'s error path:

```python
    except Exception as e:
        _kokoro["up"] = None    # re-probe; the daemon may have died
```

and that line is unreachable unless `kokoro_ready()` already returned True. So
the recovery path was gated on the condition it was meant to recover from — a
one-way door. A single 5s probe losing a race with machine load (this box swings
to triple-digit load, and a stray pre-fix listener was holding ~80% of a core for
two days) dropped the loop to `say` for its entire lifetime.

It was also **silent**. The edge path logs when it degrades; the kokoro path
logged a failed *synth* only, so a failed *probe* — the case that actually
happens — made no sound and left no line. The engine comment two screens up
states the intent it missed: *"say why, once, instead of silently degrading the
voice"*.

**Fix.**

| behaviour | before | after |
|---|---|---|
| `True` verdict | cached | cached (unchanged — `kokoro_synth` still resets to `None` if the daemon dies under us) |
| `False` verdict | permanent | expires after `SPEAKLOOP_KOKORO_RECHECK_SECS`, default 30s |
| failed probe | silent | one line naming the URL and the exception, once per outage |
| recovery | never happened | logged when the neural voice returns |

**Lesson.** A cached negative verdict about a shared, long-lived service is a
claim about the future, not a measurement. Cache the success; let the failure
expire.

**File**: prototype/speak_loop.py (`kokoro_ready`)
**Test**: tests/test-kokoro-probe.py (12 cases; 2 fail against the old code)

## BUG-078: every voice command was dead — `declare -A` under macOS bash 3.2

**Symptom.** Speak mode (Ctrl+b o) narrated fine, but no voice command did
anything. Reported as "I said repeat and it isn't working"; `recap`, `send`,
`transcribe` and the rest were equally dead.

**Cause.** BUG-074 (#98) added the stem → forms registry as an associative
array:

```bash
declare -A CMD_FORMS=()
```

`toggle-speak.sh` launches the listener as `nohup bash wake-listener.sh`, and on
this machine `bash` is `/bin/bash` 3.2 — Homebrew bash is not installed, so
tmux's PATH finds nothing newer. Associative arrays are Bash 4. The listener
died at startup, before its main loop, every time:

```
wake-listener.sh: line 384: declare: -A: invalid option
wake-listener.sh: line 394: transcri: unbound variable
```

(The second line is 3.2 treating `CMD_FORMS` as an indexed array and evaluating
the subscript `transcri` arithmetically, which `set -u` rejects.) The only trace
was `/tmp/para-speakloop/<pane>.wake.log`. Narration comes from `speak_loop.py`,
a separate process, so speak mode *looked* healthy.

`tech-stack` already says scripts must avoid associative arrays for exactly this
reason. The matcher suite (`tests/test-command-matching.sh`) had the same
`declare -A`, so it could only ever have passed under a newer bash — it tested
the matchers, not the shell they would really run in.

**Fix.** Two parallel indexed arrays (`CMD_STEMS` / `CMD_FORMS`) with a linear
scan — ~14 stems, no subshell on the per-word hot path. Re-registering a stem
replaces it, as the map assignment did. The same pattern `NEAR_MISS_KEYS` /
`NEAR_MISS_AT` already uses in this file. Every other array idiom in the script
was checked against 3.2 with `set -u` (empty-array `"${a[@]}"` is the classic
3.2 trap; the file already guards it).

**Still open.** `scripts/para-llm-restore.sh` (Ctrl+b r) has its own
`declare -A SAVED_ENTRIES` and runs under the same `/bin/bash`.

**Debugging.** If voice commands do nothing, read the wake log before anything
else: `cat /tmp/para-speakloop/<pane>.wake.log`. An empty log is healthy; any
shell error there means the listener is not running at all.

**File**: plugins/stt/wake-listener.sh (`register_cmd`, `word_is_cmd`)
**Test**: `/bin/bash tests/test-command-matching.sh` (114 pass under 3.2; the
suite now runs under the shell the listener really gets)

## BUG-079: the echo guard never subtracted the last word of a narrated sentence

**Symptom.** None reported yet; found while adding "read that". A narrated
sentence that *ends* on a command word — "If it looks right, say send." — could
fire that command from the speakers.

**Cause.** `narration_update` put `tts.speaking` into the subtraction pool
verbatim. `speak_loop.py` writes that file lowercased but with its punctuation,
so the pool held `send.` while whisper's line, through `normalize()`, held
`send`. They never compared equal, so the last word of every narrated sentence
(and any word next to a comma) escaped subtraction. A lone survivor is exactly
what the ≤2-word rule accepts as a command.

The suite hid it: its `narrating` helper appended `normalize(text)` straight to
the pool, a cleaner pool than the listener ever had. Pointed at the old
`narration_update`, one existing BUG-069 case fails as well: the live listener
could never have passed it.

**Fix.** `narration_words()` puts the narration into the shape `normalize()`
gives the mic: lowercase letters and single spaces. It deliberately keeps
bracketed text, because in narration that is words the speakers really say,
not whisper's noise markup. `narrating` in the suite now writes the file the
way `speak_loop` does and reads it back through the real `narration_update`.

**File**: plugins/stt/wake-listener.sh (`narration_words`, `narration_update`)
**Test**: `/bin/bash tests/test-command-matching.sh` — "BUG-079" section (4
cases that fired before)

## BUG-080: a selection reading (Ctrl+b P) ignored "pause", and dictation un-held it

**Symptom.** Found while wiring "read that" to the reader, before anyone hit it:
- During a Ctrl+b P reading, "pause" did not pause the reading. It set the
  narration's pause, which the reading was already holding, and the reading
  talked straight through.
- "transcribe" during a reading left the reading playing into the dictation
  mic.
- When the dictation ended, `resume_playback` deleted the speak loop's pause
  file, which was the reading's hold, so the agent started narrating over the
  selection.

**Cause.** `speak-selection.py` plays outside `speak_loop`, and the listener
only knew how to pause `speak_loop`. Nothing told it a reading existed.

**Fix.** The reader now pauses while `/tmp/para-llm-tts/selection.paused`
exists. It cuts the sentence in progress and replays it from its start on
resume. The listener drives that file:
- "pause" during a reading pauses the reading, and "play" resumes it. Saying
  "pause" again also pauses the narration, so it stays quiet afterwards.
- Dictation pauses the reading and resumes it when it ends. A reading you
  paused yourself stays paused; this is tracked by the reader's pid.
- "cancel" stops the reading.
- `resume_playback` never lifts the narration's pause under a live reading. It
  hands the pause to the reader instead (`selection.hold`), and the reader
  lifts it when it finishes.
- A paused reading is stopped when the listener exits, since nobody is left to
  say "play".

**File**: plugins/stt/wake-listener.sh (`reading_*`, `resume_reading`,
`pause_playback`, `resume_playback`, `do_pause`, `do_play`, `do_cancel`),
plugins/tts/speak-selection.py (`play`, `PAUSED_FILE`)
**Test**: `tests/test-command-matching.sh` — "read that: pause / play / cancel /
dictation" (18 checks against the real handlers); `tests/test-speak-selection.py`
— "pause and play"

## BUG-081: Ctrl+b c could not open a session for a repo without an "origin" remote

**Symptom.** Ctrl+b c → matterboard-secure → New (or Attach) stopped at
"No remote 'origin' found in /Users/aaron/code/matterboard-secure", deleted the
env directory it had just made, and closed. Resume had nothing to offer, since
no clone had ever been made. So there was no way to start a session for that
project at all.

**Cause.** Both clone paths ran `git remote get-url origin`. matterboard-secure's
only remote is called `secure`. Attach had the same assumption a second time:
it listed `git branch -r` and stripped only `origin/`, so a `secure` repo would
have offered `secure/main` as a branch name.

**Fix.** `clone_remote` picks `origin` if there is one, else the remote the
checked-out branch tracks, else the repo's only remote. It refuses to guess
between several. `clone_url` turns that into the URL, or into a message naming
the remotes. Attach fetches and lists that remote's branches with its own
prefix stripped. The env's clone still calls its remote `origin`, since that is
`git clone`'s default and what the save/restore scripts read.

**File**: tmux-new-branch.sh (`clone_remote`, `clone_url`, `select_remote_branch`,
the New and Attach clone loops)
**Test**: `/bin/bash tests/test-new-branch-remote.sh` (13 checks against local
bare repos)

## BUG-082: speak mode read Haiku's refusal message aloud as narration

**Symptom.** In speak mode on a matterboard-secure pane, the voice said "API
Error: Haiku 5.5 can't help with this. Start a new session to continue... How
to reword it: https://code.claude.com/docs/en/errors..." in the middle of the
narration, more than once. It sounded like the agent was refusing. The agent
was fine: the text is in no transcript. It came from the narration rewriter.

**Cause.** `_claude()` in `speak_loop.py` read `claude -p`'s stdout and never
looked at the exit code. On any API error, a refusal included, `claude -p`
exits 1 and prints the error message on **stdout** (checked: an unknown
model gives exit 1 and the message on stdout). So the error became that
block's narration. (Why Haiku refused at all is BUG-083: it was the context
`claude -p` loaded, not the agent text, as first guessed here.) The retry
made it worse: it asked the same Haiku again with a longer timeout, and that
usually refuses the same text again. The recap (on Sonnet) went through the
same `_claude()` with the same flaw.

**Fix.** `_claude_run()` returns `(text, failure)`. A non-zero exit, stdout
starting with "API Error", or empty output is a failure, logged with the CLI's
own error line and never returned as text. `_claude_twice()` owns the one retry:
- a **timeout** retries the same model with more time, as before;
- an **API error** retries on `SPEAKLOOP_REWRITE_FALLBACK_MODEL` (default
  `sonnet`), since the same model would most likely refuse again.

The recap keeps retrying its own model (no fallback). A block that fails twice
is skipped silently, as before.

**File**: prototype/speak_loop.py (`_claude_run`, `_claude_twice`, `rewrite`,
`recap`)
**Test**: `python3 tests/test-rewrite-errors.py` (15 checks; a stub `claude` on
PATH plays each model's part. Against the old `speak_loop.py`, 8 of them fail.)

## BUG-083: Haiku refused the narration because `claude -p` loaded the user's whole setup

**Symptom.** After BUG-082 stopped the refusal message being *spoken*, the
refusals themselves remained: "Haiku 5.5 can't help with this... It looked like
a request for Claude's internal reasoning" (`[reasoning_extraction]`). There was
a quieter form too. Spoken lines like "The narration I was writing was stopped
by a safety check, so I won't continue" and "If you paste the material you want
narrated, I can rewrite it" were Haiku's apology after a **mid-stream** safety
stop. Claude Code tells the model its response was stopped, the model
apologises, and the call exits 0 with the apology as its output.

**Cause.** A bare `claude -p --model haiku` is a full Claude Code session. It
loads Claude Code's system prompt, the global and project CLAUDE.md, skills,
plugins and their hooks, and every MCP server, about **80K tokens** for a
two-sentence rewrite. It also inherits the global `effortLevel` (xhigh). In
that context, Haiku 5.5's reasoning-extraction safeguard treats "rewrite this
captured coding-agent output" as a request to dump a session. Measured with one
fixed narration request, 3 runs each (`--output-format json`, counting
`safety_stops`):

| context | flagged | context tokens | time |
|---|---|---|---|
| bare `claude -p` (what speak mode ran) | 3/3 | 80K | ~4.5s |
| `--disable-slash-commands` (no skills) | 3/3 | 73K | ~3.6s |
| `--strict-mcp-config` (no MCP servers) | 0/3 | 28K | ~1.8s |
| `--safe-mode` | 0/3 | 20K | ~1.4s |
| `--system-prompt` only | 1/3 (mid-stream stop) | 37-73K | ~3.3s |
| safe-mode + no tools + own system prompt + `--effort low` | 0/3 | 0.9K | ~1.4s |

The MCP servers are most of the load: with `--tools ""` alone, every MCP tool
loads undeferred and the context jumps to 576K tokens. The rate is not stable.
A first replay of this morning's 13 real blocks had no refusals; a second had 1.
The synthetic request was refused every time.

**Fix.** The narrator now runs with none of the user's setup. `CLAUDE_ARGS` is
`--safe-mode --tools "" --no-session-persistence --output-format json`, plus
its own `--system-prompt` and an explicit `--effort`
(`SPEAKLOOP_REWRITE_EFFORT`, default `low`; `SPEAKLOOP_RECAP_EFFORT`, default
`medium`). The JSON result makes a mid-stream stop visible (`safety_stops`):
it is treated like a refusal and retried on the fallback model, never spoken.
On this morning's real blocks: bare setup 1/13 refused, median 4.3s; minimal
0/26, median 2.2s; recaps 0/2 both ways. Side effects: no session file per
narration, and the user's SessionStart/SessionEnd/PreToolUse hooks no longer
fire for every narration call.
`plugins/tts/summarize-for-speech.sh` (Ctrl+b p with the `claude` backend) gets
the same flags.

**File**: prototype/speak_loop.py (`CLAUDE_ARGS`, `NARRATOR_SYSTEM`,
`_claude_run`), plugins/tts/summarize-for-speech.sh (`run_claude`)
**Test**: `python3 tests/test-rewrite-errors.py` (25 checks: the flags, safety
stops, refusals, retries)
**Needs**: a `claude` CLI with `--safe-mode`, `--effort` and
`--no-session-persistence` (2.1.340 has all three). An older CLI fails every
call, which is logged as `✗ claude -p ... unknown option`.
