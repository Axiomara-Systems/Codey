import shutil
from pathlib import Path

from cody import fix_verification as fv

BUGGY = "def add(a, b):\n    return a - b\n"
FIXED = "def add(a, b):\n    return a + b\n"
TESTS = "from calc import add\n\ndef test_add():\n    assert add(2, 3) == 5\n\ndef test_zero():\n    assert add(0, 0) == 0\n"


def project(root: Path, source: str = BUGGY, tests: str = TESTS) -> Path:
    root.mkdir(parents=True)
    (root / "calc.py").write_text(source)
    (root / "test_calc.py").write_text(tests)
    (root / "conftest.py").write_text("import sys, pathlib\nsys.path.insert(0, str(pathlib.Path(__file__).parent))\n")
    return root


def clone(src: Path, dst: Path, source: str) -> Path:
    shutil.copytree(src, dst)
    (dst / "calc.py").write_text(source)
    return dst


def run(tmp_path, fixed_source, patches=({"file_path": "calc.py"},), tests=TESTS):
    source = project(tmp_path / "src", tests=tests)
    fixed = clone(source, tmp_path / "fixed", fixed_source)
    return fv.verify_fix(source, fixed, list(patches), timeout_seconds=120)


def test_a_fix_that_turns_a_failing_test_green_is_verified(tmp_path):
    result = run(tmp_path, FIXED)
    assert result["verdict"] == "verified" and result["ok"] is True
    assert result["fixed_tests"] == ["test_calc.py::test_add"] and result["new_failures"] == []


def test_a_patch_that_changes_nothing_the_bug_depends_on_is_not_verified(tmp_path):
    result = run(tmp_path, BUGGY + "\n# comment\n")
    assert result["ok"] is False and result["verdict"] == "no_regression"  # calc.py has test_calc.py, but nothing showed the bug


def test_a_fix_that_breaks_a_passing_test_is_regressed_even_if_it_fixes_the_bug(tmp_path):
    result = run(tmp_path, "def add(a, b):\n    return 5 if (a, b) == (2, 3) else 1\n")
    assert result["verdict"] == "regressed" and result["ok"] is False
    assert result["new_failures"] == ["test_calc.py::test_zero"]


def test_failures_that_were_already_there_are_not_blamed_on_the_patch(tmp_path):
    result = run(tmp_path, BUGGY, tests=TESTS + "\ndef test_old():\n    assert False\n")
    assert result["new_failures"] == [] and result["ok"] is False


def test_changed_code_with_no_tests_is_unproven(tmp_path):
    source = project(tmp_path / "src", tests="def test_x():\n    assert True\n")
    fixed = clone(source, tmp_path / "fixed", FIXED)
    result = fv.verify_fix(source, fixed, [{"file_path": "calc.py"}], timeout_seconds=120)
    assert result["verdict"] == "unproven" and result["ok"] is False


def test_a_project_the_method_cannot_run_is_never_called_verified(tmp_path):
    source = tmp_path / "android"
    source.mkdir()
    (source / "gradlew").write_text("")
    fixed = tmp_path / "android-fixed"
    shutil.copytree(source, fixed)
    result = fv.verify_fix(source, fixed, [{"file_path": "App.kt"}])
    # Gradle projects are judged by gradle_runner now; with no unit test reaching the change nothing is proven
    assert result["ok"] is False and result["verdict"] == "unproven"
    assert "no unit test reaches" in result["after"]["summary"]


def test_a_suite_that_cannot_start_on_the_fixed_code_is_an_error_not_a_pass(tmp_path):
    result = run(tmp_path, "def add(:\n")  # syntax error: collection fails
    assert result["verdict"] == "error" and result["ok"] is False


def test_judge_without_a_baseline_never_proves_anything():
    after = fv.SuiteRun("pytest", True, 0)
    baseline = fv.SuiteRun("pytest", False, None, summary="timed out")
    assert fv.judge(baseline, after, ["a.py"], ["a.py"])["verdict"] == "unproven"
