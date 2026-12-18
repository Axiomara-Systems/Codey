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
