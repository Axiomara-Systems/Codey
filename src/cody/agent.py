"""Codey's patch agent.

Codey is given the bug report and a few tools, and works the way an engineer does: look around the repository,
read what matters, make edits in a scratch view, compile, read the errors, and only then hand the change back.
Nothing here touches the real clone: edits live in memory until `done`, and `check` compiles them in a scratch
copy.  The result is the same list of patch operations the rest of Codey already applies, verifies and delivers.
"""
from __future__ import annotations

import fcntl
import json
import logging
import os
import posixpath
import re
import subprocess
import time
from pathlib import Path
from typing import Callable, Optional

from .config import DEFAULT_SETTINGS
from .llm import OllamaClient
import contextlib

from . import episodes as episode_memory
from .project_docs import project_context, required_changelog

logger = logging.getLogger(__name__)

MAX_STEPS = 100
DEADLINE_SECONDS = 3600      # test runs are minutes each; Orty waits longer than this for a plan
RESULT_CHARS = 5000
HISTORY_CHARS = 100_000
READ_LINES = 160
CHANGELOG_REMINDERS = 3      # how often done is refused for a missing change log entry; a fix is worth more than a note

SYSTEM_PROMPT = """You are Codey, the autonomous coding expert for the Alfred Android Assistant System.

These are your tools. Reply with exactly one tool call per turn and nothing after it.

<tool name="search" q="text" glob="*.kt"/>            find text in the repository (glob is optional)
<tool name="find_symbol" q="Name"/>                   where a class, interface or function is declared
<tool name="implementers" q="Type"/>                  the types that extend or implement Type
<tool name="outline" path="app/src/..."/>             the declarations in a file
<tool name="read_file" path="app/src/..." start="1" end="120"/>
<tool name="edit" path="app/src/...">
<old>text that occurs exactly once in the file</old>
<new>the replacement</new>
</tool>
<tool name="create_file" path="app/src/..."><content>the whole new file</content></tool>
<tool name="test"/>                                   run the unit tests you wrote: first on the unchanged code, where they must fail
                                                      and show the bug; then with your fix, where they must pass
<tool name="no_unit_test">why</tool>                  only if a unit test cannot show this bug (device, microphone, screen)
<tool name="check"/>                                  compile your changes and show the errors
<tool name="done">one line saying what you changed</tool>   submit; allowed once check has passed
<tool name="give_up">why this cannot be fixed safely</tool>

"""

TURN = """This turn is a bug fix attempt. Here is the report:
"""

TOOL = re.compile(r"<tool\s+([^>]*?)(?:/>|>(.*?)</tool>)", re.DOTALL)
ATTR = re.compile(r'(\w+)\s*=\s*"([^"]*)"')


TOOLS = ("search", "find_symbol", "implementers", "outline", "read_file", "edit", "create_file", "test", "no_unit_test", "check", "done", "give_up")
BARE = re.compile(r"<(" + "|".join(TOOLS) + r")\b([^>]*?)(?:/>|>(.*?)</\1>)", re.DOTALL)


def parse_tool(text: str) -> Optional[tuple[str, dict, str]]:
    """The first tool call in a reply: (tool name, attributes, body).

    Models sometimes drop the <tool name="..."> wrapper and write <search q="x"/> or <done>..</done>; accept both.
    """
    text = re.sub(r"<think>.*?</think>", "", text or "", flags=re.DOTALL)
    wrapped = TOOL.search(text)
    bare = BARE.search(text)
    if wrapped and (not bare or wrapped.start() <= bare.start()):
        attrs = dict(ATTR.findall(wrapped.group(1)))
        name = attrs.pop("name", "")
        return (name, attrs, wrapped.group(2) or "") if name else None
    if bare:
        return bare.group(1), dict(ATTR.findall(bare.group(2))), bare.group(3) or ""
    return None


def _section(body: str, tag: str) -> Optional[str]:
    m = re.search(rf"<{tag}>(.*?)</{tag}>", body, re.DOTALL)
    if not m:
        return None
    text = m.group(1)
    if text.startswith("\n"):
        text = text[1:]
    if text.endswith("\n"):
        text = text[:-1]
    return text


class ScratchChecker:
    """Compiles the agent's edits in a scratch clone that stays warm between runs."""

    def __init__(self, workspace: Path, timeout_seconds: int = 1800):
        self.workspace = Path(workspace)
        self.timeout_seconds = timeout_seconds
        self.scratch = self.workspace.parent / "tasks" / f"_agent-{self.workspace.name}"

    def _git(self, *args: str, cwd: Optional[Path] = None) -> str:
        done = subprocess.run(["git", *args], cwd=cwd or self.scratch, capture_output=True, text=True)
        if done.returncode:
            raise RuntimeError((done.stderr or done.stdout).strip()[:300])
        return done.stdout.strip()

    @contextlib.contextmanager
    def _locked(self):
        self.scratch.parent.mkdir(parents=True, exist_ok=True)
        lock = open(str(self.scratch) + ".lock", "w")
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)
            lock.close()

    def _sync(self, files: dict[str, str]) -> None:
        """The scratch clone at the workspace's commit with the agent's files written over it.  Caller holds the lock."""
        if not (self.scratch / ".git").is_dir():
            subprocess.run(["git", "clone", "-q", "--local", str(self.workspace), str(self.scratch)],
                           check=True, capture_output=True, text=True)
        head = self._git("rev-parse", "HEAD", cwd=self.workspace)
        self._git("fetch", "-q", str(self.workspace), head)
        self._git("checkout", "-q", "-f", "--detach", head)
        self._git("clean", "-q", "-fd", "--exclude=build", "--exclude=.gradle")
        for relative, text in files.items():
            target = self.scratch / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding="utf-8")

    def test(self, files: dict[str, str], test_paths: list[str]) -> dict:
        """Run the unit tests in the given files against the agent's files.  {"status": passed|failed|broken|unknown, ...}"""
        from . import gradle_runner

        with self._locked():
            try:
                self._sync(files)
                mods = gradle_runner.modules(self.scratch)
                selection: dict[str, set[str]] = {}
                for path in test_paths:
                    if (self.scratch / path).is_file():
                        module, _ = gradle_runner.module_of(path, mods)
                        selection.setdefault(module, set()).add(gradle_runner._class_name(self.scratch, path))
                if not selection:
                    return {"status": "unknown", "detail": "there is no test file to run"}
                env = gradle_runner.gradle_environment()
                gradle_runner.seed_missing_artifacts(self.scratch, gradle_runner.seed_roots(self.workspace))
                suite = gradle_runner.run_selected(self.scratch, selection, mods, env=env, timeout_seconds=self.timeout_seconds)
            except Exception as exc:
                return {"status": "unknown", "detail": f"could not run the tests: {exc}"[:300]}
        if not suite.ran:
            return {"status": "broken", "detail": suite.summary[:600]}
        if suite.failures:
            return {"status": "failed", "failures": sorted(suite.failures)[:6], "detail": suite.summary}
        return {"status": "passed", "detail": suite.summary}

    def __call__(self, files: dict[str, str]) -> dict:
        from . import gradle_runner

        with self._locked():
          try:
            self._sync(files)
            if (self.scratch / "gradlew").is_file():
                env = gradle_runner.gradle_environment()
                gradle_runner.seed_missing_artifacts(self.scratch, gradle_runner.seed_roots(self.workspace))
                return gradle_runner.compile_check(self.scratch, list(files), gradle_runner.modules(self.scratch),
                                                   env=env, timeout_seconds=self.timeout_seconds)
            python = [f for f in files if f.endswith(".py")]
            for relative in python:
                done = subprocess.run(["python3", "-m", "py_compile", relative], cwd=self.scratch, capture_output=True, text=True)
                if done.returncode:
                    return {"status": "broken", "detail": (done.stderr or done.stdout).strip()[-400:]}
            return {"status": "ok", "detail": "python files compile" if python else "nothing to compile"}
          except Exception as exc:
            return {"status": "unknown", "detail": f"could not check: {exc}"[:300]}


class PatchAgent:
    def __init__(self, workspace_path: str | Path, *, client=None, model: Optional[str] = None, index=None,
                 checker: Optional[Callable[[dict], dict]] = None, max_steps: int = MAX_STEPS,
                 deadline_seconds: int = DEADLINE_SECONDS, transcript_dir: Optional[Path] = None,
                 task_id: str = "", episodes=None, tester: Optional[Callable[[dict, list], dict]] = None):
        self.workspace = Path(workspace_path).resolve()
        self.client = client or OllamaClient(endpoint=DEFAULT_SETTINGS.ollama_primary_url, timeout=600.0)
        self.model = model or DEFAULT_SETTINGS.primary_model
        self.index = index if index is not None else self._open_index()
        self.checker = checker or ScratchChecker(self.workspace)
        self.max_steps = max_steps
        self.deadline_seconds = deadline_seconds
        self.transcript_dir = transcript_dir
        self.task_id = task_id
        self.episodes = episodes if episodes is not None else episode_memory.EpisodeStore()
        self.read_paths: list[str] = []
        self.files: dict[str, str] = {}      # path -> current text, for files this run changed or created
        self.created: set[str] = set()
        self.edits: list[dict] = []
        self.version = 0                      # bumps on every edit
        self.checked_version = -1
        self.check_status = ""
        self.outcome: dict = {}
        # Test-first workflow: only where the project can run unit tests (Gradle) and a runner exists.
        self.tester = tester if tester is not None else (
            getattr(self.checker, "test", None) if (self.workspace / "gradlew").is_file() else None)
        self.reproduced = ""            # "" | "reproduced" | "waived"
        self.waiver = ""
        self.fix_edits = False          # has any non-test source been changed
        self.code_version = 0           # bumps on every change to a non-document file
        self.tested_version = -1
        self.test_status = ""
        self.changelog = required_changelog(self.workspace)   # '' when the project's rules ask for none
        self.changelog_reminders = 0

    # ------------------------------------------------------------------ setup

    def _open_index(self):
        try:
            from .knowledge import RepoIndex
            db = Path(DEFAULT_SETTINGS.task_store_path).parent / "knowledge" / f"{self.workspace.name}.db"
            return RepoIndex(self.workspace, db, read_only=True) if db.is_file() else None
        except Exception as exc:
            logger.warning(f"Agent runs without the knowledge index: {exc}")
            return None

    def _safe(self, path: str) -> Optional[str]:
        path = (path or "").strip()
        if not path or path.startswith("/") or ".." in Path(path).parts or ".git" in Path(path).parts:
            return None
        path = posixpath.normpath(path)      # "a//b" and "./a/b" are the file "a/b": one name, one in-memory copy
        return None if path in ("", ".") else path

    def _text(self, path: str) -> Optional[str]:
        if path in self.files:
            return self.files[path]
        target = self.workspace / path
        if target.is_file():
            try:
                return target.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                return None
        return None

    # ------------------------------------------------------------------ tools

    def tool_search(self, attrs: dict, body: str) -> str:
        query = attrs.get("q", "")
        if not query:
            return "error: search needs q=\"text\""
        command = ["git", "grep", "-n", "-I", "-F", "-e", query]
        if attrs.get("glob"):
            command += ["--", attrs["glob"]]
        done = subprocess.run(command, cwd=self.workspace, capture_output=True, text=True)
        lines = [ln[:220] for ln in done.stdout.splitlines() if "/cpp/include/" not in ln]
        if not lines:
            return f"no matches for {query!r}"
        shown = lines[:40]
        return "\n".join(shown) + (f"\n... {len(lines) - 40} more matches; narrow the search" if len(lines) > 40 else "")

    def tool_find_symbol(self, attrs: dict, body: str) -> str:
        name = attrs.get("q", "")
        if not self.index:
            return self.tool_search({"q": name}, "")
        rows = self.index.find_symbol(name)
        rows.sort(key=lambda r: ("/test" in r["path"].lower(), r["path"]))
        if not rows:
            return f"{name!r} is not declared anywhere in this repository"
        return "\n".join(f"{r['kind']} {r['name']}  {r['path']}:{r['start_line']}" for r in rows[:15])

    def tool_implementers(self, attrs: dict, body: str) -> str:
        name = attrs.get("q", "")
        if not self.index:
            return "no index available; use search"
        rows = self.index.implementers(name)
        rows.sort(key=lambda r: ("/test" in r["path"].lower(), r["path"]))
        if not rows:
            return f"nothing extends or implements {name!r}"
        return "\n".join(f"{r['name']}  {r['path']}" for r in rows[:20])

    def tool_outline(self, attrs: dict, body: str) -> str:
        path = self._safe(attrs.get("path", ""))
        if not path or self._text(path) is None:
            return "error: no such file"
        if not self.index or path in self.files:
            return "\n".join(f"{n}: {ln.strip()[:120]}" for n, ln in enumerate(self._text(path).splitlines(), 1)
                             if re.match(r"\s*(?:\w+\s+)*(?:class|interface|object|fun|def)\b", ln))[:3000]
        rows = self.index.symbols_for_file(path)
        return "\n".join(f"{r['kind']} {r['name']}  lines {r['start_line']}-{r['end_line']}" for r in rows[:120]) or "no declarations indexed"

    def tool_read_file(self, attrs: dict, body: str) -> str:
        path = self._safe(attrs.get("path", ""))
        text = self._text(path) if path else None
        if text is None:
            return "error: no such file (paths are relative to the repository root)"
        if path not in self.read_paths:
            self.read_paths.append(path)
        lines = text.splitlines()
        try:
            start = max(1, int(attrs.get("start", 1)))
            end = min(len(lines), int(attrs.get("end", start + READ_LINES - 1)))
        except ValueError:
            return "error: start and end must be numbers"
        end = min(end, start + READ_LINES * 2 - 1)
        body_text = "\n".join(f"{n}: {lines[n - 1]}" for n in range(start, end + 1))
        return f"{path} (lines {start}-{end} of {len(lines)})\n{body_text}"

    def tool_edit(self, attrs: dict, body: str) -> str:
        path = self._safe(attrs.get("path", ""))
        old, new = _section(body, "old"), _section(body, "new")
        if not path or old is None or new is None:
            return "error: edit needs path, <old>..</old> and <new>..</new>"
        refused = self._reproduction_gate(path)
        if refused:
            return refused
        text = self._text(path)
        if text is None:
            return "error: no such file; use create_file for a new one"
        count = text.count(old)
        if not old.strip() or count != 1:
            return (f"error: <old> must occur exactly once in {path}; it occurs {count} times. "
                    "Include more surrounding lines, or read_file to copy the text exactly.")
        self.files[path] = text.replace(old, new, 1)
        self._touched(path)
        if path in self.created:
            self.edits = [e for e in self.edits if e["file_path"] != path] + [
                {"operation_type": "create", "file_path": path, "new_content": self.files[path]}]
        else:
            self.edits.append({"operation_type": "modify", "file_path": path, "old_content": old, "new_content": new})
        self.version += 1
        return f"edited {path}; it now has {len(self.files[path].splitlines())} lines. Run check when your changes are complete."

    def tool_create_file(self, attrs: dict, body: str) -> str:
        path = self._safe(attrs.get("path", ""))
        content = _section(body, "content")
        if not path or content is None:
            return "error: create_file needs path and <content>..</content>"
        if self._text(path) is not None:
            return f"error: {path} already exists; use edit"
        refused = self._reproduction_gate(path)
        if refused:
            return refused
        self.files[path] = content if content.endswith("\n") else content + "\n"
        self._touched(path)
        self.created.add(path)
        self.edits.append({"operation_type": "create", "file_path": path, "new_content": self.files[path]})
        self.version += 1
        return f"created {path} ({len(self.files[path].splitlines())} lines). Run check when your changes are complete."

    # ---- test-first workflow

    @staticmethod
    def _kind(path: str) -> str:
        """test | document | source"""
        from . import gradle_runner
        if gradle_runner.is_unit_test_path(path):
            return "test"
        if path.lower().endswith((".md", ".txt", ".rst")):
            return "document"
        return "source"

    def _touched(self, path: str) -> None:
        kind = self._kind(path)
        if kind != "document":
            self.code_version += 1
        if kind == "source":
            self.fix_edits = True

    def _reproduction_gate(self, path: str) -> str:
        if self.tester is None or self.reproduced or self._kind(path) != "source":
            return ""
        return ("error: show the bug first. Write a unit test (under src/test) that calls the code that already exists "
                "with the input from the report and fails on the unchanged code, then run test. Change source only after "
                "that. If a unit test cannot show this bug (device, microphone, screen), call no_unit_test with the reason.")

    def _test_paths(self) -> list[str]:
        return sorted(p for p in self.files if self._kind(p) == "test")

    def tool_test(self, attrs: dict, body: str) -> str:
        if self.tester is None:
            return "this project has no unit-test runner here; use check instead"
        paths = self._test_paths()
        if not paths:
            return "you have not written a unit test yet: create one under src/test that shows the bug"
        result = self.tester(dict(self.files), paths)
        status = result.get("status")
        self.test_status = status or ""
        if status == "unknown":
            return "the tests could not be run here (" + str(result.get("detail", ""))[:300] + ")"
        if status == "broken":
            return ("the test did not build or run: " + str(result.get("detail", ""))[:600]
                    + "\nA test must compile against the code as it is. Fix the test.")
        failures = ", ".join(result.get("failures", []))
        if not self.fix_edits:                       # on the unchanged code
            if status == "failed":
                self.reproduced = "reproduced"
                self.tested_version = -1
                return (f"the test fails on the unchanged code ({failures}). That shows the bug. Now change the source so "
                        "it passes, then run test again.")
            if self.reproduced == "reproduced":
                self.reproduced = ""
                return ("the test now passes on the unchanged code: it no longer shows the bug. Make it fail again, or "
                        "call no_unit_test if it cannot.")
            return ("the test passes on the unchanged code, so it does not show the bug. Use the input from the report, "
                    "through the code that already exists, or call no_unit_test if a unit test cannot show this bug.")
        if status == "failed":
            return f"still failing with your change: {failures}. The fix does not make the test pass yet."
        self.tested_version = self.code_version
        return "the test passes with your change. Run check, then done."

    def tool_no_unit_test(self, attrs: dict, body: str) -> str:
        reason = body.strip()
        if self.tester is None:
            return "not needed here; carry on"
        if len(reason) < 10:
            return "error: say why a unit test cannot show this bug"
        if self.reproduced == "reproduced":
            return "you have already shown the bug with a test; make it pass instead"
        self.reproduced, self.waiver = "waived", reason[:300]
        return "noted. You may change source now; the fix will be reported as not reproduced by a test."

    def tool_check(self, attrs: dict, body: str) -> str:
        if not self.edits:
            return "nothing to check: you have not changed anything yet"
        result = self.checker(dict(self.files))
        self.check_status = result.get("status", "unknown")
        if self.check_status == "ok":
            self.checked_version = self.version
            return "check passed: " + str(result.get("detail", ""))[:300]
        if self.check_status == "unknown":
            self.checked_version = self.version   # the build itself could not run; do not trap the agent
            return "the build could not be run here (" + str(result.get("detail", ""))[:300] + "). You may submit with done."
        return "check FAILED:\n" + str(result.get("detail", ""))[:2000]

    def tool_done(self, attrs: dict, body: str) -> str:
        if not self.edits:
            return "error: you have made no changes; make them, or give_up"
        if self.checked_version != self.version:
            return "error: run check on your latest changes first"
        if self.tester is not None and self.reproduced != "waived":
            if self.reproduced != "reproduced" or not self.fix_edits:
                return "error: you have not shown the bug with a failing test and then fixed the source. Write the test and run test, or call no_unit_test."
            if self.tested_version != self.code_version:
                return "error: run test on your latest changes: the test must pass with your fix"
        if self.changelog and self.changelog not in self.files and self.changelog_reminders < CHANGELOG_REMINDERS:
            self.changelog_reminders += 1
            return (f"error: this repository's rules require {self.changelog} to be updated with every change. "
                    f"Add an entry at the top of {self.changelog} (read_file its first lines, then edit), run check, then done.")
        summary = body.strip()[:500]
        if self.waiver:
            summary += f" (not reproduced by a unit test: {self.waiver})"
        self.outcome = {"result": "patches", "summary": summary, "reproduced": self.reproduced}
        return "submitted"

    def tool_give_up(self, attrs: dict, body: str) -> str:
        self.outcome = {"result": "gave_up", "reason": body.strip()[:800]}
        return "noted"

    # ------------------------------------------------------------------ the loop

    @staticmethod
    def _trim(messages: list[dict]) -> None:
        total = sum(len(m["content"]) for m in messages)
        for message in messages[2:]:
            if total <= HISTORY_CHARS:
                break
            if message["role"] == "user" and not message["content"].startswith("[omitted]") and len(message["content"]) > 200:
                total -= len(message["content"]) - 10
                message["content"] = "[omitted]"

    def _budget_note(self, step: int) -> str:
        """A reminder of how much of the budget is gone, at a few fixed points, so the agent commits in time."""
        last = self.max_steps
        if self.edits and self.checked_version != self.version and step in (int(last * 0.7), int(last * 0.85)):
            return f"[step {step} of {last}] You have edited but not checked. Run check, then done."
        if not self.edits and step in (int(last * 0.4), int(last * 0.7)):
            return (f"[step {step} of {last}] You have not changed anything yet. You have looked enough: make your best "
                    "edit now, or give_up and say what you found and what you would change.")
        if step == last - 10:
            return "[10 steps left] Submit with done, or give_up and state your findings."
        return ""

    def _prompt(self, title: str, description: str) -> str:
        context = project_context(self.workspace)
        head = SYSTEM_PROMPT.rstrip("\n") + "\n\n"
        if context:
            head += context + "\n\n"
        earlier = episode_memory.render(self.episodes.recall(self.workspace.name, title, description)) if self.episodes else ""
        if earlier:
            head += "Notes from your earlier attempts on similar reports in this repository:\n" + earlier + "\n\n"
        return f"{head}{TURN}\nTitle: {title}\n\n{description}"

    def run(self, title: str, description: str) -> list[dict]:
        messages = [
            {"role": "system", "content": "You are Codey."},
            {"role": "user", "content": self._prompt(title, description)},
        ]
        started = time.time()
        transcript: list[dict] = []
        for step in range(1, self.max_steps + 1):
            if time.time() - started > self.deadline_seconds:
                self.outcome = {"result": "gave_up", "reason": "out of time"}
                break
            self._trim(messages)
            answer = self.client.chat_messages(messages, self.model)
            for pause in (5, 20, 60):  # the cloud model drops a request now and then
                if answer.ok:
                    break
                time.sleep(pause)
                answer = self.client.chat_messages(messages, self.model)
            if not answer.ok:
                self.outcome = {"result": "gave_up", "reason": f"the model could not be reached: {answer.error}"}
                break
            reply = answer.response or ""
            repeated = len(messages) >= 4 and messages[-2]["role"] == "assistant" and messages[-2]["content"] == reply
            messages.append({"role": "assistant", "content": reply})
            call = parse_tool(reply)
            if call is None:
                if re.search(r"<tool\b", reply) and "</tool>" not in reply and not re.search(r"<tool\b[^>]*/>", reply):
                    result = (
                        "Your reply was cut off before the closing </tool>, so nothing was done. "
                        "Replies have a length limit: send a much shorter piece. Create the file with only "
                        "one or two tests, then add more with separate edit calls."
                    )
                else:
                    result = 'Reply with one tool call, for example <tool name="search" q="text"/>.'
            else:
                name, attrs, body = call
                handler = getattr(self, f"tool_{name}", None)
                try:
                    result = handler(attrs, body) if handler else f"error: there is no tool named {name!r}"
                except Exception as exc:  # a tool bug must not end the run
                    result = f"error: {name} failed: {exc}"
            if repeated and not self.outcome:
                result += " (You just sent the same reply again. Do something different, or give_up.)"
            note = self._budget_note(step)
            if note and not self.outcome:
                result += "\n\n" + note
            transcript.append({"step": step, "reply": reply[:1500], "result": result[:1500]})
            if self.outcome:
                break
            messages.append({"role": "user", "content": result[:RESULT_CHARS]})
        else:
            self.outcome = {"result": "gave_up", "reason": f"no submission after {self.max_steps} steps"}
        self.outcome["steps"] = len(transcript)
        self.outcome["lessons"] = self._reflect(messages)
        self._save(title, transcript)
        self._remember(title, description)
        logger.info(f"Patch agent finished: {self.outcome}")
        if self.outcome.get("result") != "patches":
            return []
        return [{**e, "description": self.outcome.get("summary", "Codey agent patch")} for e in self.edits]

    def _reflect(self, messages: list[dict]) -> str:
        """The agent's own lessons from this attempt, in a few lines.  Falls back to plain facts if the model cannot say."""
        facts = (f"{self.outcome.get('result')}"
                 + (f": {self.outcome.get('reason') or self.outcome.get('summary')}" if (self.outcome.get("reason") or self.outcome.get("summary")) else "")
                 + f". Read: {', '.join(self.read_paths[-8:]) or 'nothing'}. Changed: {', '.join(sorted(self.files)) or 'nothing'}.")
        question = ("The attempt is over (" + str(self.outcome.get("result")) + "). For your future self, in at most six short "
                    "lines of plain text and no tool call: what the cause of the bug appears to be, which files matter, what "
                    "you tried, what blocked you or went wrong, and what to do first next time.")
        try:
            answer = self.client.chat_messages(messages + [{"role": "user", "content": question}], self.model)
            text = (answer.response or "").strip() if answer.ok else ""
            text = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL).strip()
            if text and parse_tool(text) is None:
                return f"{text[:episode_memory.LESSON_CHARS]}\n[{facts}]"[:episode_memory.LESSON_CHARS + 400]
        except Exception as exc:
            logger.warning(f"Could not ask for lessons: {exc}")
        return facts

    def _remember(self, title: str, description: str) -> None:
        if not self.episodes:
            return
        self.episodes.save(repo=self.workspace.name, task_id=self.task_id, title=title, report=description,
                           outcome=str(self.outcome.get("result")), steps=int(self.outcome.get("steps", 0)),
                           files_read=self.read_paths, files_edited=sorted(self.files), lessons=self.outcome.get("lessons", ""))

    def _save(self, title: str, transcript: list[dict]) -> None:
        try:
            directory = self.transcript_dir or (Path(DEFAULT_SETTINGS.task_store_path).parent / "agent-runs")
            directory.mkdir(parents=True, exist_ok=True)
            path = directory / f"{int(time.time())}-{self.workspace.name}.json"
            path.write_text(json.dumps({"title": title, "outcome": self.outcome, "model": self.model,
                                        "transcript": transcript}, indent=1), encoding="utf-8")
        except Exception as exc:
            logger.warning(f"Could not save the agent transcript: {exc}")

    # same entry point as the one-shot generator, so the task flow does not change
    def generate_patches_for_bug(self, bug_title: str, bug_description: str, triage_result: dict,
                                 max_files_to_read: int = 2) -> list[dict]:
        return self.run(bug_title, bug_description)
