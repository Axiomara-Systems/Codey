"""Gradle fix verification: the same before/after judgement as the pytest method, for Gradle projects (Alfred).

How it differs from the pytest path, and why:
  * Only the unit tests that reach the changed code are run (a full Android suite is hundreds of tests and minutes).
    A test is selected when it is a changed test, or when its source mentions a changed file's class name.
  * "Before" is the fixed clone itself, checked out at the base commit with the fix's own test files copied in, then
    restored to the fix.  That is the repro-first reading of a fix (the new test fails on the old code), and it
    reuses Gradle's incremental build instead of compiling a second clone from scratch.
  * Generated prerequisites that git ignores (a prebuilt .aar referenced by `files(...)`) are copied in from a
    seed root, normally the project's canonical checkout, because a clean clone cannot build without them.
  * Results are read from the JUnit XML Gradle writes, never from console text.
  * Tests that need a device or emulator (androidTest) are never run here; they are not evidence either way.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import time
import xml.etree.ElementTree as ET
from pathlib import Path

DEFAULT_GRADLE_TIMEOUT_SECONDS = 1800
MAX_SELECTED_CLASSES = 40
SKIP_PARTS = {".git", "build", ".gradle", ".cxx", "node_modules", ".idea"}
INCLUDE = re.compile(r'include\(\s*"([^"]+)"\s*\)')
ARTIFACT_REF = re.compile(r'files\(\s*"([^"]+\.(?:aar|jar))"\s*\)')
PACKAGE = re.compile(r"^\s*package\s+([\w.]+)", re.MULTILINE)
DECLARATION = re.compile(r"\b(?:class|object|interface|fun)\s+(?:<[^>]*>\s*)?(?:[\w.]+\.)?(\w+)")
MIN_NAME_LENGTH = 4   # shorter declared names (get, run, add) would match half the test suite
SOURCE_EXTENSIONS = (".kt", ".java")


# ------------------------------------------------------------------ project layout

def modules(workspace: Path) -> list[tuple[str, str]]:
    """[(gradle path, directory relative to the workspace)], from settings.gradle(.kts)."""
    found = [(":", "")]
    for name in ("settings.gradle.kts", "settings.gradle"):
        settings = workspace / name
        if settings.is_file():
            for path in INCLUDE.findall(settings.read_text(encoding="utf-8", errors="replace")):
                path = path if path.startswith(":") else ":" + path
                found.append((path, path.strip(":").replace(":", "/")))
            break
    return found


def module_of(path: str, mods: list[tuple[str, str]]) -> tuple[str, str]:
    best = (":", "")
    for gradle_path, directory in mods:
        if directory and (path == directory or path.startswith(directory + "/")) and len(directory) > len(best[1]):
            best = (gradle_path, directory)
    return best


def test_task(workspace: Path, directory: str) -> str:
    """Android modules run unit tests as testDebugUnitTest, plain JVM modules as test."""
    for name in ("build.gradle.kts", "build.gradle"):
        build_file = workspace / directory / name
        if build_file.is_file() and "com.android" in build_file.read_text(encoding="utf-8", errors="replace"):
            return "testDebugUnitTest"
    return "test"


def is_unit_test_path(path: str) -> bool:
    return "/src/test/" in "/" + path


def is_device_test_path(path: str) -> bool:
    return "/src/androidTest/" in "/" + path


def _class_name(workspace: Path, relative: str) -> str:
    text = (workspace / relative).read_text(encoding="utf-8", errors="replace")
    match = PACKAGE.search(text)
    stem = Path(relative).stem
    return f"{match.group(1)}.{stem}" if match else stem


# ------------------------------------------------------------------ test selection

def select_tests(workspace: Path, files: list[str], mods: list[tuple[str, str]]) -> tuple[dict[str, set[str]], list[str]]:
    """({module gradle path: {test class}}, changed files that have at least one test)."""
    texts: dict[str, tuple[str, str]] = {}  # test file -> (module gradle path, text)
    for gradle_path, directory in mods:
        root = workspace / directory / "src" / "test"
        if not root.is_dir():
            continue
        for path in root.rglob("*"):
            if path.suffix in SOURCE_EXTENSIONS and path.is_file() and not SKIP_PARTS.intersection(path.parts):
                texts[str(path.relative_to(workspace))] = (gradle_path, path.read_text(encoding="utf-8", errors="replace"))

    selection: dict[str, set[str]] = {}
    covered: list[str] = []
    for changed in files:
        if not changed.endswith(SOURCE_EXTENSIONS) or is_device_test_path(changed) or not (workspace / changed).is_file():
            continue
        if is_unit_test_path(changed):
            module, _ = module_of(changed, mods)
            selection.setdefault(module, set()).add(_class_name(workspace, changed))
            covered.append(changed)
            continue
        stem = Path(changed).stem
        names = {stem} | {n for n in DECLARATION.findall((workspace / changed).read_text(encoding="utf-8", errors="replace"))
                          if len(n) >= MIN_NAME_LENGTH}
        word = re.compile(r"\b(?:" + "|".join(re.escape(n) for n in sorted(names)) + r")\b")
        named_for_it = re.compile(rf"^{re.escape(stem)}Tests?$")  # CalcTest tests Calc.kt even if it never says "Calc"
        hits = [(rel, module) for rel, (module, text) in sorted(texts.items())
                if named_for_it.match(Path(rel).stem) or word.search(text)]
        for rel, module in hits:
            selection.setdefault(module, set()).add(_class_name(workspace, rel))
        if hits:
            covered.append(changed)
    total = sum(len(classes) for classes in selection.values())
    if total > MAX_SELECTED_CLASSES:  # keep a run bounded: the first classes in a stable order
        budget = MAX_SELECTED_CLASSES
        for module in sorted(selection):
            keep = sorted(selection[module])[:budget]
            selection[module] = set(keep)
            budget -= len(keep)
    return {m: c for m, c in selection.items() if c}, covered


# ------------------------------------------------------------------ environment and seeding

def gradle_environment() -> dict:
    env = dict(os.environ)
    sdk = os.environ.get("CODEY_ANDROID_SDK") or os.environ.get("ANDROID_HOME") or os.environ.get("ANDROID_SDK_ROOT")
    if sdk:
        env["ANDROID_HOME"] = env["ANDROID_SDK_ROOT"] = sdk
    java = os.environ.get("CODEY_JAVA_HOME")
    if not java:
        candidates = [c for c in sorted(Path("/usr/lib/jvm").glob("*21*")) if (c / "bin" / "java").is_file()] if Path("/usr/lib/jvm").is_dir() else []
        java = os.environ.get("JAVA_HOME") or (str(candidates[0]) if candidates else "")
    if java:
        env["JAVA_HOME"] = java
    return env


def seed_roots(source_workspace: Path) -> list[Path]:
    """Where to look for git-ignored build prerequisites: CODEY_SEED_ROOTS, else the source clone's local origin."""
    configured = os.environ.get("CODEY_SEED_ROOTS")
    if configured:
        return [Path(p) for p in configured.split(":") if p]
    roots = []
    probe = subprocess.run(["git", "-C", str(source_workspace), "remote", "get-url", "origin"], capture_output=True, text=True)
    if probe.returncode == 0 and Path(probe.stdout.strip()).is_dir():
        roots.append(Path(probe.stdout.strip()))
    roots.append(source_workspace)
    return roots


def seed_missing_artifacts(workspace: Path, roots: list[Path]) -> list[str]:
    """Copy `files("...aar")` prerequisites that git does not track from a seed root. Returns what was copied."""
    copied: list[str] = []
    workspace = workspace.resolve()
    for build_file in list(workspace.rglob("build.gradle.kts")) + list(workspace.rglob("build.gradle")):
        if SKIP_PARTS.intersection(build_file.relative_to(workspace).parts):
            continue
        for reference in ARTIFACT_REF.findall(build_file.read_text(encoding="utf-8", errors="replace")):
            target = (build_file.parent / reference).resolve()
            if workspace not in target.parents or target.exists():
                continue
            relative = target.relative_to(workspace)
            for root in roots:
                candidate = root / relative
                if candidate.is_file():
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(candidate, target)
                    copied.append(str(relative))
                    break
    return copied


# ------------------------------------------------------------------ running and reading results

def _results_dir(workspace: Path, directory: str, task: str) -> Path:
    return workspace / directory / "build" / "test-results" / task


def read_results(results_dir: Path) -> tuple[int, set[str]]:
    """(test cases seen, failed test ids) from the JUnit XML files in a directory."""
    seen = 0
    failed: set[str] = set()
    if not results_dir.is_dir():
        return 0, failed
    for xml_file in sorted(results_dir.glob("*.xml")):
        try:
            suite = ET.parse(xml_file).getroot()
        except ET.ParseError:
            continue
        for case in suite.iter("testcase"):
            seen += 1
            if case.find("failure") is not None or case.find("error") is not None:
                failed.add(f"{case.get('classname', '')}.{case.get('name', '')}")
    return seen, failed


def run_selected(workspace: Path, selection: dict[str, set[str]], mods: list[tuple[str, str]], *,
                 env: dict | None = None, timeout_seconds: int = DEFAULT_GRADLE_TIMEOUT_SECONDS):
    from .fix_verification import SuiteRun

    started = time.time()
    directories = dict(mods)
    arguments: list[str] = []
    result_dirs: list[Path] = []
    for module in sorted(selection):
        task = test_task(workspace, directories[module])
        shutil.rmtree(_results_dir(workspace, directories[module], task), ignore_errors=True)  # never read stale results
        result_dirs.append(_results_dir(workspace, directories[module], task))
        arguments.append(f"{module}:{task}" if module != ":" else task)
        for test_class in sorted(selection[module]):
            arguments += ["--tests", test_class]
    wrapper = workspace / "gradlew"
    if not wrapper.is_file():
        return SuiteRun("gradle", False, None, summary="the project has no gradlew wrapper", seconds=time.time() - started)
    wrapper.chmod(wrapper.stat().st_mode | 0o111)
    java = (env or {}).get("JAVA_HOME")
    command = [str(wrapper), "--no-daemon", "-q", "--continue", *([f"-Dorg.gradle.java.home={java}"] if java else []), *arguments]
    try:
        done = subprocess.run(command, cwd=workspace, env=env, capture_output=True, text=True, timeout=timeout_seconds)
    except subprocess.TimeoutExpired:
        return SuiteRun("gradle", False, None, summary=f"timed out after {timeout_seconds}s", seconds=time.time() - started)
    except OSError as exc:
        return SuiteRun("gradle", False, None, summary=f"could not start gradle: {exc}", seconds=time.time() - started)
    seen, failures = 0, set()
    for directory in result_dirs:
        count, failed = read_results(directory)
        seen += count
        failures |= failed
    if seen and (done.returncode == 0 or failures):
        return SuiteRun("gradle", True, done.returncode, failures, f"{seen} test(s), {len(failures)} failed", time.time() - started)
    lines = [ln.strip() for ln in (done.stderr or done.stdout).splitlines() if ln.strip()]
    wrong = next((lines[i + 1] for i, ln in enumerate(lines[:-1]) if "went wrong" in ln), lines[-1] if lines else "no output")
    return SuiteRun("gradle", False, done.returncode, summary=f"gradle did not produce test results: {wrong}"[:300],
                    seconds=time.time() - started)


# ------------------------------------------------------------------ the verification

def _git(workspace: Path, *args: str, check: bool = True) -> str:
    done = subprocess.run(["git", "-C", str(workspace), *args], capture_output=True, text=True, check=check)
    return done.stdout.strip()


VERIFY_RUNS = int(os.environ.get("CODEY_VERIFY_RUNS", "2") or 2)   # each side is run this many times to expose flaky tests


def run_repeated(workspace: Path, selection, mods, *, env, timeout_seconds, runs: int = VERIFY_RUNS, first=None) -> list:
    """The selected tests run several times; stops early when a run cannot even start."""
    done = [first] if first is not None else []
    while len(done) < max(1, runs):
        done.append(run_selected(workspace, selection, mods, env=env, timeout_seconds=timeout_seconds))
        if not done[-1].ran:
            break
    return done


def combine(runs: list):
    """One SuiteRun from repeated runs.  A test counts as failing only if it failed in every run; tests that failed in
    some runs but not all are flaky.  Returns (suite, flaky tests of this side)."""
    from .fix_verification import SuiteRun

    broken = next((r for r in runs if not r.ran), None)
    if broken is not None:
        return broken, set()
    union = set().union(*(r.failures for r in runs))
    always = set.intersection(*(set(r.failures) for r in runs))
    suite = SuiteRun("gradle", True, max((r.exit_code or 0) for r in runs), always,
                     runs[0].summary + (f" (x{len(runs)} runs)" if len(runs) > 1 else ""), sum(r.seconds for r in runs))
    return suite, union - always


def _drop_flaky(baseline, after, flaky: set):
    if flaky:
        baseline.failures = set(baseline.failures) - flaky
        after.failures = set(after.failures) - flaky
    return baseline, after


COMPILE_ERROR = re.compile(r"^(?:e: |error: )(.+)$", re.MULTILINE)   # kotlinc "e: ..." and kapt/javac "error: ..."
AUTHOR_ATTEMPTS = 2


def compile_task(workspace: Path, directory: str) -> str:
    for name in ("build.gradle.kts", "build.gradle"):
        build_file = workspace / directory / name
        if build_file.is_file():
            text = build_file.read_text(encoding="utf-8", errors="replace")
            if "com.android" in text:
                return "compileDebugKotlin"
            return "compileKotlin" if "kotlin" in text else "compileJava"
    return "compileKotlin"


def compile_check(workspace: Path, files: list[str], mods: list[tuple[str, str]], *, env: dict | None,
                  timeout_seconds: int) -> dict:
    """Does the changed code still compile?  {"status": ok|broken|unknown, "detail": first error / reason}."""
    directories = dict(mods)
    targets: list[str] = []
    for changed in files:
        if not changed.endswith(SOURCE_EXTENSIONS) or is_unit_test_path(changed) or is_device_test_path(changed):
            continue
        module, directory = module_of(changed, mods)
        task = compile_task(workspace, directories.get(module, directory))
        target = f"{module}:{task}" if module != ":" else task
        if target not in targets:
            targets.append(target)
    if not targets:
        return {"status": "ok", "detail": "no compiled source changed"}
    wrapper = workspace / "gradlew"
    if not wrapper.is_file():
        return {"status": "unknown", "detail": "the project has no gradlew wrapper"}
    wrapper.chmod(wrapper.stat().st_mode | 0o111)
    java = (env or {}).get("JAVA_HOME")
    command = [str(wrapper), "--no-daemon", "-q", *([f"-Dorg.gradle.java.home={java}"] if java else []), *targets]
    try:
        done = subprocess.run(command, cwd=workspace, env=env, capture_output=True, text=True, timeout=timeout_seconds)
    except subprocess.TimeoutExpired:
        return {"status": "unknown", "detail": f"compiling timed out after {timeout_seconds}s"}
    except OSError as exc:
        return {"status": "unknown", "detail": f"could not start gradle: {exc}"}
    if done.returncode == 0:
        return {"status": "ok", "detail": "compiled: " + ", ".join(targets)}
    output = (done.stdout or "") + "\n" + (done.stderr or "")
    errors = COMPILE_ERROR.findall(output)
    if errors:
        shown = errors[0].replace("file://" + str(workspace) + "/", "")
        return {"status": "broken", "detail": shown[:300], "errors": len(errors)}
    lines = [ln.strip() for ln in output.splitlines() if ln.strip()]
    wrong = next((lines[i + 1] for i, ln in enumerate(lines[:-1]) if "went wrong" in ln), lines[-1] if lines else "no output")
    return {"status": "unknown", "detail": f"gradle failed before compiling: {wrong}"[:300]}


def _author_regression_test(fixed: Path, files: list[str], mods: list[tuple[str, str]], bug: dict, env: dict | None,
                            timeout_seconds: int, author=None) -> dict:
    """Write, commit and try a regression test.  {"ok": True, path, class, module, after} or {"ok": False, "note"}."""
    from . import test_authoring

    author = author or test_authoring.generate
    sources = [f for f in files if f.endswith(SOURCE_EXTENSIONS) and not is_unit_test_path(f) and not is_device_test_path(f)
               and (fixed / f).is_file()]
    if not sources:
        return {"ok": False, "note": "the fix changed no source file a test could reach"}
    changed = sources[0]
    module, directory = module_of(changed, mods)
    base = _git(fixed, "merge-base", "HEAD", "origin/HEAD", check=False)
    diff = _git(fixed, "diff", base, "HEAD", "--", changed, check=False) if base else ""
    feedback, note = "", "the model produced no usable test"
    for _ in range(AUTHOR_ATTEMPTS):
        made = author(fixed, changed, directory, bug, diff, feedback)
        if not made:
            continue
        relative, content = made
        target = fixed / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        cls = _class_name(fixed, relative)
        after = run_selected(fixed, {module: {cls}}, mods, env=env, timeout_seconds=timeout_seconds)
        if after.ran and not after.failures:
            _git(fixed, "add", "--", relative)
            _git(fixed, "commit", "-q", "-m", f"Add regression test for the fix ({Path(relative).stem})")
            return {"ok": True, "path": relative, "class": cls, "module": module, "after": after}
        feedback = after.summary if not after.ran else "the test fails on the fixed code: " + ", ".join(sorted(after.failures))[:300]
        note = f"the written test did not pass on the fixed code ({feedback[:200]})"
        target.unlink(missing_ok=True)
    return {"ok": False, "note": note}


def verify_fix_gradle(source_workspace: Path, fixed_workspace: Path, patches: list[dict], *,
                      timeout_seconds: int = DEFAULT_GRADLE_TIMEOUT_SECONDS, bug: dict | None = None,
                      author=None) -> dict:
    from .fix_verification import SuiteRun, _verdict, changed_files, judge

    files = changed_files(patches)
    mods = modules(fixed_workspace)
    selection, covered = select_tests(fixed_workspace, files, mods)
    env = gradle_environment()
    seed_missing_artifacts(fixed_workspace, seed_roots(source_workspace))
    authored: dict | None = None
    after = None
    if not selection:
        # Nothing tests this code.  First make sure it at least builds, then try to write the test that would prove it.
        built = compile_check(fixed_workspace, files, mods, env=env, timeout_seconds=timeout_seconds)
        if built["status"] == "broken":
            return _verdict("regressed", False, f"The fix does not compile: {built['detail']}",
                            SuiteRun("gradle", False, None, summary="not run"),
                            SuiteRun("gradle", True, 1, summary=f"{built.get('errors', 1)} compile error(s)"), files, [])
        if built["status"] == "unknown":
            unknown = SuiteRun("gradle", False, None, summary=built["detail"])
            return _verdict("error", False, f"The fix could not be built to check it: {built['detail']}", unknown, unknown, files, [])
        authored = _author_regression_test(fixed_workspace, files, mods, bug or {}, env, timeout_seconds, author)
        if not authored["ok"]:
            nothing = SuiteRun("gradle", True, 0, summary="not run: no unit test reaches the changed files")
            verdict = judge(nothing, nothing, files, [])
            verdict["compiles"] = True
            verdict["reason"] = f"The fix compiles, but no test exercises the changed code, and {authored['note']}."
            verdict["error"] = verdict["reason"]
            return verdict
        files = files + [authored["path"]]
        selection = {authored["module"]: {authored["class"]}}
        covered = [f for f in files if not is_unit_test_path(f)]
        after = authored["after"]
    after_runs = run_repeated(fixed_workspace, selection, mods, env=env, timeout_seconds=timeout_seconds, first=after)
    after, after_flaky = combine(after_runs)

    # Before: base commit plus the fix's own test files, then back to the fix.
    fix_commit = _git(fixed_workspace, "rev-parse", "HEAD")
    branch = _git(fixed_workspace, "rev-parse", "--abbrev-ref", "HEAD")
    base = _git(fixed_workspace, "merge-base", "HEAD", "origin/HEAD", check=False) or _git(fixed_workspace, "rev-parse", "HEAD~1", check=False)
    if not base or base == fix_commit:
        return judge(SuiteRun("gradle", False, None, summary="could not tell which commit the fix was made from"), after, files, covered)
    finish = lambda verdict: _with_authored(verdict, authored)
    test_files = [f for f in files if is_unit_test_path(f) and (fixed_workspace / f).is_file()]
    try:
        _git(fixed_workspace, "checkout", "-q", "--detach", base)
        if test_files:
            _git(fixed_workspace, "checkout", fix_commit, "--", *test_files)
        baseline_runs = run_repeated(fixed_workspace, selection, mods, env=env, timeout_seconds=timeout_seconds)
    finally:
        _git(fixed_workspace, "checkout", "-q", "-f", branch if branch != "HEAD" else fix_commit, check=False)
    baseline, baseline_flaky = combine(baseline_runs)
    flaky = baseline_flaky | after_flaky
    if _git(fixed_workspace, "rev-parse", "HEAD", check=False) != fix_commit:
        return judge(baseline, SuiteRun("gradle", False, None, summary="the fixed clone could not be restored after the baseline run"), files, covered)
    baseline, after = _drop_flaky(baseline, after, flaky)
    if not baseline.ran and after.ran and authored is None:
        # The fix's own tests need code the fix adds, so they cannot even compile on the original.  They show nothing
        # about the bug; try a test of the code that already existed instead.
        modified = [p["file_path"] for p in patches if p.get("operation_type") == "modify"]
        proven = _prove_with_authored_test(fixed_workspace, modified, mods, bug or {}, env, timeout_seconds, author,
                                           base, branch, files, baseline.summary)
        if proven is not None:
            return proven
    verdict = finish(judge(baseline, after, files, covered))
    if flaky:
        verdict["flaky_tests"] = sorted(flaky)
        verdict["reason"] += f" {len(flaky)} test(s) passed in some runs and failed in others and were ignored as flaky."
        verdict["error"] = None if verdict["ok"] else verdict["reason"]
    return verdict


def _prove_with_authored_test(fixed: Path, modified: list[str], mods, bug: dict, env: dict | None, timeout_seconds: int,
                              author, base: str, branch: str, files: list[str], why: str) -> dict | None:
    """Judge the fix by a test Codey writes against the code the fix modified.  None when no such test can be written."""
    from .fix_verification import judge

    authored = _author_regression_test(fixed, modified, mods, bug, env, timeout_seconds, author)
    if not authored["ok"]:
        return None
    selection = {authored["module"]: {authored["class"]}}
    after, after_flaky = combine(run_repeated(fixed, selection, mods, env=env, timeout_seconds=timeout_seconds,
                                              first=authored["after"]))
    fix_commit = _git(fixed, "rev-parse", "HEAD")
    try:
        _git(fixed, "checkout", "-q", "--detach", base)
        _git(fixed, "checkout", fix_commit, "--", authored["path"])
        baseline, baseline_flaky = combine(run_repeated(fixed, selection, mods, env=env, timeout_seconds=timeout_seconds))
    finally:
        _git(fixed, "checkout", "-q", "-f", branch if branch != "HEAD" else fix_commit, check=False)
    if _git(fixed, "rev-parse", "HEAD", check=False) != fix_commit:
        return None
    baseline, after = _drop_flaky(baseline, after, baseline_flaky | after_flaky)
    sources = [f for f in modified if not is_unit_test_path(f)]
    verdict = _with_authored(judge(baseline, after, files + [authored["path"]], sources), authored)
    verdict["reason"] = ("The tests that came with the fix could not run on the original code (" + why[:200]
                         + "), so Codey judged the fix with a test of the existing code instead. " + verdict["reason"])
    verdict["error"] = None if verdict["ok"] else verdict["reason"]
    return verdict


def _with_authored(verdict: dict, authored: dict | None) -> dict:
    if authored and authored.get("ok"):
        verdict["authored_test"] = authored["path"]
        if verdict["verdict"] == "verified":
            verdict["reason"] += f" The test ({authored['path']}) was written by Codey and is part of the fix branch."
        elif verdict["verdict"] in ("no_regression", "unproven"):
            verdict["reason"] += f" Codey's own test ({authored['path']}) passes before and after, so it does not show the bug."
        verdict["error"] = None if verdict["ok"] else verdict["reason"]
    return verdict
