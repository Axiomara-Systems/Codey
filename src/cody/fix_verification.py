"""Judge whether a fix really fixed the bug, not just whether some command exited 0.

The old method ran one command (Orty hard-coded `python -m pytest -q`) in the fixed clone and marked the task
completed if it passed. That cannot tell a fix from a patch that touches nothing the tests exercise, and it blames
the patch for failures that were already there. This method runs the project's tests twice, in the untouched source
workspace (baseline) and in the fixed clone (after), and compares them test by test.

Verdicts:
  verified      no new failures, and at least one test that failed before now passes (proof the bug is gone)
  no_regression no new failures and the changed files have passing tests, but no test showed the bug itself
  unproven      no new failures, but nothing exercises the changed code, or the project has no runnable tests
  regressed     the fix made a passing test fail
  error         the tests could not be run (collection error, timeout, crash) in the fixed clone
Only `verified` counts as a pass.

Gradle projects use the same judgement through gradle_runner (selected unit tests, before = base commit + the fix's tests).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import re
import subprocess
import sys
import time

DEFAULT_TIMEOUT_SECONDS = 600
OK_VERDICTS = {"verified"}
FAIL_LINE = re.compile(r"^(FAILED|ERROR)\s+(\S+)")
PYTEST_ARGS = ["-q", "--tb=no", "-rfE", "-p", "no:cacheprovider", "--no-header"]
PYTEST_MARKERS = ("pytest.ini", "pyproject.toml", "setup.cfg", "tox.ini", "conftest.py")


@dataclass
class SuiteRun:
    runner: str
    ran: bool
    exit_code: int | None
    failures: set[str] = field(default_factory=set)
    summary: str = ""
    seconds: float = 0.0

    def to_dict(self) -> dict:
        return {
            "runner": self.runner,
            "ran": self.ran,
            "exit_code": self.exit_code,
            "failures": sorted(self.failures),
            "summary": self.summary,
            "seconds": round(self.seconds, 1),
        }


def detect_runner(workspace: Path) -> str:
    """Which test tool the project uses. pytest and gradle are run; others are named so the verdict can say why."""
    if (workspace / "gradlew").exists() or (workspace / "build.gradle").exists() or (workspace / "build.gradle.kts").exists():
        return "gradle"
    if (workspace / "package.json").exists():
        return "npm"
    if any((workspace / marker).exists() for marker in PYTEST_MARKERS) or (workspace / "tests").is_dir():
        return "pytest"
    if any(workspace.glob("test_*.py")) or any(workspace.glob("*_test.py")):
        return "pytest"
    return "none"


def run_suite(workspace: Path, runner: str, *, timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS) -> SuiteRun:
    if runner != "pytest":
        return SuiteRun(runner=runner, ran=False, exit_code=None, summary=f"no runnable test tool for this project ({runner})")
    started = time.time()
    try:
        result = subprocess.run(
            [sys.executable, "-m", "pytest", *PYTEST_ARGS],  # a list, not a shell string: nothing to inject into
            cwd=workspace,
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
        )
    except subprocess.TimeoutExpired:
        return SuiteRun(runner, False, None, summary=f"timed out after {timeout_seconds}s", seconds=time.time() - started)
    except OSError as exc:
        return SuiteRun(runner, False, None, summary=f"could not start: {exc}", seconds=time.time() - started)
    failures = {m.group(2) for line in result.stdout.splitlines() if (m := FAIL_LINE.match(line.strip()))}
    tail = (result.stdout.strip().splitlines() or [""])[-1][:300]
    # pytest: 0 all passed, 1 some failed, 5 nothing collected; 2, 3, 4 mean it could not run the suite properly
    ran = result.returncode in (0, 1)
    return SuiteRun(runner, ran, result.returncode, failures, tail, time.time() - started)


def changed_files(patches: list[dict]) -> list[str]:
    seen: list[str] = []
    for patch in patches or []:
        path = patch.get("file_path") or patch.get("path")
        if path and path not in seen:
            seen.append(path)
    return seen


SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "__pycache__"}


def covered_files(workspace: Path, files: list[str]) -> list[str]:
    """Changed files that some test file imports (`import calc`, `from pkg.calc import x`). Deliberately plain: it
    answers 'does a test reach this code at all', nothing cleverer, and a test merely named for the file is not enough."""
    texts = []
    for path in workspace.rglob("*.py"):
        if SKIP_DIRS.intersection(path.relative_to(workspace).parts):
            continue
        if path.name.startswith("test_") or path.name.endswith("_test.py"):
            try:
                texts.append(path.read_text(encoding="utf-8", errors="replace"))
            except OSError:
                continue
    covered = []
    for changed in files:
        pattern = re.compile(rf"^\s*(?:from|import)\s+[\w.]*\b{re.escape(Path(changed).stem)}\b", re.MULTILINE)
        if any(pattern.search(text) for text in texts):
            covered.append(changed)
    return covered


def judge(baseline: SuiteRun, after: SuiteRun, files: list[str], covered: list[str]) -> dict:
    """Pure decision: turn two suite runs into a verdict."""
    if not after.ran:
        return _verdict("error", False, f"The tests could not be run on the fixed code: {after.summary}", baseline, after, files, covered)
    if not baseline.ran:
        # Without a baseline we cannot say which failures are the fix's fault; refuse to call it proven.
        if after.failures:
            return _verdict("error", False, "The tests fail on the fixed code and there is no baseline to compare with.", baseline, after, files, covered)
        return _verdict("unproven", False, "The tests pass on the fixed code but the original could not be tested, so nothing shows the bug is gone.", baseline, after, files, covered)
    new_failures = after.failures - baseline.failures
    fixed = baseline.failures - after.failures
    if new_failures:
        return _verdict("regressed", False, f"The fix broke {len(new_failures)} test(s) that passed before.", baseline, after, files, covered, new_failures, fixed)
    if fixed:
        return _verdict("verified", True, f"{len(fixed)} test(s) failed before the fix and pass now; nothing new fails.", baseline, after, files, covered, new_failures, fixed)
    if covered:
        return _verdict("no_regression", False, "Nothing new fails and the changed code has passing tests, but no test showed the bug itself.", baseline, after, files, covered, new_failures, fixed)
    return _verdict("unproven", False, "Nothing new fails, but no test exercises the changed code.", baseline, after, files, covered, new_failures, fixed)


def _verdict(verdict, ok, reason, baseline, after, files, covered, new_failures=frozenset(), fixed=frozenset()) -> dict:
    return {
        "ok": ok,
        "verdict": verdict,
        "reason": reason,
        "error": None if ok else reason,
        "exit_code": after.exit_code,
        "changed_files": files,
        "covered_files": covered,
        "new_failures": sorted(new_failures),
        "fixed_tests": sorted(fixed),
        "still_failing": sorted(after.failures & baseline.failures),
        "baseline": baseline.to_dict(),
        "after": after.to_dict(),
        "command_type": "fix",
        "command": "compare test runs: source workspace vs fixed clone",
        "duration_ms": int((baseline.seconds + after.seconds) * 1000),
    }


def verify_fix(source_workspace: Path, fixed_workspace: Path, patches: list[dict], *, timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS, bug: dict | None = None) -> dict:
    runner = detect_runner(fixed_workspace)
    if runner == "gradle":
        from . import gradle_runner

        return gradle_runner.verify_fix_gradle(
            source_workspace, fixed_workspace, patches,
            timeout_seconds=max(timeout_seconds, gradle_runner.DEFAULT_GRADLE_TIMEOUT_SECONDS), bug=bug,
        )
    files = changed_files(patches)
    baseline = run_suite(source_workspace, runner, timeout_seconds=timeout_seconds)
    after = run_suite(fixed_workspace, runner, timeout_seconds=timeout_seconds)
    covered = covered_files(fixed_workspace, files) if runner == "pytest" else []
    return judge(baseline, after, files, covered)
