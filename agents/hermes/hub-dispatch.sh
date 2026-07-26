#!/bin/bash
# hub-dispatch.sh — Send a task to all agents in parallel
# Usage: hub-dispatch.sh "prompt text"

TASK="$1"
WORKDIR="${HOME}/.agent-collab"
TIMESTAMP=$(date +%Y%m%d-%H%M%S)

# Find Hermes CLI — check common install paths
HERMES_CLI=""
for try in "$HOME/.hermes/hermes-agent/venv/bin/hermes" "/usr/local/bin/hermes" "/opt/homebrew/bin/hermes"; do
  if [ -x "$try" ]; then
    HERMES_CLI="$try"
    break
  fi
done

if [ -z "$HERMES_CLI" ]; then
  echo "[ERROR] Hermes CLI not found. Install or set HERMES_CLI env var."
  exit 1
fi

# Write to inbox
cat > "$WORKDIR/inbox/${TIMESTAMP}.md" << INBOXEOF
# hub-task-${TIMESTAMP}
**from**: user
**timestamp**: $(date -Iseconds)

## Issue
$TASK

## Agents Requested
hermes, pi, openclaw
INBOXEOF

# Dispatch to Hermes (safe-mode, no tool loops)
echo "[$(date +%H:%M:%S)] Dispatching to Hermes..."
HERMES_OUT=$($HERMES_CLI chat --safe-mode -t "" --max-turns 0 -q "$TASK" -Q 2>/dev/null | tail -1)
echo "$HERMES_OUT" > "$WORKDIR/hermes/outbox/${TIMESTAMP}.md"
echo "[$(date +%H:%M:%S)] Hermes done: $(echo "$HERMES_OUT" | wc -c) bytes"

# Dispatch to Pi/Gemma E4B (local)
echo "[$(date +%H:%M:%S)] Dispatching to Pi..."
PI_OUT=$(curl -s http://localhost:8095/v1/chat/completions \
  -H "Content-Type: application/json" \
  -d "{
    \"model\": \"gemma4-e4b\",
    \"messages\": [{\"role\":\"user\",\"content\":$(echo "$TASK" | python3 -c "import json,sys; print(json.dumps(sys.stdin.read().strip()))")}],
    \"temperature\": 0.3,
    \"max_tokens\": 2000
  }" 2>/dev/null | python3 -c "import json,sys; d=json.load(sys.stdin); print(d['choices'][0]['message']['content'])" 2>/dev/null)
echo "$PI_OUT" > "$WORKDIR/pi/outbox/${TIMESTAMP}.md"
echo "[$(date +%H:%M:%S)] Pi done: $(echo "$PI_OUT" | wc -c) bytes"

# Mark as complete
mv "$WORKDIR/inbox/${TIMESTAMP}.md" "$WORKDIR/archive/${TIMESTAMP}.md"
echo "[$(date +%H:%M:%S)] Task ${TIMESTAMP} complete — archived"
