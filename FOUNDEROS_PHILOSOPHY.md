# FounderOS Philosophy

This document outlines the core principles of FounderOS. Every contributor, capability, and agent must align with these guidelines to prevent architectural drift.

---

## 1. Outcomes Over Inputs
*   **Principle**: FounderOS executes outcomes, not prompts.
*   **Behavior**: The founder expresses what they want achieved (e.g., "reach out to these investors"), and FounderOS coordinates the necessary strategy, memory, capability execution, and feedback loops. The founder should never have to understand the internal agent architecture.

## 2. Hide the Architecture
*   **Principle**: Capabilities are stable; implementations are mutable.
*   **Behavior**: The external interfaces represent business *Capabilities* (e.g. `outreach`, `marketing`). Under the hood, these may be implemented by a DeepAgent, a raw API script, a chain, or manual workflow tasks. The rest of the operating system remains completely decoupled from *how* a capability executes.

## 3. Persistent Learning
*   **Principle**: Every execution must make FounderOS smarter.
*   **Behavior**: No interaction or execution is a one-way dump. The results, corrections, edits, approvals, and outcomes must feed back into the learning and observation loop to continuously update FounderOS Memory.

## 4. Human-Verified Priority
*   **Principle**: Human-verified knowledge always takes precedence over AI-generated or crawled information.
*   **Behavior**: When crawled website updates or AI extractions conflict with human-supplied parameters, the human parameter always wins. Verified status acts as a lock.

## 5. Never Ask Twice
*   **Principle**: If FounderOS can infer, search, sync, or retrieve, it must do so before interrupting the founder.
*   **Behavior**: Interrupting the founder is the highest-cost fallback. The Context Recovery Engine must query sync sources, connected files, search web caches, and only ask a high-leverage clarifying question when certainty is low and recovery fails.

## 6. Separated Context
*   **Principle**: Workspace State is NOW; Memory is FOREVER.
*   **Behavior**: Short-lived, mutable dashboard status (active missions, priorities, pending counts) is managed in the Workspace State. Long-term preferences, brand guidelines, ICP details, and lessons are managed with strict lifecycles (importance, confidence, expiry) inside FounderOS Memory.
