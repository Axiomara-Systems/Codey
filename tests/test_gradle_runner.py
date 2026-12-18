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


def test_a_change_no_test_reaches_is_unproven_and_gradle_is_never_run(project):
    source, fixed = project
    (fixed / "app/src/main/java/com/x/Other.kt").write_text("package com.x\nval unrelated = 1\n")
    git(fixed, "add", "."); git(fixed, "commit", "-qm", "other")
    result = verify_fix(source, fixed, [{"file_path": "app/src/main/java/com/x/Other.kt"}])
    assert result["verdict"] == "unproven" and not result["ok"]
    assert not (fixed / "gradlew.calls").exists()


def test_a_new_test_added_by_the_fix_is_present_in_the_baseline(project):
    source, fixed = project
    (fixed / "app/src/test/java/com/x/NewTest.kt").write_text("package com.x\nclass NewTest { fun t() { add(1, 1) } }\n")
    commit_fix(fixed, "a + b")
    git(fixed, "add", "."); git(fixed, "commit", "-qm", "test", "--allow-empty")
    patches = PATCHES + [{"file_path": "app/src/test/java/com/x/NewTest.kt"}]
    gr.verify_fix_gradle(source, fixed, patches)
    calls = (fixed / "gradlew.calls").read_text().splitlines()
    assert len(calls) == 2 and all("com.x.NewTest" in c and "com.x.CalcTest" in c for c in calls)


def test_a_build_that_produces_no_results_is_an_error_not_a_pass(project):
    source, fixed = project
    (fixed / "gradlew").write_text("#!/bin/sh\necho 'FAILURE: Build failed' >&2\necho '* What went wrong:' >&2\necho 'compile error in Calc.kt' >&2\nexit 1\n")
    git(fixed, "commit", "-qam", "break build")
    commit_fix(fixed, "a + b")
    result = verify_fix(source, fixed, PATCHES)
    assert result["verdict"] == "error" and not result["ok"]
    assert "compile error" in result["reason"]
