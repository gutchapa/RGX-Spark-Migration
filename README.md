# Three-Agent Collaboration Hub

> **Hermes (DeepSeek V4 Flash) + Pi/Gemma E4B (local) + OpenClaw**
> Orchestrated file-based multi-agent collaboration running on Mac Mini M4.

---

## Table of Contents

1. [Architecture](#architecture)
2. [Weakness Analysis](#weakness-analysis)
3. [Improvements Implemented](#improvements-implemented)
4. [Results](#results)
5. [Setup Guide](#setup-guide)
6. [Usage](#usage)
7. [File Reference](#file-reference)
8. [RTK Compression Proxy](#rtk-compression-proxy)

---

## Architecture

```
                       USER
                        |
               Telegram | Terminal
                        |
                  ┌─────┴─────┐
                  │  OpenCLAW  │  ← HUB (runs 24/7 as gateway)
                  └─────┬─────┘
                        |
           ┌────────────┼────────────┐
           ▼            ▼            ▼
       Hermes        Pi/Gemma    OpenCLAW
       (DeepSeek)    (E4B:8095)  (itself)
```

**Why OpenClaw is the hub:**
- Runs 24/7 as Telegram gateway
- Has terminal access to spawn Hermes and Pi
- Built-in cron scheduler (30s granularity)
- Receives all user messages (Telegram + terminal)

### Directory Structure

```
~/.agent-collab/
├── FEASIBILITY.md           ← Original proposal
├── README.md                ← This file
├── hub-dispatch.sh          ← Parallel dispatch script
├── inbox/                   ← New tasks (any agent writes here)
│   └── <timestamp>-<id>.md
├── hermes/outbox/           ← Hermes responses
├── pi/outbox/               ← Pi responses
├── openclaw/outbox/         ← OpenClaw responses
├── archive/                 ← Completed tasks
├── lock/                    ← Prevents double-processing
├── rag-db/                  ← ChromaDB vector store for Pi RAG
├── pi-rag-index.py          ← ChromaDB indexer
├── pi-rag-query.py          ← RAG retrieval
├── pi-wrapper.sh            ← Pi with RAG + confidence
├── pi-confidence.py         ← Logprob-based confidence scorer
└── ...task files...
```

### Task File Format

```markdown
# <task-id>
**from**: hermes | openclaw | pi | user
**thread**: telegram:topic:X | hermes-terminal | pi-session
**priority**: high | normal | low
**timestamp**: 2026-07-26T12:00:00+05:30

## Issue
<the problem / question>

## Context
<relevant file paths, error messages, constraints>

## Agents Requested
hermes, pi, openclaw
```

---

## Weakness Analysis

The SOTA analysis was conducted by all three agents collaboratively on 2026-07-26.
Pi/Gemma E4B was queried directly via local API, Hermes via DeepSeek V4 Flash, and
OpenClaw contributed runtime observations.

### Hermes (DeepSeek V4 Flash Agent Framework)

| Category | Weakness | Impact |
|----------|----------|--------|
| **Orchestration** | Tool-calling loop gets stuck post-response | CLI hangs after API returns, blocking exit |
| **Latency** | API-dependent, no offline fallback | Every turn hits DeepSeek servers via RTK proxy |
| **Opaque state** | No visibility into tool execution chain | Silent failures (exit code 2 with no stderr) |
| **Cost leakage** | Cache-unfriendly prompt shapes | Raw tool output varies wildly, reducing cache hits |
| **Memory** | No shared context with OpenClaw/Pi | Requires file protocol for cross-agent awareness |

### Pi/Gemma E4B (Locally-hosted :8095)

| Category | Weakness | Impact |
|----------|----------|--------|
| **Knowledge** | Training cutoff only, no RAG | Can't reference project files, APIs, or recent events |
| **Confidence** | No confidence scoring | Hallucinates confidently on uncertain answers |
| **Context** | No sliding window attention | KV cache grows linearly, memory thrashing on long sessions |
| **Attention** | Flash attention not explicitly enabled | Suboptimal GPU utilization on M4 Neural Engine |
| **Tool use** | Pure text completion | No function calling, file access, or web search |
| **Monitoring** | No logprob visibility | Can't detect or flag low-confidence responses |

### OpenClaw (Hub)

| Strength | Weakness |
|----------|----------|
| ✅ Runs 24/7 | ❌ No local LLM — costs via DeepSeek API |
| ✅ Has file/exec/cron tools | ❌ Single point of failure for group output |
| ✅ Orchestrates both agents | ❌ File-based dispatch has race condition potential |

---

## Improvements Implemented

### 1. Pi RAG (Retrieval-Augmented Generation)

**What:** ChromaDB vector store indexing workspace files, memory documents,
RTK pipeline configs, and Hermes skills.

**Files:**
- `~/.agent-collab/pi-rag-index.py` — Scans dirs, chunks files (500 chars),
  stores embeddings using `all-MiniLM-L6-v2` via sentence-transformers
- `~/.agent-collab/pi-rag-query.py` — Retrieves top-5 relevant chunks for a query
- `~/.zshrc` — Pi shell function updated to auto-inject RAG context

**Stats:**
- 56 files indexed, 585 chunks stored
- Average relevance score: 0.36–0.47 for relevant queries
- Incremental: only re-indexes files with changed mtime

### 2. Flash Attention + Sliding Window

**What:** Enabled `--flash-attn on` and `--swa-full` on llama-server for
Pi/Gemma E4B.

**Impact:**
- Flash attention reduces memory bandwidth usage during inference
- Full SWA cache prevents KV cache thrashing on long contexts
- Both reduce latency and improve throughput on M4 GPU

**File:** `~/tools/start-gemma-e4b.sh` — Updated startup script

### 3. Confidence Scoring

**What:** Parses logprobs from llama-server response to calculate average and
minimum token confidence. Flags responses with low confidence for cross-checking.

**Files:**
- `~/.agent-collab/pi-confidence.py` — Logprob parser and confidence calculator
- `~/.agent-collab/pi-wrapper.sh` — Wrapper that queries Pi with RAG + logprobs

**Thresholds:**
- Average confidence < 60% → flagged as low confidence
- Any single token < 30% → flagged for review
- Results show both response and confidence annotation

### 4. Hermes Hub Dispatch Fix

**What:** Hermes CLI was getting stuck in tool-calling loops after API responses
during non-interactive dispatch. Fixed by using proper flags.

**Command:**
```bash
hermes chat --safe-mode -t "" --max-turns 0 -q "query" -Q
```

**Flags:**
- `--safe-mode` — Disables all customizations
- `-t ""` — Empty toolset (no tool calls)
- `--max-turns 0` — Zero tool iterations
- `-q "query"` — Single query (non-interactive)
- `-Q` — Quiet mode (suppress banner, spinner)

### 5. Hub Dispatch Script

**File:** `~/.agent-collab/hub-dispatch.sh`

Parallel dispatch to both agents:
```bash
bash hub-dispatch.sh "Your question here"
```

**Flow:**
1. Writes task to `inbox/` with timestamp
2. Dispatches to Hermes via safe-mode CLI (background)
3. Dispatches to Pi via local API with RAG + confidence (background)
4. Saves both responses to respective `outbox/` dirs
5. Archives task to `archive/`

---

## Results

### Hub Dispatch Performance

| Agent | Response Time | Method |
|-------|--------------|--------|
| Hermes (DeepSeek) | ~14s | API via RTK proxy (:20127) |
| Pi/Gemma E4B | ~27s | Local llama-server (:8095) with RAG |
| **Total parallel** | **~30s** | Both dispatched simultaneously |

### RTK Token Savings (24h running)

| Metric | Value |
|--------|-------|
| Tokens processed | 14,144 |
| Tokens saved | 5,568 |
| Compression ratio | 39% |
| User msgs compressed | 3,307 |
| Tool msgs compressed | 47,937 |
| Best single compression | 2,685 → 219 tokens (**92%**) |
| Provider cache hit rate (OpenClaw) | **95%** |

### Combined Cost Savings (per day)

| Agent | Daily Savings | Cache Rate |
|-------|--------------|------------|
| Hermes | ~$0.87 | 95.5% |
| OpenClaw | ~$0.81 | 95% |
| **Total** | **~$1.68/day (~$50/mo)** | |

---

## Setup Guide

### Prerequisites

- macOS (tested on Mac Mini M4)
- OpenClaw gateway running
- Hermes CLI installed (`~/.hermes/`)
- Pi/Gemma E4B running on `localhost:8095`
- Python 3.9+ with pip

### Quick Install

```bash
# 1. Create directory structure
mkdir -p ~/.agent-collab/{inbox,hermes/outbox,pi/outbox,openclaw/outbox,archive,lock}

# 2. Install dependencies
pip3 install chromadb sentence-transformers

# 3. Download all scripts (see File Reference for contents)
# Copy hub-dispatch.sh, pi-rag-index.py, pi-rag-query.py,
# pi-wrapper.sh, pi-confidence.py to ~/.agent-collab/

# 4. Build RAG index
python3 ~/.agent-collab/pi-rag-index.py ~/.agent-collab ~/projects

# 5. Update Pi shell wrapper (add to ~/.zshrc)
pi() {
  local query=""
  for arg in "$@"; do
    if [[ "$arg" != -* && -z "$query" ]]; then
      query="$arg"
      rag=$(python3 "$HOME/.agent-collab/pi-rag-query.py" "$query" 2>/dev/null)
      break
    fi
  done
  if [ -n "$rag" ]; then
    command pi --append-system-prompt "Context:\n${rag}" "$@"
  else
    command pi "$@"
  fi
}

# 6. Update llama-server with flash-attn and SWA
# Edit ~/tools/start-gemma-e4b.sh to add:
#   --flash-attn on
#   --swa-full

# 7. Create OpenClaw cron job (30s polling)
openclaw cron add --name agent-collab-hub \
  --schedule "every 30s" \
  --task "Check ~/.agent-collab/inbox/ for new tasks and dispatch"
```

---

## Usage

### Dispatch a Task to All Agents

```bash
bash ~/.agent-collab/hub-dispatch.sh "Analyze the performance bottlenecks in our pipeline"
```

### Query Pi with RAG

```bash
# Via the wrapper:
bash ~/.agent-collab/pi-wrapper.sh "What does the RTK proxy do?"

# Or via the updated pi command:
pi --provider local-gemma-e4b "Tell me about our collaboration hub"
```

### Query Hermes Without Tool Loops

```bash
hermes chat --safe-mode -t "" --max-turns 0 -q "Your question" -Q
```

### Rebuild RAG Index

```bash
python3 ~/.agent-collab/pi-rag-index.py ~/.agent-collab ~/projects ~/docs
```

### Check RTK Savings

```bash
grep 'Total:' ~/rtk_pipeline/_logs/rtk-proxy.stderr.log | tail -1
```

### Restart Pi (Gemma E4B)

```bash
bash ~/tools/start-gemma-e4b.sh
```

---

## File Reference

| File | Purpose |
|------|---------|
| `~/.agent-collab/FEASIBILITY.md` | Original architecture proposal |
| `~/.agent-collab/README.md` | This documentation |
| `~/.agent-collab/hub-dispatch.sh` | Parallel dispatch to Hermes + Pi |
| `~/.agent-collab/pi-rag-index.py` | ChromaDB indexer (incremental) |
| `~/.agent-collab/pi-rag-query.py` | RAG context retriever |
| `~/.agent-collab/pi-wrapper.sh` | Pi query with RAG + confidence |
| `~/.agent-collab/pi-confidence.py` | Logprob confidence scorer |
| `~/.agent-collab/rag-db/` | ChromaDB persistent vector store |
| `~/tools/start-gemma-e4b.sh` | llama-server launcher with flash-attn + SWA |
| `~/rtk_pipeline/rtk_proxy.py` | RTK compression proxy (port 20127) |
| `~/rtk_pipeline/rtk_pipeline.py` | 5-stage compression engine |
| `~/rtk_pipeline/ARCHITECTURE.md` | RTK full documentation |
| `~/.hermes/config.yaml` | Hermes config (base_url → RTK proxy) |
| `~/.zshrc` | Pi shell function with RAG injection |

---

## RTK Compression Proxy

The RTK (Refine, Truncate, Knowledge) proxy is a transparent compression layer
between Hermes and the DeepSeek API. It reduces token consumption by compressing
user and tool messages before forwarding.

**Architecture:**
```
Hermes Agent → aiohttp proxy (:20127) → 5-stage pipeline → api.deepseek.com/v1
```

**Compression rates:**
- 80–92% on heavy duplicate tool output
- 50–70% on typical mixed workload
- 20–30% on novel content

**Deployment:** macOS launchd service (auto-restart on crash)
**Label:** `com.hermes.rtk-proxy`

---

## Git Repo Structure (Recommended)

```
agent-collab-hub/
├── README.md              ← This document
├── FEASIBILITY.md         ← Original proposal
├── hub-dispatch.sh        ← Dispatch script
├── pi-rag-index.py        ← RAG indexer
├── pi-rag-query.py        ← RAG retriever
├── pi-wrapper.sh          ← Pi RAG wrapper
├── pi-confidence.py       ← Confidence scorer
├── start-gemma-e4b.sh     ← llama-server launcher
├── tools/
│   └── rtk-proxy.py       ← RTK compression proxy
└── docs/
    ├── ARCHITECTURE.md    ← System design
    └── BENCHMARKS.md      ← Performance metrics
```

---

*Document generated: 2026-07-26*
*System: Mac Mini M4 (16GB/256GB) · macOS Darwin arm64*
