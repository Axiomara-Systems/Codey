from tests.test_agent import edit, make, repo  # noqa: F401  (repo is a fixture)

TEST_PATH = "app/src/test/java/x/CoreTest.kt"
CREATE_TEST = (f'<tool name="create_file" path="{TEST_PATH}"><content>package x\nclass CoreTest {{ fun t() {{ bind() }} }}</content></tool>')
FIX = edit("Stub()", "Real()")


class FakeTester:
    """A test runner whose answer depends on whether the source was changed, like a real test of a bug."""

    def __init__(self, *answers):
        self.answers, self.calls = list(answers), []

    def __call__(self, files, paths):
        self.calls.append((sorted(files), paths))
        return self.answers.pop(0)


FAILED = {"status": "failed", "failures": ["x.CoreTest.t"], "detail": "1 failed"}
PASSED = {"status": "passed", "detail": "1 passed"}
BROKEN = {"status": "broken", "detail": "cannot compile"}


def agent(repo, tmp_path, *answers):
    a, _ = make(repo, tmp_path, tester=FakeTester(*answers), episodes=False)
    return a


def test_source_is_refused_until_the_bug_has_been_shown(repo, tmp_path):
    a = agent(repo, tmp_path, FAILED)
    assert a.tool_edit({"path": "app/src/main/java/x/Core.kt"}, "<old>Stub()</old><new>Real()</new>").startswith("error: show the bug first")
    assert a.tool_create_file({"path": TEST_PATH}, "<content>package x\nclass CoreTest</content>").startswith("created")   # tests are allowed
    assert a.tool_test({}, "").startswith("the test fails on the unchanged code")
    assert a.tool_edit({"path": "app/src/main/java/x/Core.kt"}, "<old>Stub()</old><new>Real()</new>").startswith("edited")


def test_a_test_that_passes_on_the_unchanged_code_does_not_show_the_bug(repo, tmp_path):
    a = agent(repo, tmp_path, PASSED)
    a.tool_create_file({"path": TEST_PATH}, "<content>package x\nclass CoreTest</content>")
    assert "does not show the bug" in a.tool_test({}, "")
    assert a.reproduced == ""
    assert a.tool_edit({"path": "app/src/main/java/x/Core.kt"}, "<old>Stub()</old><new>Real()</new>").startswith("error")


def test_a_test_that_does_not_build_is_reported_as_such(repo, tmp_path):
    a = agent(repo, tmp_path, BROKEN)
    a.tool_create_file({"path": TEST_PATH}, "<content>package x\nclass CoreTest</content>")
    reply = a.tool_test({}, "")
    assert "did not build" in reply and a.reproduced == ""


def test_done_needs_the_failing_test_then_the_fix_then_the_passing_test(repo, tmp_path):
    a = agent(repo, tmp_path, FAILED, PASSED)
    a.tool_create_file({"path": TEST_PATH}, "<content>package x\nclass CoreTest</content>")
    a.tool_test({}, "")
    a.tool_edit({"path": "app/src/main/java/x/Core.kt"}, "<old>Stub()</old><new>Real()</new>")
    a.tool_check({}, "")
    assert "run test on your latest changes" in a.tool_done({}, "fixed")
    assert a.tool_test({}, "").startswith("the test passes with your change")
    assert a.tool_done({}, "fixed") == "submitted" and a.outcome["reproduced"] == "reproduced"


def test_changing_the_code_again_requires_another_passing_run(repo, tmp_path):
    a = agent(repo, tmp_path, FAILED, PASSED)
    a.tool_create_file({"path": TEST_PATH}, "<content>package x\nclass CoreTest</content>")
    a.tool_test({}, "")
    a.tool_edit({"path": "app/src/main/java/x/Core.kt"}, "<old>Stub()</old><new>Real()</new>")
    a.tool_test({}, "")
    a.tool_edit({"path": "app/src/main/java/x/Core.kt"}, "<old>other()</old><new>another()</new>")
    a.tool_check({}, "")
    assert a.tool_done({}, "x").startswith("error: run test")


def test_a_fix_that_leaves_the_test_failing_is_not_accepted(repo, tmp_path):
    a = agent(repo, tmp_path, FAILED, FAILED)
    a.tool_create_file({"path": TEST_PATH}, "<content>package x\nclass CoreTest</content>")
    a.tool_test({}, "")
    a.tool_edit({"path": "app/src/main/java/x/Core.kt"}, "<old>Stub()</old><new>Real()</new>")
    assert a.tool_test({}, "").startswith("still failing")
    a.tool_check({}, "")
    assert a.tool_done({}, "x").startswith("error: run test")


def test_a_test_weakened_until_it_passes_on_the_unchanged_code_is_caught(repo, tmp_path):
    a = agent(repo, tmp_path, FAILED, PASSED)
    a.tool_create_file({"path": TEST_PATH}, "<content>package x\nclass CoreTest</content>")
    a.tool_test({}, "")
    a.tool_edit({"path": TEST_PATH}, "<old>class CoreTest</old><new>class CoreTest // weaker</new>")   # tests stay editable
    assert "no longer shows the bug" in a.tool_test({}, "")
    assert a.reproduced == ""


def test_the_escape_hatch_lets_source_change_and_is_reported(repo, tmp_path):
    a = agent(repo, tmp_path)
    assert a.tool_no_unit_test({}, "short").startswith("error")
    assert a.tool_no_unit_test({}, "the microphone cannot be exercised in a JVM test").startswith("noted")
    assert a.tool_edit({"path": "app/src/main/java/x/Core.kt"}, "<old>Stub()</old><new>Real()</new>").startswith("edited")
    a.tool_check({}, "")
    assert a.tool_done({}, "rebound") == "submitted"
    assert "not reproduced by a unit test: the microphone" in a.outcome["summary"] and a.outcome["reproduced"] == "waived"


def test_documents_are_never_gated(repo, tmp_path):
    (repo / "CHANGE_LOG.md").write_text("# Change Log\n")
    a = agent(repo, tmp_path)
    assert a.tool_edit({"path": "CHANGE_LOG.md"}, "<old># Change Log</old><new># Change Log\n\n- x</new>").startswith("edited")


def test_no_tester_means_no_workflow(repo, tmp_path):
    a, _ = make(repo, tmp_path, episodes=False)
    assert a.tester is None
    assert a.tool_edit({"path": "app/src/main/java/x/Core.kt"}, "<old>Stub()</old><new>Real()</new>").startswith("edited")
    assert a.tool_test({}, "").startswith("this project has no unit-test runner")
