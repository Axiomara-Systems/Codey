# Patch agent and fix verification

How Codey turns a bug report into a verified fix. Code: `src/cody/agent.py`, `src/cody/gradle_runner.py`,
`src/cody/test_authoring.py`, `src/cody/fix_verification.py`, `src/cody/delivery.py`.

## 1. The patch agent

`PatchAgent` is a tool-using loop, not a one-shot prompt. The system prompt is deliberately short: who Codey is,
the tool list, then "This turn is a bug fix attempt. Here is the report:" with the report title and description.
No code is pasted in; the model finds what it needs with tools.

Between the tool list and the report the harness adds the repository's own rules (`cody/project_docs.py`): the full
text of `AGENTS.md` (or `CLAUDE.md`), up to 14,000 characters, and one line per top-level or `docs/` Markdown file with
its title. Files that `AGENTS_READ_ME_FIRST.md` or `AGENTS.md` names are marked "required reading", so the agent can
open the development plan, conventions and change log with `read_file`. A project with none of these files gets
nothing extra.

Tools (text protocol, `<tool name="...">`): `search`, `find_symbol`, `implementers`, `outline`, `read_file`, `edit`,
`create_file`, `check`, `done`, `give_up`.

- The first four read the repository's knowledge index (`cody.knowledge`, see below). `implementers` answers
  "which classes implement or extend X" from the supertypes table.
- Edits are held in memory. `check` applies them to a scratch clone (`<workspaces>/tasks/_agent-<repo>`) and
  compiles (Gradle compile task for Android/Kotlin, `py_compile` for Python).
- `done` is refused until the latest edit has passed `check`. If the repository's rule files name a change log that
exists (for Alfred, `CHANGE_LOG.md`), `done` is also refused until the agent has edited it; after three refusals it
is accepted anyway, since a fix is worth more than a missing note. `give_up` ends with no patch.
- Limits: 100 steps, 2400 s deadline, history trimmed at about 100k characters, a nudge when the model repeats
  itself. The parser tolerates bare `<done>`/`<search .../>` tags and strips `<think>` blocks.
- Every run's transcript is saved under `<data dir>/agent-runs/`. Read these first when a fix looks wrong.

### Test first

For projects that can run unit tests (Gradle), the agent works test-first and the harness enforces it:

1. `edit`/`create_file` on non-test source are refused until the bug has been shown. Tests under `src/test` and documents
   are always allowed.
2. `test` runs the unit tests the agent wrote, in the scratch clone. On the unchanged code the test must **fail** (an
   assertion, not a build error); that is the reproduction. A test that passes on the unchanged code, or does not build,
   is reported as such and the agent is told to fix the test. A test weakened until it passes again loses the
   reproduction.
3. After the fix, `test` must **pass** on the latest code. `done` is refused until it has, as well as `check` and the
   change log entry.
4. Escape hatch: `no_unit_test` with a reason (device, microphone, screen) allows source edits without a reproduction.
   The submission is then marked `reproduced: waived` and its summary says no unit test showed the bug; verification
   will usually end `unproven` or `no_regression`, which is the signal that a device check is needed.

Verification afterwards re-runs the agent's own test on the original code and on the fix, which is the same before/after
comparison, so a reproduced and fixed bug comes out `verified`. Projects without a unit-test runner skip all of this.

### Step budget

At 40% and 70% of the step budget with no edit, at 70% and 85% with an edit that has not been checked, and when 10 steps
remain, the result of the step carries a short reminder ("You have not changed anything yet... make your best edit now,
or give_up and say what you found"). An agent that only reads is pushed to commit or to hand back its findings.

### Episodic memory

Every attempt, whether it submits, gives up or runs out of steps, ends with one more model call: the agent writes up to
six lines for its future self (cause, files that matter, what it tried, what blocked it, what to do first next time).
`cody/episodes.py` stores that with the report, the files read and changed, the outcome and the step count in
`data/episodes.db` (SQLite, full-text search; override with `CODEY_EPISODES_PATH`). If the model cannot answer, plain
facts are stored instead. When verification later judges the patch, its verdict is added to the same episode, so
the memory distinguishes a success (`verified`), a near miss (`no_regression`, `unproven`, or a patch not yet judged)
and a failure (`regressed`, `error`, no patch).

At the start of a new attempt the closest earlier episodes in the same repository (best three by full-text match on
the report) are added to the prompt under "Notes from your earlier attempts on similar reports". Nothing is added when
nothing matches. Memory errors never fail an attempt.

Model calls go through `OllamaClient.chat_messages` (Ollama `/api/chat`, temperature 0.2).

`CODEY_PATCH_AGENT=0` switches back to the older one-shot `PatchGeneratorLLM` (`llm_patches.py`).

## 2. Verification

`verify_fix` compares the project's tests before and after the change and returns one verdict:
`verified` (a test that failed before passes now and nothing new fails), `no_regression` (nothing broke but nothing was
shown fixed), `unproven`, `regressed`, `error`. Only `verified` completes a task; anything else leaves it
`verification_failed` with the verdict as the reason.

For Gradle projects (`gradle_runner.py`):

1. Select the unit tests that reach the changed code. Device tests are never run.
2. If no test reaches the change, run a compile check. A change that does not compile is `regressed`.
3. Then Codey writes a regression test for the bug (`test_authoring.py`, two attempts, committed to the fix branch as
   `<Stem>FixRegressionTest`) so there is a test that fails before and passes after.
3a. If the fix's own tests cannot run on the original code (they use a class the fix adds, so they do not compile
   there), they show nothing about the bug. Codey then writes a test of the code the fix *modified* (the same authoring
   step as above) and judges the fix by that: it must fail on the original and pass on the fix. If no such test can be
   written the verdict stays `unproven`, with the reason.
4. Each side (before, after) runs `CODEY_VERIFY_RUNS` times (default 2). A test counts as failing only if it failed in
   every run. Tests that passed some runs and failed others are reported as `flaky_tests` and excluded from the
   verdict, so a flaky suite cannot produce a false `verified`.

## 3. Delivery

A `verified` fix is pushed as a new branch `codey/fix-<task>-<slug>` to the canonical repository and a pull request
is opened with `gh`. Codey never pushes to an existing branch and never merges. If the push is not possible, the fix is
kept as a git bundle in the task artifacts.

## 4. Knowledge index

One SQLite database per repository under `data/knowledge/` (files, symbols, imports, notes, and a `supertypes` table
for Kotlin/Java/Python/C++ extends and implements). Schema v2; an older index rebuilds itself once. Refreshed by the
loop job `knowledge_refresh`.

## 5. Configuration

| Variable | Meaning | Default |
|---|---|---|
| `CODY_OLLAMA_PRIMARY_URL` / `_MODEL` | Model server and model for patch work | local Ollama, see `llm.py` |
| `CODY_OLLAMA_PRIMARY_TIMEOUT_SECONDS` | Per-call timeout | env-specific |
| `CODEY_PATCH_AGENT` | `0` disables the agent loop | on |
| `CODEY_VERIFY_RUNS` | Runs per side during Gradle verification | 2 |
| `CODEY_LOOP_ENABLED` | Background loop (verification of stuck tasks, knowledge refresh) | off |
| `CODEY_ANDROID_SDK` / `ANDROID_HOME` | Android SDK for Gradle projects | none |
| `CODEY_JAVA_HOME` | JDK 21 for Gradle | a JDK 21 under `/usr/lib/jvm` |
| `CODEY_KNOWLEDGE_REPOS` | `name=/path,...` repositories to index | none |
| `CODEY_DELIVERY_REMOTES` | JSON `{"name": "git-url"}` canonical remotes | clone's `origin` |
| `CODEY_GITHUB_TOKEN_FILE` | Codey's own GitHub token file (never print it) | `~/.config/codey/github-token` |

## 6. Starting a live Codey

There is no service unit yet; Codey is started by hand and does not survive a reboot. Example (adapt paths; keep the
token file out of the environment and out of logs):

```bash
cd /path/to/Codey
export PATH=/path/to/venv/bin:$PATH PYTHONPATH=src PYTHONDONTWRITEBYTECODE=1
export CODEY_LOOP_ENABLED=true
export CODEY_ANDROID_SDK=/path/to/android-sdk
export CODEY_JAVA_HOME=/usr/lib/jvm/java-21-openjdk-amd64
export CODEY_KNOWLEDGE_REPOS="alfred=/path/to/alfred,orty=/path/to/orty"
export CODEY_DELIVERY_REMOTES='{"alfred":"git@github.com:ORG/Alfred.git"}'
setsid nohup python -m uvicorn cody.api_ui:app --host 127.0.0.1 --port 8000 >> codey-live.log 2>&1 < /dev/null &
```

Restart by sending SIGTERM to the uvicorn process you started, then run the block again.
