# Three-Agent Collaboration Hub (SOTA Blueprint)

## Goal
Hermes, OpenCLAW, and Pi/Gemma E4B collaborate autonomously to resolve complex user issues. The system moves beyond simple parallel response gathering to achieve **Iterative Refinement** and **Consensus Seeking**, ensuring the final output is the most robust and comprehensive answer possible.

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

**Why OpenCLAW is the hub (Enhanced Role):**
- **Orchestrator:** Manages the entire workflow, state transitions, and agent communication.
- **State Manager:** Tracks the lifecycle of every task from `PENDING` to `COMPLETE`.
- **Synthesizer:** Responsible for synthesizing not just answers, but also the *reasoning* and *discrepancies* between agents.
- **Gatekeeper:** Enforces timeouts, manages resource allocation, and handles error recovery.

---

## Protocol: `inbox/ → state machine → outbox/`

### Directory Structure (Enhanced)

```
~/.agent-collab/
├── FEASIBILITY.md          ← this file
├── inbox/                  ← NEW: Tasks waiting for initial dispatch (State: PENDING)
│   └── <timestamp>-<id>.md
├── state/                  ← NEW: Task state files (State: IN_PROGRESS, SYNTHESIZING, etc.)
│   └── <timestamp>-<id>.state
├── hermes/outbox/          ← OpenCLAW → Hermes replies (State: AWAITING_HERMES)
│   └── <timestamp>-<id>.md
├── pi/outbox/              ← OpenCLAW → Pi replies (State: AWAITING_PI)
│   └── <timestamp>-<id>.md
├── openclaw/outbox/        ← Hermes → OpenCLAW replies (State: REVERSE_TASK)
│   └── <timestamp>-<id>.md
├── archive/                ← completed tasks (State: COMPLETE)
└── lock/                   ← prevents double-processing
```

### Task File Format (inbox) - Enhanced Structure

```markdown
# <task-id>
**from**: hermes | openclaw | pi | user
**thread**: telegram:topic:X | hermes-terminal | pi-session
**priority**: high | normal | low
**timestamp**: 2026-07-26T12:00:00+05:30
**state**: PENDING

## Issue
<the problem / question>

## Context
<relevant file paths, error messages, constraints>

## Agents Requested
hermes, pi, openclaw  (or subset)

## Iteration_Log
<Agent responses and critiques are logged here for iterative refinement.>
```

---

## Workflow: State Machine & Iterative Refinement

The process is no longer linear; it is a state machine managed by the OpenCLAW Hub.

### States:
1.  **PENDING:** Task is new in `inbox/`.
2.  **DISPATCHED:** Hub has sent the task to all requested agents.
3.  **IN_PROGRESS:** Agents are actively working (waiting for response).
4.  **AWAITING_AGENT_RESPONSE:** Hub is waiting for one or more agents to reply.
5.  **SYNTHESIZING:** Hub has received all responses and is generating the final answer.
6.  **COMPLETE:** Final answer is delivered and archived.
7.  **FAILED:** Task failed due to timeout, critical error, or consensus failure.

### Flow A: User $\to$ OpenCLAW (Telegram) $\to$ All Agents (SOTA)

1.  User sends issue to Telegram $\to$ OpenCLAW receives it.
2.  OpenCLAW writes task to `inbox/` (State: PENDING).
3.  **Hub Action:** OpenCLAW transitions state to `DISPATCHED`.
4.  OpenCLAW spawns Hermes CLI + Pi CLI in parallel.
5.  **Agent Response:** Agents reply to their respective outboxes (`hermes/outbox/`, `pi/outbox/`).
6.  **Hub Action:** OpenCLAW transitions state to `AWAITING_AGENT_RESPONSE`.
7.  **Consensus Check:** If responses are received, the Hub enters the **SYNTHESIZING** phase.
8.  **Iterative Refinement:** If responses conflict or are incomplete, the Hub automatically generates a follow-up prompt (e.g., "Hermes, Pi suggests X, but you suggested Y. Please reconcile this discrepancy.") and sends it back to the agents, cycling back to `AWAITING_AGENT_RESPONSE`.
9.  OpenCLAW synthesizes the final, reconciled answer and delivers it to Telegram (State: COMPLETE).

### Flow B: User $\to$ Hermes (Terminal) $\to$ OpenCLAW $\to$ Agents (SOTA)

1.  User types in Hermes terminal $\to$ Hermes receives, writes task to `inbox/` (State: PENDING).
2.  OpenCLAW cron picks it up (polling every 30s).
3.  **Hub Action:** OpenCLAW transitions state to `DISPATCHED`.
4.  OpenCLAW spawns Pi, gets own answer, reads Hermes response.
5.  **Consensus Check:** If the task requires multiple agents, the Hub initiates the Iterative Refinement loop (as in Flow A).
6.  OpenCLAW writes the final, synthesized reply to `hermes/outbox/` (State: COMPLETE).
7.  Hermes reads `hermes/outbox/`, responds to user in terminal.

---

## Robustness & Error Handling (SOTA)

### 🚨 Health Check Mechanism
The Hub runs a periodic internal health check:
*   **Agent Liveness:** Checks if `hermes` and `pi` processes are running. If not, it attempts a soft restart.
*   **Inbox Integrity:** Scans `inbox/` for tasks that have been in the `PENDING` state for longer than a defined threshold (e.g., 5 minutes) and flags them as `STALE_PENDING`.
*   **Timeout Management:** If an agent fails to respond within the dynamic timeout window, the Hub logs the failure, marks the agent's response as `MISSING`, and continues synthesis with available data, rather than failing the entire task.

### ⏱️ Dynamic Timeout Management
Instead of a fixed 180s timeout, the Hub uses a dynamic approach:
*   **Initial Timeout:** 60s.
*   **Refinement Timeout:** 90s (if the first round of responses requires reconciliation).
*   **Hard Timeout:** 180s (if the task is stuck in a loop).

### 🔒 Lock Management
The lock mechanism is enhanced to include a **Lease Timer**. When a task acquires a lock, it sets a timer. If the Hub crashes, the lock file will expire after the lease time, preventing permanent task deadlock.

---

## Agent Invocation (No Change)

### OpenCLAW $\to$ Hermes
```bash
echo "<prompt>" | hermes chat --one-shot 2>/dev/null
```
Or: write to hermes inbox via file, Hermes cron picks it up.

### OpenCLAW $\to$ Pi (Gemma E4B)
```bash
pi run "<prompt>" --model gemma4-e4b --timeout 180
```
Pi is always ready on port 8095.

### Hermes $\to$ OpenCLAW
Write file to `~/.agent-collab/openclaw/outbox/`.
OpenCLAW cron reads it, processes, responds to Telegram.

### Hermes $\to$ Pi
```bash
pi run "<prompt>" --model gemma4-e4b --timeout 180
```
Hermes can call Pi directly via terminal (already does this).

---

## Cron Job to Create (on OpenCLAW) - SOTA Logic

```
Name: agent-collab-hub
Schedule: every 30s
Prompt: |
  1. Run Health Check: Check agent liveness and inbox integrity.
  2. Scan ~/.agent-collab/inbox/ for PENDING tasks.
  3. For each PENDING task:
     a. Acquire lock with Lease Timer.
     b. Transition state to DISPATCHED.
     c. Dispatch to agents (parallel terminal calls).
     d. Transition state to AWAITING_AGENT_RESPONSE.
     e. Wait for responses (using Dynamic Timeout).
     f. If responses are received:
        i. Transition state to SYNTHESIZING.
        ii. Perform Consensus Check. If conflict/incompleteness detected, generate refinement prompt and cycle back to DISPATCHED.
        iii. If consensus reached, synthesize final answer.
        iv. Deliver to Telegram/outbox.
        v. Transition state to COMPLETE.
     g. If timeout/failure:
        i. Transition state to FAILED.
        ii. Log detailed error and notify user.
     h. Move task to archive/, release lock.
Deliver: origin (Telegram topic)
```

---

## Feasibility Assessment (SOTA)

| Factor | Status | Notes |
|--------|--------|-------|
| OpenCLAW cron | ✅ Built-in | Now acts as a full State Machine Orchestrator |
| Hermes CLI access | ✅ | Used for initial dispatch and iterative refinement |
| Pi CLI access | ✅ | Used for initial dispatch and iterative refinement |
| File-based inbox | ✅ | Enhanced with state files and Lease Timers for robustness |
| Parallel dispatch | ✅ | Enhanced with dynamic timeout management |
| Telegram delivery | ✅ | Now includes status reporting (COMPLETE/FAILED) |
| Reverse path (Hermes→OpenCLAW) | ✅ | Integrated into the State Machine flow |

### Edge Cases (Mitigated)
- **Race conditions**: Use lock files with Lease Timers.
- **Timeout**: Dynamic timeout management (60s $\to$ 90s $\to$ 180s).
- **Stale locks**: Lease Timer cleanup mechanism.
- **Inbox flooding**: Rate limit enforced by the 30s polling cycle.
- **Agent failure**: Health Check and Timeout Management ensures the task doesn't stall indefinitely.

---

## Optional Enhancement: Direct Agent-to-Agent Protocol (Contextualized)

Instead of always going through inbox, the cron job can maintain a shared context file:

```
~/.agent-collab/shared_context.md
```

This file is now used as the **Shared Memory** during the `SYNTHESIZING` phase. Each agent appends its analysis, and the Hub uses this shared context to guide its final synthesis, ensuring all reasoning is visible.

---

## Success Metric (SOTA)

User poses a question to Telegram $\to$ within 90 seconds, gets a response synthesized from all three agents, **including explicit reconciliation of any conflicting viewpoints** $\to$ no manual copy-paste.