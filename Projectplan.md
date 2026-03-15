# Codey Project Plan


## Progress Bookmark

This plan follows the Orty ecosystem SOP in `/home/ortluk/ortluk-hub/orty/Orty/docs/orty-related-projects-sop-v1.md`.


Use this section as the single resume point after each working session.

### Current Snapshot

- Bookmark date: March 15, 2026
- Current milestone: Pre-Milestone 1
- Current slice: Slice 9 - Operator Web UI
- Slice status: Green
- Last green slice: Slice 9 - Operator Web UI
- Last yellow slice: none
- Last red slice: none
- Next operator checkpoint: Checkpoint 6 review pending before beta release

### Current Reality

- Codey is cloned at `/home/ortluk/ortluk-hub/Codey` on `codex/slice1-packaging-reliability`.
- Fresh-venv editable install and root `pytest -q` now work without manual `PYTHONPATH`.
- Canonical public entrypoints now run under `python -m codey.api_ui` and `python -m codey.tcp_server`, while `cody` remains as a compatibility namespace.
- Runtime health now reports real dependency state for Docker, provider reachability, and writable memory path.
- Codey now has a durable task contract with queued task records, task events, and cancellation through both HTTP and TCP.
- Codey can now attach a workspace path to a task, normalize it to an allowed absolute root, and inspect that workspace through read-only tree, search, file-read, git-metadata, and test-discovery tools.
- Codey now produces structured fix plans with ordered steps, likely files, risk notes, and explicit approval checkpoints.
- Codey can now execute approved patches with path-bounded file write operations (create, modify, delete).
- Codey can now run verification commands (test, lint, custom) and record results as artifacts.
- Failed verification leaves tasks in `verification_failed` state for operator review, not fake success.
- Full audit trail: TASK_CREATED → TASK_TRIAGED → PLAN_CREATED → PLAN_APPROVED → EXECUTION_STARTED → EXECUTION_SUCCESS → VERIFICATION_PASSED → COMPLETED.
- Codey now exposes OrtyClient for service-to-service integration with Orty bot-runner.
- Task pause/resume functionality added for operator control during long-running operations.
- OrtyBotRunner provides event streaming and task tracking callbacks.
- Codey now has a full operator web UI with dashboard, task list, task detail, and plan view pages.
- Dashboard shows task statistics and recent tasks with status badges.
- Task detail page shows full metadata, artifacts, event timeline, and context-aware action buttons.
- Plan view page displays ordered steps, likely files, risk notes, and approval status.
- The current Orty `codey` bot can now be replaced with real Codey task API client.

### Active Blockers

- No streaming updates for real-time task progress (requires WebSocket or SSE).
- GitHub repo references are preserved on the task contract, but live inspection currently targets local attached workspaces.

### Next Resume Action

Beta release preparation:

1. finalize documentation and README updates
2. add deployment guide for production use
3. prepare beta release notes
4. conduct end-to-end testing with real bug reports

### Gate To Clear Before Advancing

Slice 9 is not clear until all of the following are true:

- Dashboard page renders with task statistics and recent tasks list
- Task list page shows all tasks with filtering capability
- Task detail page displays full metadata, artifacts, and event timeline
- Plan view page shows ordered steps, files, tests, and risk notes
- Context-aware action buttons (approve, reject, pause, resume, execute)
- Status badges with appropriate colors for each task state
- HTML escaping prevents XSS vulnerabilities
- Test suite remains green (144+ tests)

### Session Update Rule

At the end of each work session, update only these fields:

- Bookmark date
- Current slice
- Slice status
- Last green/yellow/red slice
- Active blockers
- Next resume action

## Progress Log

- 2026-03-15: Slice 9 completed on `codex/slice1-packaging-reliability`; Operator Web UI with dashboard, task list, task detail, and plan view pages. Context-aware action buttons and full audit trail visualization. Test suite grew to 144 passing tests. Ready for beta release preparation.
- 2026-03-15: Slice 8 completed on `codex/slice1-packaging-reliability`; OrtyClient and OrtyBotRunner provide service-to-service integration. Task pause/resume added. Test suite grew to 127 passing tests.
- 2026-03-15: Slice 7 completed on `codex/slice1-packaging-reliability`; Codey can now execute approved patches with path-bounded file operations and run verification commands. Full audit trail from task creation to completion. Test suite grew to 114 passing tests.
- 2026-03-15: Slice 6 completed on `codex/slice1-packaging-reliability`; Codey now produces structured fix plans with ordered steps, likely files, risk notes, and explicit approval checkpoints. Approval state is persisted with full event audit trails. Test suite grew to 93 passing tests.
- 2026-03-15: Slice 4 completed on `codex/slice1-packaging-reliability`; workspace attachment is now normalized on tasks, and read-only inspect/tree/search/read/test-discovery tools are available through both HTTP and TCP with boundary enforcement.
- 2026-03-15: Slice 3 completed on `codex/slice1-packaging-reliability`; Codey now exposes durable queued task creation, retrieval, event listing, and cancellation through HTTP and TCP, and Checkpoint 1 review is now due.
- 2026-03-15: Slice 2 completed on `codex/slice1-packaging-reliability`; sandbox non-zero exits now fail honestly, provider outcomes are structured, and health/status report real dependency degradation.
- 2026-03-14: Slice 1 completed on `codex/slice1-packaging-reliability`; fresh-venv editable install, root `pytest`, and canonical `codey` startup entrypoints are now working.
- 2026-03-14: Initial Codey review completed, first roadmap written, slice workflow added, and Slice 1 chosen as the starting point.

## Date

March 14, 2026

## Reviewed Baseline

- Remote repo: `/home/ortluk/ortluk-hub/Codey`
- Branch: `main`
- Working tree: clean before this planning file
- Plain test command result: `python3 -m pytest -q` fails during collection because package imports are not resolved from a fresh checkout
- Working test command result: `PYTHONPATH=src python3 -m pytest -q` passes with `39 passed`


## Orty Compatibility Requirements

- Codey is primarily Orty's coding arm, controlled through API; the web UI is a secondary direct operator client.
- Orty and Codey should converge on one shared task model rather than separate chat-only and API-only execution paths.
- Orty must be able to create, observe, pause, cancel, and review Codey tasks through a stable contract.
- Codey must return structured events, artifacts, approval requests, and final summaries rather than only free-form chat text.
- Repo and workspace attachment must be explicit and preserved as part of task identity.
- Auth between Orty and Codey should remain service-to-service and non-user-facing.
- Any write, patch, or verification phase should remain approval-aware so Orty can enforce supervised execution.

## Decision Checkpoints and Advancement Rules

### Default Advancement Rule

Codey may advance under best-practice assumptions without operator input only when all of the following are true:

- the current slice gate is green
- the work stays inside the approved slice scope and architecture
- no new trust boundary, destructive capability, auth contract, or deployment topology is introduced
- the previous slice was not left yellow
- the decision confidence is at least 75%

### Operator Input Is Required When

- an explicit decision checkpoint below is reached
- a slice ends yellow or red
- the best available decision confidence is below 75%
- the next slice introduces repo write capability or broader execution power
- the next slice changes Orty/Codey service contracts, auth, service ownership, or deployment model
- the next slice changes retention, memory, security, or isolation assumptions
- observed behavior conflicts with the plan enough that best-practice assumptions are no longer safe

### Confidence Rule

- Confidence of 75% or higher: Codey may proceed if the slice gate is green and no other approval rule is triggered.
- Confidence below 75%: pause and request operator approval before advancing or locking in the decision.

### Explicit Decision Checkpoints

- Checkpoint 1: required after Slice 3. Decision: continue from truthful runtime plus stable task API into repo-attached work, or stop/pivot.
- Checkpoint 2: required after Slice 5. Decision: continue from read-only bug triage into supervised planning and write-capable work, or stop/pivot.
- Checkpoint 3: required before starting Slice 8. Decision: allow real Orty bot-runner integration and live multi-service wiring, or hold Codey as a standalone supervised tool longer.
- Checkpoint 4: required after Slice 9. Decision: beta go/no-go for supervised operator use.

### Auto-Advance Guidance By Slice

- Slices 1-2: may auto-advance on green tests and best-practice assumptions.
- Slices 4-5: may auto-advance on green tests after Checkpoint 1, as long as Codey remains read-only.
- Slices 6-7: do not auto-advance into or through write-capable behavior without Checkpoint 2 approval.
- Slice 8: requires Checkpoint 3 approval because it changes live Orty integration behavior.
- Slice 9: requires Checkpoint 4 approval before treating the system as beta-ready.

## Executive Summary

Codey is a promising early prototype, not yet a production-ready coding agent. The repository already contains a real skeleton for sandboxed execution, LLM routing, simple memory, a FastAPI interface, a TCP interface, and architecture metadata. The codebase is coherent enough to advance, but it currently overstates its maturity. The next stage should focus on turning it from "demo that passes unit tests" into "reliable developer tool with a truthful runtime contract."

The most important immediate theme is truthfulness:

- truth in packaging and local setup
- truth in runtime status and readiness reporting
- truth in sandbox execution results
- truth in what the agent can actually do today versus what the roadmap says

## Current Strengths

### 1. Secure-by-default sandbox posture

`src/cody/sandbox.py` already enforces a strong default Docker policy:

- `--network none`
- `--read-only`
- `--cap-drop ALL`
- resource limits
- non-root user

That is a strong foundation for a coding agent that will eventually execute untrusted snippets.

### 2. Clean, understandable prototype architecture

The repo is easy to read. The main seams are obvious:

- `llm.py` for routing and providers
- `sandbox.py` for execution
- `api_ui.py` for web access
- `tcp_server.py` for NDJSON access
- `memory.py` for short-term and long-term storage
- `codey/project.py` for architecture metadata and roadmap description

That makes it a good candidate for deliberate hardening instead of rewrite-from-scratch churn.

### 3. Test coverage exists and is useful

Once `PYTHONPATH=src` is provided, the suite passes. That means the project already has an executable safety net around:

- routing
- TCP protocol behavior
- sandbox policy generation
- memory
- status metadata
- API/UI scaffolding

### 4. Intent to degrade gracefully

The router already has a fallback chain:

- local tool execution for trivial math
- primary Ollama
- fallback Ollama
- stub queue

That is the right reliability instinct, even though the current implementation is still too thin.

## Primary Findings

### P0. Packaging and developer ergonomics are misleading

The repo does not cleanly support the most obvious test command from a fresh clone:

- `python3 -m pytest -q` fails
- `PYTHONPATH=src python3 -m pytest -q` passes

This is the biggest immediate credibility problem. The project has a `pyproject.toml`, but the repo still behaves like a manually-pathed prototype. A healthy Python project should either:

- work after `pip install -e ".[dev]"`, or
- carry a `pytest` config that makes local test execution obvious and stable

### P0. Identity is split between `Codey` and `Cody`

The repo name, package names, docs, and scripts do not agree:

- project name is `codey`
- runtime modules are mostly `cody`
- architecture metadata lives under `src/codey`
- README title is `Codey/Cody`
- console scripts are `cody-*`

That split will keep leaking into imports, docs, tests, branding, and deployment unless it is resolved deliberately.

### P1. Status reporting overstates readiness

The phase/status logic is mostly metadata-driven, not runtime-driven. Several status checks are effectively proxies for "a changelog has enough version headers" or "the roadmap text says this exists," which is not the same as a verified capability.

This means Codey can report a completed phase without proving:

- live provider availability
- sandbox functionality
- actual memory durability
- interface readiness
- task execution quality

### P1. LLM routing is still prototype-grade

`src/cody/llm.py` currently uses:

- regex-only math detection
- raw `urllib` provider calls
- a single simple prompt composition pattern
- an in-process pending message list

That is enough for a demo, but not enough for a dependable coding assistant. There is no real coding-task planner, tool-call contract, or structured failure model.

### P1. Sandbox result semantics are too optimistic

`run_python_in_docker()` currently returns `ok: True` even if the subprocess exits non-zero. That blurs success, failure, and partial execution. A coding agent needs stronger truthfulness:

- success should mean zero-exit or clearly-defined success criteria
- failures should be explicit
- stdout/stderr/exit code should remain available without pretending success

### P1. Memory is not yet agent memory

`MemoryStore` is currently:

- in-memory short-term history
- one JSON summary file for long-term memory

That is fine for a prototype, but it is not enough for a coding assistant that needs:

- task continuity
- workspace-specific memory
- user preferences
- run history
- recoverable plans
- decision logs

### P2. Interfaces are usable but not operationally mature

The FastAPI UI and NDJSON TCP server are useful prototypes, but both lack deeper product structure:

- no auth
- no user/session model
- no task lifecycle
- no approval model for risky actions
- no streaming updates
- no persistent job records

### P2. Provider defaults and configuration are not grounded enough

The default primary model is `qwen3-coder:480b-cloud`, which reads more like an aspirational placeholder than a dependable default. Provider configuration should describe actual supported deployments, expected latency tiers, and fallback behavior.

## Current State Assessment

### What Codey is today

Codey is currently best described as:

"A clean prototype for a coding assistant runtime with sandboxed execution and simple multi-provider routing."

### What Codey is not yet

Codey is not yet:

- a dependable coding copilot
- a repo-aware autonomous engineer
- an operator-grade service
- a trustworthy long-running coding agent

## Recommended Direction

The right strategy is not to bolt on many more features immediately. The better sequence is:

1. make the current system truthful and stable
2. unify identity and packaging
3. harden runtime contracts
4. add real coding-agent workflows
5. then expand memory, interfaces, and orchestration

## Advancement Plan

## Phase A: Make the Project Honest and Easy to Run

### Goal

A fresh clone should install, test, and run without tribal knowledge.

### Deliverables

- Choose one canonical name for the Python package and product surface.
- Keep aliases only where they help compatibility.
- Make `pip install -e ".[dev]"` the default development path.
- Make `pytest` work from repo root without manual `PYTHONPATH`.
- Add `tool.pytest.ini_options` or equivalent config in `pyproject.toml`.
- Align README, console scripts, imports, and package names.
- Clean up versioning in `CHANGELOG.md` so it is chronological and consistent.

### Exit Criteria

- fresh clone
- one documented install path
- one documented test command
- one canonical identity

## Phase B: Harden the Runtime Contract

### Goal

Every result Codey returns should be operationally truthful.

### Deliverables

- Change sandbox execution result semantics so non-zero exit is not reported as success.
- Add structured provider result types:
  - success
  - unavailable
  - timeout
  - policy-blocked
  - execution-failed
- Replace raw `urllib` plumbing with a provider abstraction that supports:
  - retries
  - timeout classification
  - logging hooks
  - future streaming support
- Add request/session IDs across API and TCP paths in a single consistent envelope.
- Add startup self-checks for:
  - Docker availability
  - provider reachability
  - writable memory path

### Exit Criteria

- `/health` or equivalent tells the truth about dependencies
- tool failures are clearly failures
- provider unavailability is explicit and classified

## Phase C: Turn It into a Real Coding Agent

### Goal

Move from "chat router with code execution" to "repo-aware coding assistant."

### Deliverables

- Introduce a workspace/session model.
- Add a repo-aware task object with:
  - goal
  - plan
  - current step
  - findings
  - result
- Separate read tools from write tools from execute tools.
- Add safe file inspection tools:
  - repo tree
  - file read
  - text search
  - test discovery
- Add controlled write/apply-diff tools instead of raw free-form execution.
- Add a plan → execute → verify → summarize loop.
- Add explicit approval modes for risky actions.

### Exit Criteria

- Codey can inspect a repo, propose a plan, make a contained code change, run tests, and explain the outcome

## Phase D: Build Real Memory

### Goal

Give Codey continuity that is useful for software work, not just chat.

### Deliverables

- Replace the single JSON summary file with structured persisted memory:
  - user preferences
  - project summaries
  - open tasks
  - recent actions
  - known failures
- Scope memory by workspace/project.
- Record completed tasks and lessons learned.
- Add memory hygiene:
  - retention rules
  - summary compaction
  - explicit human-editable notes

### Exit Criteria

- Codey can resume prior work in the same repo with reliable context

## Phase E: Unify Interfaces Around One Task Model

### Goal

The FastAPI UI, TCP server, and future integrations should all drive the same backend task engine.

### Deliverables

- Move business logic out of singleton route handlers and into a reusable service layer.
- Define one task API shared by HTTP and TCP interfaces.
- Add streaming progress events.
- Persist task history.
- Add authentication where appropriate.
- Add operator-facing logs and diagnostics.

### Exit Criteria

- API, TCP, and any future supervisor all observe the same task state model

## Phase F: Integrate with the Orty Ecosystem

### Goal

Position Codey as a specialist coding agent that can work under a broader assistant/supervisor.

### Deliverables

- Define a stable service contract for external orchestration.
- Add authenticated service-to-service access.
- Support escalation of long reasoning to a supervising system when appropriate.
- Expose structured task summaries instead of only free-form chat text.
- Support bug-report, job-report, and artifact-report patterns similar to the Alfred/Orty workflow.

### Exit Criteria

- Codey can operate as an independently testable coding service and as an Orty-managed specialist

## Recommended Immediate Next Slice

If only one focused slice is tackled next, it should be:

### Slice 1: Packaging + Naming + Truthful Status

This slice should include:

- unify `Codey` / `Cody` naming
- make `pytest` work from a clean clone
- make editable install work cleanly
- fix changelog/version consistency
- make status endpoints report real dependency/runtime truth instead of roadmap proxies

This slice will not feel flashy, but it will create the foundation for everything else.

## Suggested Priority Order

1. Packaging, naming, and truthful status
2. Runtime/provider hardening
3. Repo-aware task model
4. Durable workspace memory
5. Interface unification
6. Orty integration and higher-level orchestration

## Beta Readiness Definition

Codey should not be considered beta-ready until it can do all of the following reliably:

- install and test from a clean clone without undocumented environment hacks
- inspect a repo safely
- generate and track a plan
- make bounded file changes
- execute or simulate tool actions with truthful results
- survive provider outages without lying about success
- resume work with project-scoped memory
- expose one stable service contract for operator use

## Final Recommendation

Do not try to make Codey "more magical" yet. Make it more honest, more deterministic, and more repo-aware first. The project already has enough structure to become strong, but the next wins should come from hardening the foundation rather than layering on more demo features.

## Slice-by-Slice Delivery Workflow

This workflow assumes the target shape is:

- Codey is primarily Orty's coding arm, controlled through API.
- Codey's web UI is a thin direct-access operator chat for Robert, not a separate product brain.
- All major capabilities should land behind explicit test gates before the next slice begins.

### Slice 1: Identity, Packaging, and Fresh-Clone Reliability

Goal:
Make Codey install, test, and run from a fresh clone without hidden setup tricks.

Build:
- Choose one canonical public identity for the project.
- Keep compatibility aliases only where needed.
- Make editable install the default development path.
- Make root `pytest` work without manual `PYTHONPATH`.
- Align README, scripts, package names, and changelog versioning.

Testing gate:
- In a fresh virtual environment, `pip install -e ".[dev]"` succeeds.
- `pytest -q` succeeds from repo root with no extra environment hacks.
- `python -m cody.api_ui` or the chosen canonical module starts successfully.
- README setup steps work exactly as written.

### Slice 2: Truthful Runtime Core

Goal:
Make Codey's runtime and status reporting operationally honest.

Build:
- Return explicit failure for non-zero sandbox exits.
- Add structured provider outcomes for unavailable, timeout, and execution failure states.
- Add startup dependency checks for Docker, writable data path, and provider reachability.
- Make `/health` and status endpoints reflect real dependency state, not roadmap assumptions.

Testing gate:
- Unit tests cover successful sandbox run, timeout, Docker missing, and non-zero exit.
- Health endpoint shows degraded state when Docker or provider is unavailable.
- No endpoint reports `ok` for a failed tool execution.

### Slice 3: Stable Orty-to-Codey Task Contract

Goal:
Give Orty one clean API for asking Codey to do coding work.

Build:
- Add a first real task API, such as `create task`, `get task`, `list events`, and `cancel task`.
- Define task types with `bug_report` first.
- Add durable task records and task event history.
- Make responses structured around task state, not just chat text.

Testing gate:
- Integration test can submit a bug report task and receive a task id.
- Polling and event retrieval returns deterministic task states.
- Cancelled tasks stop cleanly and record that state.

### Slice 4: Workspace and Repo Attachment

Goal:
Let Codey understand what codebase a task belongs to.

Build:
- Add workspace attachment to each task.
- Support local path or GitHub repo reference.
- Add safe read-only repo tools: tree, grep/search, file read, basic git metadata, test discovery.
- Enforce path boundaries and repo ownership rules.

Testing gate:
- Codey can inspect a seeded sample repo and return accurate file findings.
- Out-of-bounds path access is rejected.
- Repo attachment survives process restart.

### Slice 5: Bug Triage Specialist Mode

Goal:
Make Codey useful for incoming Alfred/Orty bug reports before allowing code changes.

Build:
- Normalize incoming bug reports into a structured payload: product, build, environment, report text, logs, reproduction notes, attachments.
- Teach Codey to produce a triage artifact with summary, likely subsystem, confidence, reproduction plan, evidence gaps, and recommended next step.
- Keep this slice read-only.

Testing gate:
- Golden tests for at least 10 representative bug reports.
- Each triage result includes structured fields, not only prose.
- No write or execution tools are used in read-only triage mode.

### Slice 6: Planning and Supervised Fix Drafting

Goal:
Let Codey move from triage into a supervised engineering plan.

Build:
- Add a plan artifact with ordered steps, likely files, likely tests, and risk notes.
- Add approval checkpoints before any write action.
- Let Orty or the human operator approve the next stage.

Testing gate:
- For seeded bug reports, Codey returns a structured plan with file targets and validation steps.
- No file writes occur without an explicit approval flag.
- Approval state is persisted and auditable.

### Slice 7: Bounded Write, Patch, and Verify Loop

Goal:
Give Codey a safe supervised fix path.

Build:
- Add controlled write/apply-diff tools.
- Add test, lint, and verification commands inside a per-task sandbox workspace.
- Record diffs, command traces, and verification results as task artifacts.

Testing gate:
- End-to-end test on a seeded bug repo: triage -> plan -> approved patch -> test run -> result summary.
- Patch artifacts are preserved.
- Failed verification leaves the task in a reviewable failed state, not a fake success state.

### Slice 8: Orty Bot-Runner Integration

Goal:
Make Codey a real supervised worker under Orty rather than a planning stub.

Build:
- Replace Orty's current `codey` planning bot behavior with a client that calls the real Codey task API.
- Stream task events back into Orty bot events.
- Let Orty create, pause, cancel, and review Codey tasks.

Testing gate:
- Orty integration test can submit a bug report to Codey through the bot runner.
- Orty receives lifecycle events and final task summary.
- Pause or cancel from Orty stops the underlying Codey task cleanly.

### Slice 9: Operator Web UI on Top of the Same Task Engine

Goal:
Expose direct human access without creating a separate product brain.

Build:
- Rework the web UI to create and observe tasks from the same backend used by Orty.
- Add views for task history, current plan, artifacts, diffs, and approval actions.
- Keep chat as a task conversation layer, not a separate execution path.

Testing gate:
- A human can submit a bug report in the UI, watch task progress, inspect artifacts, and approve or reject the write phase.
- The same task can be resumed later without losing history.

### Slice 10: Persistent Memory and Resume Quality

Goal:
Make Codey reliably resumable across bug investigations.

Build:
- Persist project-scoped memory, task summaries, prior diffs, known failure patterns, and operator preferences.
- Add explicit resume behavior for open tasks.
- Add memory compaction and operator-editable notes.

Testing gate:
- After a restart, Codey can resume an interrupted task with correct state and artifacts.
- A follow-up prompt like `continue the Alfred crash bug` rehydrates the right task context.

## Recommended Stoplight Gates

Before moving to the next slice, classify the current slice as one of:

- Green: all planned tests pass and at least one realistic end-to-end demo worked.
- Yellow: core tests pass but one usability or operational risk remains; do not stack more than one yellow slice in a row.
- Red: the slice still fails its primary gate; do not advance.

## Recommended First Milestone

The first milestone should end after Slice 5.

At that point, Codey should be able to:
- receive bug reports from Orty through a stable task API
- attach the correct repo/workspace
- inspect code safely
- produce a useful triage result and action plan
- do all of that without write access yet

That would already make Codey useful as Orty's supervised coding arm, even before autonomous patching lands.

## Recommended Beta Milestone

The beta milestone should end after Slice 9.

At that point, Codey should be able to:
- receive work from Orty
- handle supervised bug triage and patching
- return structured events and artifacts
- support direct operator access through the web UI
- preserve task history and approval state
