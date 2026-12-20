import subprocess
import textwrap
from pathlib import Path

import pytest

from cody import gradle_runner as gr
from cody.fix_verification import verify_fix

FAKE_GRADLEW = """#!/bin/sh
# Fake Gradle: records that it ran, then writes JUnit XML according to the code it finds.
echo "$@" >> "$(dirname "$0")/gradlew.calls"
out="$(dirname "$0")/app/build/test-results/testDebugUnitTest"
mkdir -p "$out"
case "$*" in *compile*)
  if grep -rq BROKEN "$(dirname "$0")/app/src/main"; then
    echo "e: file://$(dirname "$0")/app/src/main/java/com/x/Other.kt:2:5 Unresolved reference: BROKEN" >&2; exit 1
  fi
  exit 0;;
esac
case "$*" in *--tests*)
  if grep -rq NEWCLASS "$(dirname "$0")/app/src/test" && ! grep -rq "class NEWCLASS" "$(dirname "$0")/app/src/main"; then
    echo "Execution failed for task ':app:compileDebugUnitTestKotlin'." >&2; exit 1
  fi;;
esac
case "$*" in *OtherFixRegressionTest*)
  if grep -q "old" "$(dirname "$0")/app/src/main/java/com/x/Other.kt"; then
    echo '<testsuite><testcase classname="com.x.OtherFixRegressionTest" name="pins"><failure/></testcase></testsuite>' > "$out/TEST-com.x.OtherFixRegressionTest.xml"; exit 1
  fi
  echo '<testsuite><testcase classname="com.x.OtherFixRegressionTest" name="pins"/></testsuite>' > "$out/TEST-com.x.OtherFixRegressionTest.xml"; exit 0;;
esac
case "$*" in *--tests*) ;; *) echo "no --tests given" >&2; exit 2;; esac
if grep -q "a - b" "$(dirname "$0")/app/src/main/java/com/x/Calc.kt"; then
  echo '<testsuite><testcase classname="com.x.CalcTest" name="testAdd"><failure message="x"/></testcase></testsuite>' > "$out/TEST-com.x.CalcTest.xml"
  exit 1
fi
if grep -q "a \\* b" "$(dirname "$0")/app/src/main/java/com/x/Calc.kt"; then
  echo '<testsuite><testcase classname="com.x.CalcTest" name="testAdd"/><testcase classname="com.x.CalcTest" name="testOther"><failure/></testcase></testsuite>' > "$out/TEST-com.x.CalcTest.xml"
  exit 1
fi
echo '<testsuite><testcase classname="com.x.CalcTest" name="testAdd"/></testsuite>' > "$out/TEST-com.x.CalcTest.xml"
"""

CALC = "package com.x\n\nfun add(a: Int, b: Int) = {body}\n"
TEST = textwrap.dedent("""\
    package com.x

    class CalcTest {
        fun testAdd() { add(2, 3) }
    }
    """)


def git(path, *args):
    return subprocess.run(["git", "-C", str(path), *args], capture_output=True, text=True, check=True).stdout.strip()


@pytest.fixture()
def project(tmp_path):
    source = tmp_path / "source"
    (source / "app/src/main/java/com/x").mkdir(parents=True)
    (source / "app/src/test/java/com/x").mkdir(parents=True)
    (source / "settings.gradle.kts").write_text('rootProject.name = "P"\ninclude(":app")\n')
    (source / "app/build.gradle.kts").write_text('plugins { id("com.android.application") }\n')
    (source / "app/src/main/java/com/x/Calc.kt").write_text(CALC.format(body="a - b"))
    (source / "app/src/test/java/com/x/CalcTest.kt").write_text(TEST)
    (source / "gradlew").write_text(FAKE_GRADLEW)
    (source / "gradlew").chmod(0o755)
    (source / ".gitignore").write_text("build/\ngradlew.calls\n")
    git(source, "init", "-q", "-b", "main")
    git(source, "config", "user.email", "t@t"); git(source, "config", "user.name", "t")
    git(source, "add", "."); git(source, "commit", "-qm", "base")
    fixed = tmp_path / "fixed"
    subprocess.run(["git", "clone", "-q", str(source), str(fixed)], check=True)
    git(fixed, "config", "user.email", "c@c"); git(fixed, "config", "user.name", "codey")
    git(fixed, "checkout", "-qb", "fix/1")
    return source, fixed


def commit_fix(fixed, body):
    (fixed / "app/src/main/java/com/x/Calc.kt").write_text(CALC.format(body=body))
    git(fixed, "commit", "-qam", "fix")


PATCHES = [{"file_path": "app/src/main/java/com/x/Calc.kt"}]


def test_modules_tasks_and_class_names(project):
    _, fixed = project
    mods = gr.modules(fixed)
    assert mods == [(":", ""), (":app", "app")]
    assert gr.module_of("app/src/main/java/com/x/Calc.kt", mods) == (":app", "app")
    assert gr.test_task(fixed, "app") == "testDebugUnitTest"
    assert gr.is_unit_test_path("app/src/test/java/com/x/CalcTest.kt")
    assert not gr.is_unit_test_path("app/src/androidTest/java/com/x/CalcTest.kt")
    assert gr._class_name(fixed, "app/src/test/java/com/x/CalcTest.kt") == "com.x.CalcTest"


def test_select_tests_by_class_name_and_skips_device_tests(project):
    _, fixed = project
    mods = gr.modules(fixed)
    (fixed / "app/src/androidTest/java/com/x").mkdir(parents=True)
    (fixed / "app/src/androidTest/java/com/x/CalcInstrumentedTest.kt").write_text("package com.x\nclass CalcInstrumentedTest { fun t() { add(1,1) } }\n")
    selection, covered = gr.select_tests(fixed, ["app/src/main/java/com/x/Calc.kt"], mods)
    assert selection == {":app": {"com.x.CalcTest"}}
    assert covered == ["app/src/main/java/com/x/Calc.kt"]
    none, covered = gr.select_tests(fixed, ["app/src/main/java/com/x/Other.kt"], mods)
    assert none == {} and covered == []


def test_seed_copies_untracked_artifacts_from_a_root(tmp_path):
    workspace, root = tmp_path / "w", tmp_path / "canonical"
    (workspace / "app").mkdir(parents=True)
    (workspace / "app/build.gradle.kts").write_text('dependencies { implementation(files("../lib/build/out/x.aar")) }\n')
    (root / "lib/build/out").mkdir(parents=True)
    (root / "lib/build/out/x.aar").write_bytes(b"aar")
    assert gr.seed_missing_artifacts(workspace, [root]) == ["lib/build/out/x.aar"]
    assert (workspace / "lib/build/out/x.aar").read_bytes() == b"aar"
    assert gr.seed_missing_artifacts(workspace, [root]) == []          # already there
    (workspace / "app/build.gradle.kts").write_text('dependencies { implementation(files("../../escape.aar")) }\n')
    assert gr.seed_missing_artifacts(workspace, [root]) == []          # never writes outside the workspace


def test_read_results_counts_failures_and_ignores_bad_xml(tmp_path):
    (tmp_path / "TEST-a.xml").write_text('<testsuite><testcase classname="A" name="ok"/><testcase classname="A" name="bad"><failure/></testcase><testcase classname="A" name="boom"><error/></testcase></testsuite>')
    (tmp_path / "TEST-b.xml").write_text("not xml")
    assert gr.read_results(tmp_path) == (3, {"A.bad", "A.boom"})
    assert gr.read_results(tmp_path / "missing") == (0, set())


def test_fix_is_verified_when_the_test_fails_before_and_passes_after(project):
    source, fixed = project
    commit_fix(fixed, "a + b")
    result = verify_fix(source, fixed, PATCHES)
    assert result["verdict"] == "verified" and result["ok"], result
    assert result["fixed_tests"] == ["com.x.CalcTest.testAdd"]
    assert result["new_failures"] == []
    # the clone is back on the fix, clean
    assert git(fixed, "rev-parse", "--abbrev-ref", "HEAD") == "fix/1"
    assert git(fixed, "status", "--porcelain") == ""
    assert "a + b" in (fixed / "app/src/main/java/com/x/Calc.kt").read_text()


def test_a_fix_that_breaks_another_test_is_regressed(project):
    source, fixed = project
    commit_fix(fixed, "a * b")
    result = verify_fix(source, fixed, PATCHES)
    assert result["verdict"] == "regressed" and not result["ok"]
    assert result["new_failures"] == ["com.x.CalcTest.testOther"]
    assert git(fixed, "rev-parse", "--abbrev-ref", "HEAD") == "fix/1"


OTHER_PATCHES = [{"file_path": "app/src/main/java/com/x/Other.kt"}]


def uncovered_change(fixed, body="val unrelated = 1"):
    (fixed / "app/src/main/java/com/x/Other.kt").write_text(f"package com.x\n{body}\n")
    git(fixed, "add", "."); git(fixed, "commit", "-qm", "other")


def test_a_change_no_test_reaches_compiles_but_stays_unproven_when_no_test_can_be_written(project):
    source, fixed = project
    uncovered_change(fixed)
    result = gr.verify_fix_gradle(source, fixed, OTHER_PATCHES, bug={"title": "t"}, author=lambda *a: None)
    assert result["verdict"] == "unproven" and not result["ok"] and result["compiles"]
    assert "compiles" in result["reason"] and "no test exercises" in result["reason"]


def test_a_fix_that_does_not_compile_is_regressed_before_anything_else(project):
    source, fixed = project
    uncovered_change(fixed, "val x = BROKEN")
    result = gr.verify_fix_gradle(source, fixed, OTHER_PATCHES, bug={}, author=lambda *a: pytest.fail("must not author"))
    assert result["verdict"] == "regressed" and "does not compile" in result["reason"]
    assert "Unresolved reference" in result["reason"]


def regression_test_author(fixed_dir):
    def author(workspace, changed, module_dir, bug, diff, feedback=""):
        return ("app/src/test/java/com/x/OtherFixRegressionTest.kt",
                "package com.x\n\nclass OtherFixRegressionTest { @org.junit.Test fun pins() {} }\n")
    return author


def test_codey_writes_the_test_that_proves_an_otherwise_untested_fix(project):
    source, fixed = project
    (source / "app/src/main/java/com/x/Other.kt").write_text("package com.x\nval unrelated = old\n")
    git(source, "add", "."); git(source, "commit", "-qm", "old behaviour")
    git(fixed, "pull", "-q", "origin", "main")
    uncovered_change(fixed, "val unrelated = new")
    result = gr.verify_fix_gradle(source, fixed, OTHER_PATCHES, bug={"title": "t"}, author=regression_test_author(fixed))
    assert result["verdict"] == "verified" and result["ok"], result
    assert result["authored_test"].endswith("OtherFixRegressionTest.kt")
    assert "written by Codey" in result["reason"]
    # the test is committed on the fix branch so it ships with the pull request
    assert "OtherFixRegressionTest.kt" in git(fixed, "show", "--stat", "--format=", "HEAD")
    assert git(fixed, "status", "--porcelain") == ""


def test_a_written_test_that_does_not_discriminate_proves_nothing(project):
    source, fixed = project
    uncovered_change(fixed, "val unrelated = new")   # base never said "old", so the test passes both before and after
    result = gr.verify_fix_gradle(source, fixed, OTHER_PATCHES, bug={}, author=regression_test_author(fixed))
    assert result["verdict"] in ("unproven", "no_regression") and not result["ok"]
    assert "does not show the bug" in result["reason"]


def test_a_written_test_that_fails_on_the_fix_is_discarded(project):
    source, fixed = project
    uncovered_change(fixed, "val unrelated = old")   # "fixed" code still says old: the test fails on it
    result = gr.verify_fix_gradle(source, fixed, OTHER_PATCHES, bug={}, author=regression_test_author(fixed))
    assert result["verdict"] == "unproven" and not result["ok"]
    assert "did not pass on the fixed code" in result["reason"]
    assert not (fixed / "app/src/test/java/com/x/OtherFixRegressionTest.kt").exists()


def test_a_new_test_added_by_the_fix_is_present_in_the_baseline(project):
    source, fixed = project
    (fixed / "app/src/test/java/com/x/NewTest.kt").write_text("package com.x\nclass NewTest { fun t() { add(1, 1) } }\n")
    commit_fix(fixed, "a + b")
    git(fixed, "add", "."); git(fixed, "commit", "-qm", "test", "--allow-empty")
    patches = PATCHES + [{"file_path": "app/src/test/java/com/x/NewTest.kt"}]
    gr.verify_fix_gradle(source, fixed, patches)
    calls = (fixed / "gradlew.calls").read_text().splitlines()
    assert len(calls) == 2 * gr.VERIFY_RUNS and all("com.x.NewTest" in c and "com.x.CalcTest" in c for c in calls)


def test_a_build_that_produces_no_results_is_an_error_not_a_pass(project):
    source, fixed = project
    (fixed / "gradlew").write_text("#!/bin/sh\necho 'FAILURE: Build failed' >&2\necho '* What went wrong:' >&2\necho 'compile error in Calc.kt' >&2\nexit 1\n")
    git(fixed, "commit", "-qam", "break build")
    commit_fix(fixed, "a + b")
    result = verify_fix(source, fixed, PATCHES)
    assert result["verdict"] == "error" and not result["ok"]
    assert "compile error" in result["reason"]


def test_kapt_and_javac_errors_count_as_compile_errors(project, monkeypatch):
    _, fixed = project
    (fixed / "gradlew").write_text("#!/bin/sh\necho 'error: ModuleProcessingStep was unable to process X because Y could not be resolved.' >&2\nexit 1\n")
    (fixed / "gradlew").chmod(0o755)
    out = gr.compile_check(fixed, ["app/src/main/java/com/x/Calc.kt"], gr.modules(fixed), env=None, timeout_seconds=60)
    assert out["status"] == "broken" and "could not be resolved" in out["detail"]


def scripted_runs(monkeypatch, runs):
    from cody.fix_verification import SuiteRun
    queue = [SuiteRun("gradle", True, 1 if failing else 0, set(failing), "n tests") for failing in runs]
    monkeypatch.setattr(gr, "run_selected", lambda *a, **k: queue.pop(0))
    monkeypatch.setattr(gr, "VERIFY_RUNS", 2)


def test_a_test_that_fails_in_only_some_runs_is_flaky_and_never_counts_as_fixed(project, monkeypatch):
    source, fixed = project
    commit_fix(fixed, "a + b")
    # after-runs first (the fix), then baseline runs: A always failed before; B failed once before
    scripted_runs(monkeypatch, [[], [], ["A", "B"], ["A"]])
    result = gr.verify_fix_gradle(source, fixed, PATCHES)
    assert result["verdict"] == "verified" and result["fixed_tests"] == ["A"]
    assert result["flaky_tests"] == ["B"] and "flaky" in result["reason"]


def test_a_difference_that_is_only_flakiness_proves_nothing(project, monkeypatch):
    source, fixed = project
    commit_fix(fixed, "a + b")
    scripted_runs(monkeypatch, [[], [], ["B"], []])           # B failed in one baseline run only
    result = gr.verify_fix_gradle(source, fixed, PATCHES)
    assert result["verdict"] == "no_regression" and not result["ok"] and result["fixed_tests"] == []


def test_a_test_that_fails_after_the_fix_in_only_some_runs_is_not_a_regression(project, monkeypatch):
    source, fixed = project
    commit_fix(fixed, "a + b")
    scripted_runs(monkeypatch, [["C"], [], [], []])
    result = gr.verify_fix_gradle(source, fixed, PATCHES)
    assert result["new_failures"] == [] and result["flaky_tests"] == ["C"]


def test_a_fix_whose_own_tests_cannot_run_on_the_original_is_judged_by_a_test_of_the_old_code(project):
    source, fixed = project
    (source / "app/src/main/java/com/x/Other.kt").write_text("package com.x\nval unrelated = old\n")
    git(source, "add", "."); git(source, "commit", "-qm", "old behaviour")
    git(fixed, "pull", "-q", "origin", "main")
    (fixed / "app/src/main/java/com/x/Other.kt").write_text("package com.x\nval unrelated = new\n")
    (fixed / "app/src/main/java/com/x/Helper.kt").write_text("package com.x\nclass NEWCLASS\n")
    (fixed / "app/src/test/java/com/x/NewClassTest.kt").write_text("package com.x\nclass NewClassTest { fun t() { NEWCLASS(); add(1, 1) } }\n")
    git(fixed, "add", "."); git(fixed, "commit", "-qm", "fix and new class")
    patches = [{"file_path": "app/src/main/java/com/x/Other.kt", "operation_type": "modify"},
               {"file_path": "app/src/main/java/com/x/Helper.kt", "operation_type": "create"},
               {"file_path": "app/src/test/java/com/x/NewClassTest.kt", "operation_type": "create"}]
    # the tests that came with the fix reach it through the helper's name; without the fix they cannot compile
    result = gr.verify_fix_gradle(source, fixed, patches, bug={"title": "t"}, author=regression_test_author(fixed))
    assert result["verdict"] == "verified" and result["ok"], result
    assert "could not run on the original code" in result["reason"]
    assert result["authored_test"].endswith("OtherFixRegressionTest.kt")
    assert git(fixed, "status", "--porcelain") == "" and git(fixed, "rev-parse", "--abbrev-ref", "HEAD") == "fix/1"
