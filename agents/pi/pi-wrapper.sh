#!/bin/bash
# Pi RAG Wrapper — injects relevant context before querying Pi
# Usage: pi-wrapper.sh "user question or entire prompt"

PROMPT="$1"

# Get RAG context for the query
RAG_CONTEXT=$(python3 "$HOME/.agent-collab/pi-rag-query.py" "$PROMPT" 2>/dev/null)

# Build the enriched prompt
if [ -n "$RAG_CONTEXT" ]; then
    FULL_PROMPT="You have the following context from project files:

${RAG_CONTEXT}

User query: ${PROMPT}"
else
    FULL_PROMPT="$PROMPT"
fi

# Call Pi/Gemma E4B
FULL_PROMPT_ESCAPED=$(python3 -c "import json,sys; print(json.dumps(sys.stdin.read()))" <<< "$FULL_PROMPT")

curl -s http://localhost:8095/v1/chat/completions \
  -H "Content-Type: application/json" \
  -d "{
    \"model\": \"gemma4-e4b\",
    \"messages\": [{\"role\":\"user\",\"content\":${FULL_PROMPT_ESCAPED}}],
    \"temperature\": 0.3,
    \"max_tokens\": 2048,
    \"logprobs\": true,
    \"top_logprobs\": 3
  }" 2>/dev/null | python3 "$HOME/.agent-collab/pi-confidence.py" 2>/dev/null
