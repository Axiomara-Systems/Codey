from pathlib import Path

from cody.agent import PatchAgent, TURN
from cody.project_docs import list_documents, load_rules, project_context


def make_repo(tmp_path: Path) -> Path:
    (tmp_path / "AGENTS.md").write_text("# AGENTS.md\n\nNever run git clean.\nUpdate CHANGE_LOG.md.\n")
    (tmp_path / "AGENTS_READ_ME_FIRST.md").write_text("# Read first\n\nRead [`PROJECT_PLAN.md`](PROJECT_PLAN.md).\n")
    (tmp_path / "PROJECT_PLAN.md").write_text("# Project plan\n\nSlice 4 next.\n")
    (tmp_path / "TEST_LOG.md").write_text("# Test log\n")
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "notes.md").write_text("# Notes\n")
    return tmp_path


def test_rules_are_loaded_in_full(tmp_path):
    repo = make_repo(tmp_path)
    assert "Never run git clean." in load_rules(repo)


def test_documents_list_marks_required_reading_first(tmp_path):
    repo = make_repo(tmp_path)
    lines = list_documents(repo).splitlines()
    assert lines[0].startswith("- AGENTS_READ_ME_FIRST.md") and "required reading" in lines[0]
    assert lines[1].startswith("- PROJECT_PLAN.md") and "required reading" in lines[1]
    assert "required reading" not in next(line for line in lines if "TEST_LOG.md" in line)
    assert any("docs/notes.md" in line for line in lines)
    assert not any(line.startswith("- AGENTS.md") for line in lines)


def test_project_without_documents_adds_nothing(tmp_path):
    assert project_context(tmp_path) == ""


def test_long_rules_are_cut_with_a_pointer(tmp_path):
    (tmp_path / "AGENTS.md").write_text("x" * 20_000)
    assert "read it with read_file" in load_rules(tmp_path)


def test_agent_prompt_has_rules_between_tools_and_report(tmp_path):
    repo = make_repo(tmp_path)
    agent = PatchAgent(repo, client=object(), index=False, checker=lambda files: {})
    prompt = agent._prompt("Mic broken", "Tap does nothing")
    assert prompt.index("<tool name=\"search\"") < prompt.index("Never run git clean.") < prompt.index(TURN)
    assert prompt.endswith("Tap does nothing")


def test_required_changelog_is_the_one_the_rules_name(tmp_path):
    from cody.project_docs import required_changelog
    (tmp_path / "AGENTS.md").write_text("Update [`CHANGE_LOG.md`](CHANGE_LOG.md) with changes.")
    assert required_changelog(tmp_path) == ""            # named but absent
    (tmp_path / "CHANGE_LOG.md").write_text("# Change Log\n")
    assert required_changelog(tmp_path) == "CHANGE_LOG.md"
    (tmp_path / "AGENTS.md").write_text("Be careful.")
    assert required_changelog(tmp_path) == ""            # rules say nothing about it


def _agent_with_change(repo: Path) -> PatchAgent:
    agent = PatchAgent(repo, client=object(), index=False, checker=lambda files: {"status": "ok"})
    (repo / "a.py").write_text("x = 1\n")
    agent.tool_edit({"path": "a.py"}, "<old>x = 1</old><new>x = 2</new>")
    agent.tool_check({}, "")
    return agent


def test_done_is_refused_without_the_change_log_entry(tmp_path):
    (tmp_path / "AGENTS.md").write_text("Update CHANGE_LOG.md.")
    (tmp_path / "CHANGE_LOG.md").write_text("# Change Log\n\nold\n")
    agent = _agent_with_change(tmp_path)
    assert "CHANGE_LOG.md" in agent.tool_done({}, "fixed")
    assert agent.outcome == {}
    agent.tool_edit({"path": "CHANGE_LOG.md"}, "<old># Change Log</old><new># Change Log\n\n- fixed x</new>")
    agent.tool_check({}, "")
    assert agent.tool_done({}, "fixed") == "submitted"


def test_change_log_reminder_gives_way_after_three_refusals(tmp_path):
    (tmp_path / "AGENTS.md").write_text("Update CHANGE_LOG.md.")
    (tmp_path / "CHANGE_LOG.md").write_text("# Change Log\n")
    agent = _agent_with_change(tmp_path)
    assert [agent.tool_done({}, "fixed").startswith("error") for _ in range(3)] == [True, True, True]
    assert agent.tool_done({}, "fixed") == "submitted"


def test_no_rules_no_change_log_demand(tmp_path):
    agent = _agent_with_change(tmp_path)
    assert agent.tool_done({}, "fixed") == "submitted"
