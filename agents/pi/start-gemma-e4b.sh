#!/bin/bash
# Gemma 4 E4B local for data-secure Pi work (16GB-friendly).
# llama-server :8095  +  tool-repair proxy :8096
set -euo pipefail

LLAMA="${LLAMA_SERVER:-$HOME/llama.cpp/build/bin/llama-server}"
MODEL="${MODEL:-$HOME/llama.cpp/models/google_gemma-4-E4B-it-Q4_K_M.gguf}"
HOST="${HOST:-127.0.0.1}"
PORT="${PORT:-8095}"
PROXY_PORT="${PROXY_PORT:-8096}"
# large ctx for multi-CSV / long tool sessions (model train n_ctx=131072)
# override if RAM tight: CTX=32768 ~/tools/start-gemma-e4b.sh
CTX="${CTX:-65536}"
NGL="${NGL:-99}"
ALIAS="${ALIAS:-gemma4-e4b}"
PARALLEL="${PARALLEL:-1}"
CTK="${CTK:-q8_0}"
CTV="${CTV:-q8_0}"
LOG_DIR="${OPENCLAW_STATE_DIR:-$HOME/.openclaw}/logs"
LOG="$LOG_DIR/gemma-e4b.log"
PIDF="$LOG_DIR/gemma-e4b.pid"
PROXY_LOG="$LOG_DIR/gemma-e4b-tool-repair.log"
PROXY_PIDF="$LOG_DIR/gemma-e4b-tool-repair.pid"
mkdir -p "$LOG_DIR"

if [[ ! -x "$LLAMA" ]]; then echo "missing $LLAMA" >&2; exit 1; fi
if [[ ! -f "$MODEL" ]]; then echo "missing $MODEL" >&2; exit 1; fi

start_proxy() {
  if [[ -f "$PROXY_PIDF" ]]; then
    old=$(cat "$PROXY_PIDF" 2>/dev/null || true)
    if [[ -n "${old:-}" ]] && kill -0 "$old" 2>/dev/null; then
      echo "tool-repair already running pid=$old on :$PROXY_PORT"
      return 0
    fi
  fi
  if command -v lsof >/dev/null; then
    pids=$(lsof -tiTCP:"$PROXY_PORT" -sTCP:LISTEN 2>/dev/null || true)
    if [[ -n "${pids:-}" ]]; then kill $pids 2>/dev/null || true; sleep 0.5; fi
  fi
  : >"$PROXY_LOG"
  UPSTREAM="http://${HOST}:${PORT}" PROXY_HOST=127.0.0.1 PROXY_PORT="$PROXY_PORT" \
    nohup python3 "$HOME/tools/openai-tool-repair-proxy.py" >>"$PROXY_LOG" 2>&1 &
  echo $! >"$PROXY_PIDF"
  echo "tool-repair proxy pid=$(cat "$PROXY_PIDF")  http://127.0.0.1:${PROXY_PORT} → :${PORT}"
}

if [[ -f "$PIDF" ]]; then
  old=$(cat "$PIDF" 2>/dev/null || true)
  if [[ -n "${old:-}" ]] && kill -0 "$old" 2>/dev/null; then
    echo "llama-server already running pid=$old on $HOST:$PORT"
    start_proxy
    echo "  Pi provider: local-gemma-e4b  →  http://127.0.0.1:${PROXY_PORT}/v1"
    exit 0
  fi
fi

if command -v lsof >/dev/null; then
  pids=$(lsof -tiTCP:"$PORT" -sTCP:LISTEN 2>/dev/null || true)
  if [[ -n "${pids:-}" ]]; then kill $pids 2>/dev/null || true; sleep 1; fi
fi

: >"$LOG"
# Flash Attention & SWA reduce memory and speed up inference on M4
FLASH_ATTN="${FLASH_ATTN:-on}"
SWA_FULL="${SWA_FULL:-true}"

nohup "$LLAMA" \
  -m "$MODEL" \
  --host "$HOST" \
  --port "$PORT" \
  -ngl "$NGL" \
  -c "$CTX" \
  -np "$PARALLEL" \
  -a "$ALIAS" \
  -ctk "$CTK" \
  -ctv "$CTV" \
  --jinja \
  --fit off \
  --flash-attn "$FLASH_ATTN" \
  $( [ "$SWA_FULL" = "true" ] && echo "--swa-full" ) \
  >>"$LOG" 2>&1 &
echo $! >"$PIDF"
echo "started llama-server pid=$(cat "$PIDF")"
echo "  model: $MODEL"
echo "  ctx=$CTX  alias=$ALIAS"

for i in $(seq 1 45); do
  code=$(curl -sS -m 2 -o /dev/null -w '%{http_code}' "http://${HOST}:${PORT}/v1/models" 2>/dev/null || echo 0)
  if [[ "$code" == "200" ]]; then
    echo "  llama ready after ${i}s"
    break
  fi
  if ! kill -0 "$(cat "$PIDF")" 2>/dev/null; then
    echo "process died; log:" >&2
    tail -30 "$LOG" >&2
    exit 1
  fi
  sleep 1
done

start_proxy
echo "  raw API:   http://${HOST}:${PORT}/v1"
echo "  Pi uses:   http://127.0.0.1:${PROXY_PORT}/v1  (tool-call repair)"
echo "  log:       $LOG"
echo ""
echo "  Run Pi with:"
echo "    pi --provider local-gemma-e4b --model gemma4-e4b"
