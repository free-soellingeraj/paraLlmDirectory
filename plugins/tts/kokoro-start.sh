#!/usr/bin/env bash
# kokoro-start.sh — make sure the shared Kokoro daemon is running.
#
# One daemon serves the whole workspace: the model costs seconds to load and
# ~160MB resident, so it is loaded ONCE and every caller talks to the same
# service. Idempotent: if anything already answers /health this does nothing,
# and kokoro-daemon.py itself exits quietly when the port is taken, so every
# caller can just try. Returns at once — it does not wait for the model to load.
#
# Callers: prototype/toggle-speak.sh (Ctrl+b o), plugins/tts/speak-selection.py
# (Ctrl+b P). One copy of this logic, so the two cannot drift apart.
set -uo pipefail

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DAEMON="$DIR/kokoro-daemon.py"
RUN="/tmp/para-speakloop"; mkdir -p "$RUN"
KOKORO_PORT="${KOKORO_PORT:-8788}"

[[ -f "$DAEMON" ]] || exit 0
curl -sf -m 2 "http://127.0.0.1:$KOKORO_PORT/health" >/dev/null 2>&1 && exit 0

# Homebrew python3.11, not python3: that is where install.sh puts kokoro-onnx,
# because the default python3 is newer than onnxruntime ships wheels for.
KOKORO_PY="${KOKORO_PY:-/opt/homebrew/bin/python3.11}"
[[ -x "$KOKORO_PY" ]] || KOKORO_PY="python3"
nohup "$KOKORO_PY" "$DAEMON" --port "$KOKORO_PORT" \
    >> "$RUN/kokoro-daemon.log" 2>&1 &
echo $! > "$RUN/kokoro-daemon.pid"
