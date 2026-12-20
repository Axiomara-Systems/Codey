# Changelog

## 2026-12-19 (API authentication)
- The HTTP API was open to anything that could reach the port: `/chat`, `/run` and every task endpoint took no credentials. Every route except `/health` and `/login` now needs a token, as `Authorization: Bearer <token>` or, for the browser dashboard, a cookie set by the new `/login` page. The token is `CODEY_API_KEY` or the file `CODEY_API_KEY_FILE` (default `~/.config/codey/api.token`), at least 24 characters. With no usable token the API answers 503 instead of running open; `CODEY_AUTH_DISABLED=true` opts out explicitly. `python -m cody.api_ui` now binds 127.0.0.1 (`CODEY_HOST` to change it) instead of 0.0.0.0. `cody/api_auth.py`.

## 2026-12-19 (test-first agent)
- The patch agent now works test-first on Gradle projects: source edits are refused until a unit test he wrote fails on the unchanged code (`test` tool), and `done` is refused until that test passes with his fix. `no_unit_test <reason>` is the escape hatch for bugs a JVM test cannot show (device, microphone, screen); such fixes are marked `reproduced: waived`. The agent deadline is now 3600 s.

## 2026-12-19 (verification fallback)
- Gradle verification: when the fix's own tests cannot be built on the original code (they use a class the fix introduces), the verdict is no longer stuck at `unproven`. Codey writes a test of the code the fix modified and judges by that (`_prove_with_authored_test`). Found on a real report where the agent's new helper class and its test left the baseline unable to compile.

## 2026-12-19 (step budget, episodic memory)
- The patch agent gets reminders as its step budget runs down, so one that only reads is told to edit or hand back its findings. After every attempt it writes lessons for its future self, stored in `data/episodes.db` (`cody.episodes`) with the outcome and, later, the verification verdict; similar earlier episodes are shown at the start of the next attempt on the same repository. See `docs/PATCH_AGENT.md`.

## 2026-12-18 (project rules)
- The patch agent now sees the repository's own rules: `AGENTS.md`/`CLAUDE.md` in full (capped) plus a list of the project's Markdown documents with required reading marked. Previously Codey read no project documentation. `cody/project_docs.py`.
- `done` is refused until the agent has updated the change log that the project's rules name (`required_changelog`), up to three times, then accepted.

## 2026-12-18 (patch agent)
- New `cody.agent`: bug fixes are written by a tool-using agent loop with a short prompt (the report, plus tools to search the knowledge index, read and edit files, and compile-check) instead of a prompt full of pasted code. `done` is refused until the latest edit compiles. Transcripts are saved in `agent-runs/`. `CODEY_PATCH_AGENT=0` restores the old one-shot generator. See `docs/PATCH_AGENT.md`.
- Gradle verification now compile-checks a fix when no existing test reaches it (a non-compiling fix is `regressed`), then has Codey write a regression test for the bug. Each side runs `CODEY_VERIFY_RUNS` (default 2) times and flaky tests are reported as `flaky_tests` and excluded from the verdict.
- Knowledge index schema v2 adds a `supertypes` table (`supertypes_of`, `implementers`); old indexes rebuild once. The index connection is now thread-safe.
- One-shot generator: files named in the report are tried first, bad paths are repaired, and names the patch uses that exist nowhere in the workspace are rejected.

## 2026-12-18 (gradle verification)
- New `cody.gradle_runner`: fix verification for Gradle projects (Alfred), with the same verdicts as the pytest method. Runs only the unit tests that reach the changed code (changed test files, tests named `<Name>Test`, or tests that mention a name the changed file declares; device tests are never run). "Before" is the fixed clone itself at the base commit plus the fix's own test files, then restored to the fix, which reuses Gradle's incremental build. Results come from the JUnit XML, never console text. Git-ignored `files("...aar")` prerequisites are copied in from a seed root (`CODEY_SEED_ROOTS`, else the source clone's local origin).
- Environment: `CODEY_ANDROID_SDK` (or ANDROID_HOME), `CODEY_JAVA_HOME` (else a JDK 21 under /usr/lib/jvm), Gradle cache in the user's home.
- Checked on real Alfred: a comment-only change returned `no_regression` in 53 s (4 tests before and after, clone restored).

## 2026-12-17 (delivery)
- New `cody.delivery`: the last step of a verified fix. After a `fix` verification returns `verified`, the fix branch is pushed to the project's canonical GitHub repository as a new branch `codey/fix-<task>-<slug>`, with the verification evidence (verdict, fixed tests, changed files) in the commit message, and a pull request is opened with `gh`. Never pushes to an existing project branch, never merges.
- Codey uses his own GitHub token from `CODEY_GITHUB_TOKEN_FILE` (default `~/.config/codey/github-token`), passed to git via an askpass helper and to gh via the environment, never on a command line. `CODEY_DELIVERY_REMOTES` (JSON, by reference-clone name) names the canonical remotes; otherwise the clone's `origin` is used.
- If the push is not possible (no token, no write access, unreachable) the fix is saved as a git bundle in the task's artifacts. The task stays `completed`, with a `delivery` artifact, a `FIX_DELIVERED` / `FIX_DELIVERY_FAILED` event, and a note in `status_reason` (including the PR link, or why no PR was opened).

## 2026-12-17 (knowledge index)
- New `cody.knowledge`: Codey's own repository index, self-contained (SQLite + tree-sitter, no dependency on any other program). One database per repo under `data/knowledge/`: files, symbols (Python, Kotlin, C/C++), import edges with resolution status, and durable notes that survive refreshes. Incremental refresh with stale detection, 1 MB per-file cap, fail-quiet parsing (a missing grammar or a syntax error never breaks a refresh; Kotlin gets a line-scan fallback where the grammar loses declarations). Queries: find/search symbols, symbol at a line (innermost first), imports and importers, blast radius, per-file context.
- Loop job `knowledge_refresh` (`CODEY_LOOP_KNOWLEDGE_SECONDS`, default 900) refreshes every repo in `CODEY_KNOWLEDGE_REPOS="name=/path,..."`.
- API: `GET /knowledge`, `POST /knowledge/{repo}/refresh`, `GET /knowledge/{repo}/symbols|context`, `POST /knowledge/{repo}/notes`.
- Needs `tree-sitter-kotlin` and `tree-sitter-cpp` in the venv.

## 2026-12-17

- Fix verification now judges the fix instead of trusting one command: `command_type: "fix"` runs the project's tests in the untouched source workspace and in the fixed clone and compares them test by test (`src/cody/fix_verification.py`). Verdicts: `verified` (a test that failed before passes now, nothing new fails), `no_regression`, `unproven`, `regressed`, `error`. Only `verified` completes the task; the others leave it `verification_failed` with the verdict as the reason. Only pytest projects can be run; Gradle and npm projects get an `error` verdict that says so. Explicit commands still work as before.
- Codey has a background loop (`src/cody/loop.py`, off unless `CODEY_LOOP_ENABLED=true`, status at `GET /loop/status`): verifies tasks left in `verifying`, records stalled tasks once, and reports old isolated workspaces. It starts no new work and deletes nothing.

## Unreleased

### Added
- Documented the optional MCP client (`docs/MCP_CLIENT.md`): configure any MCP servers, deny-by-default tool lists, tokens from environment variables, and a note on adapting servers that do not speak the full protocol. The client stays isolated from the rest of Codey.

## [0.2.0] - 2026-02-26

### Added
- Implemented **tool execution** with `ToolExecutor` class that runs Python code in the Docker sandbox for direct computation results.
- Added **intent-based routing** that detects simple math expressions (e.g., "What is 2 + 2 * 10?") and executes them locally without using cloud LLM credits.
- Added `extract_code_block()` utility function to parse Python code from markdown responses.
- Added `/run` POST endpoint to FastAPI for direct sandbox code execution.
- Added comprehensive unit tests for tool execution, intent routing, and sandbox functionality.

### Changed
- Increased sandbox timeout from 5s to 30s for complex code execution.
- Increased Ollama client timeout from 5s to 30s for larger model responses.
- Updated intent resolution to use regex pattern matching for reliable math detection instead of relying on tiny LLM classification.

### Fixed
- Fixed `sandbox` import in `api_ui.py` to support the new `/run` endpoint.
- Fixed uvicorn run command to use full module path `cody.api_ui:app`.

## [0.1.10] - 2026-02-26

### Added
- Added environment variable support for Ollama URLs (`CODY_OLLAMA_PRIMARY_URL`, `CODY_OLLAMA_FALLBACK_URL`, `CODY_OLLAMA_INTENT_URL`) to allow configuration without code changes.
- Added `CONTRIBUTING.md` with development setup instructions, code quality guidelines, and contribution workflow.
- Added `pyproject.toml` for proper package installation with `pip install -e ".[dev]"`.
- Added `__init__.py` to tests directory for reliable test discovery.
- Added type hints and docstrings to `sandbox.py` and `status.py`.

### Changed
- Changed default Ollama URL from hardcoded IP to `http://127.0.0.1:11434` (configurable via environment).
- Updated `requirements.txt` to include development dependencies (pytest, mypy, ruff).
- Consolidated changelog versioning logic between `cody/status.py` and `codey/project.py`.

### Fixed
- Fixed package imports throughout `src/cody/` to use consistent `from . import ...` pattern.
- Fixed test imports to use `from cody.*` package-style imports.

## [0.1.9] - 2026-02-26

### Added
- Added structured logging configuration to `api_ui.py` for visibility into LLM routing decisions.
- Added test script `test_cody.sh` for comprehensive integration testing of routing behavior.

### Changed
- Updated LLM routing flow: Intent Resolver → (Tool Execution OR Cloud/Local Fallback) → Stub.

## [0.1.8] - 2026-02-26

### Added
- Added fallback chain verification tests showing Cloud → Local → Stub progression.
- Added network isolation and read-only filesystem verification for sandbox security.

## [0.1.7] - 2026-02-26
- Added a first-time environment setup section to `README.md` with virtualenv creation, dependency installation, and `PYTHONPATH=src/cody:src` guidance so users can run/test successfully on initial setup.

## [0.1.6] - 2026-02-26
- Added structured LLM lifecycle logging in `LLMRouter` with `request_id`, selected model/provider, and response recipient metadata.
- Extended TCP and API chat flows to propagate request tracing metadata into router calls for end-to-end request visibility.
- Added unit tests for LLM lifecycle log events and router metadata forwarding in chat command handling.

## [0.1.5] - 2026-02-26
- Added resilient stub recovery in `LLMRouter` to queue user messages while providers are unavailable and replay queued context to the first recovered provider call.
- Switched API and TCP chat handlers to use a shared router instance so queued stub messages persist across requests.
- Added unit tests covering message queueing during stub mode and queued-message replay on provider recovery.

## [1.3.1] - 2026-02-26

### Fixed
- Fixed package import paths in `src/cody` modules to use package-relative imports so test and runtime imports resolve reliably.
- Repaired a syntax error in `src/cody/llm.py` and hardened routing fallback behavior to return stable provider badges.
- Corrected the primary Ollama endpoint port in config from `1134` to `11434`.

## [1.3.0] - 2026-02-26

### Added
- Added a lightweight web chat interface at `GET /` in the FastAPI app so users can send messages to Cody from a browser.
- Added `render_chat_page()` helper to keep the chat page HTML generation testable and isolated from routing.
- Added unit tests validating that the chat page includes the form, title, and `POST /chat` integration.

## [1.2.0] - 2026-02-25

### Added
- Implemented Cody Phase 3 status tracking with `get_phase_3_status` and completion gate checks for multi-phase readiness, TCP support, and changelog versioning depth.
- Added TCP command `get_phase_3_status` so NDJSON clients can query Phase 3 readiness.
- Expanded FastAPI `/status` response to include phase-3 status alongside existing phase checks.
- Added unit tests for Phase 3 status payload shape and Phase 3 TCP command behavior.

## [1.1.0] - 2026-02-25

### Added
- Implemented Cody Phase 2 status tracking with `get_phase_2_status` and completion gate checks for tooling, memory controls, and changelog versioning.
- Added TCP command `get_phase_2_status` so NDJSON clients can query Phase 2 readiness.
- Expanded FastAPI `/status` response to include both phase-1 and phase-2 status payloads.
- Added memory summary validation so long-term summaries require non-empty `topic` and `summary` fields.
- Added unit tests for Phase 2 status shape, Phase 2 TCP command behavior, and memory summary validation.

## [1.0.0] - 2026-02-25

### Added
- Implemented Phase 1 Cody package under `src/cody` with modular components for TCP server, FastAPI UI, sandbox, LLM routing, memory, config, and status.
- Added NDJSON TCP contract on port 8888 with safe framing validation and command handlers for `ping`, `run`, `chat`, and `get_phase_1_status`.
- Added Docker sandbox policy object with restriction flag generation and subprocess-based runner that handles missing Docker clearly.
- Added FastAPI endpoints `/health`, `/chat`, and `/status` with provider badge plumbing.
- Added short-term in-memory and long-term JSON memory persistence implementation.
- Added unit tests for TCP protocol framing, Docker policy flags, memory storage, and status shape.
- Added `requirements.txt` and updated README with run/test instructions.
