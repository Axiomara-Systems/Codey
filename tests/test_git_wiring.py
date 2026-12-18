"""Workspace wiring: source and task folders come from the environment, and forks follow the source's branch."""
import importlib
import json
import subprocess
from pathlib import Path

import pytest

from cody import git as cody_git


def _git(cwd, *args):
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)


def _make_repo(path: Path, branch: str) -> Path:
    path.mkdir(parents=True)
    _git(path, "init", "-b", branch)
    _git(path, "config", "user.email", "t@example.com")
    _git(path, "config", "user.name", "t")
    (path / "a.txt").write_text("one\n")
    _git(path, "add", ".")
    _git(path, "commit", "-m", "init")
    return path


@pytest.fixture
def reloaded(monkeypatch, tmp_path):
    """Reload cody.git with a clean environment, then restore it afterwards."""
    monkeypatch.delenv("CODEY_KNOWN_REPOS", raising=False)
    monkeypatch.setenv("CODEY_SOURCES_DIR", str(tmp_path / "sources"))
    monkeypatch.setenv("CODEY_WORKSPACES_DIR", str(tmp_path / "tasks"))
    module = importlib.reload(cody_git)
    yield module
    monkeypatch.undo()
    importlib.reload(cody_git)


def test_known_repos_default_to_reference_clones(reloaded, tmp_path):
    repos = reloaded.KNOWN_REPOS
    assert repos["alfred"] == str(tmp_path / "sources" / "alfred")
    assert repos["orty"] == str(tmp_path / "sources" / "orty")
    assert repos["codey"] == str(tmp_path / "sources" / "Codey")
    assert reloaded.CODEY_WORKSPACES_DIR == tmp_path / "tasks"


def test_known_repos_can_be_overridden_by_json(monkeypatch, tmp_path):
    monkeypatch.setenv("CODEY_SOURCES_DIR", str(tmp_path / "sources"))
    monkeypatch.setenv("CODEY_KNOWN_REPOS", json.dumps({"Alfred": "/srv/alfred", "extra": "/srv/extra"}))
    module = importlib.reload(cody_git)
    try:
        assert module.KNOWN_REPOS["alfred"] == "/srv/alfred"
        assert module.KNOWN_REPOS["extra"] == "/srv/extra"
        assert module.KNOWN_REPOS["orty"].endswith("/orty")
    finally:
        monkeypatch.undo()
        importlib.reload(cody_git)


def test_task_workspace_forks_from_the_source_branch_not_main(reloaded, tmp_path):
    source = _make_repo(tmp_path / "sources" / "alfred", "speech-stack/server-canonical")
    ws = reloaded.GitWorkspace.create_from_source("alfred", bug_id="B1", task_id="T1234567890")
    assert ws.workspace_path == tmp_path / "tasks" / "alfred"
    assert ws.base_branch == "speech-stack/server-canonical"
    result = ws.create_fix_branch()
    assert result.ok, result.error
    assert result.branch_name == "fix/B1-T1234567"
    # the source reference clone is untouched
    head = subprocess.run(["git", "branch", "--show-current"], cwd=source, capture_output=True, text=True).stdout.strip()
    assert head == "speech-stack/server-canonical"


def test_main_is_kept_when_it_exists(reloaded, tmp_path):
    _make_repo(tmp_path / "sources" / "orty", "main")
    ws = reloaded.GitWorkspace.create_from_source("orty", bug_id="B2", task_id="T2222222222")
    assert ws.base_branch == "main"


def test_patch_generator_finds_files_the_report_names(tmp_path):
    from cody.llm_patches import PatchGeneratorLLM

    (tmp_path / "demo").mkdir()
    (tmp_path / "demo" / "labels.py").write_text("def minutes_label(m):\n    return f'{m} minutes'\n")
    (tmp_path / "demo" / "other.py").write_text("x = 1\n")
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_labels.py").write_text("def test_it(): pass\n")
    gen = PatchGeneratorLLM(workspace_path=tmp_path)
    assert gen._files_from_bug_text("The function is demo/labels.py and it prints a wrong word")[0] == "demo/labels.py"
    # no path named: falls back to quoted phrases and word overlap, never test files
    assert gen._files_from_bug_text("labels print '{m} minutes' wrongly")[0] == "demo/labels.py"


def test_patch_generator_uses_configured_model(tmp_path):
    from cody import llm_patches

    gen = llm_patches.PatchGeneratorLLM(workspace_path=tmp_path)
    assert gen.model == llm_patches.DEFAULT_SETTINGS.primary_model
    assert llm_patches.PatchGeneratorLLM(workspace_path=tmp_path, model="x:y").model == "x:y"


def test_modify_replaces_only_the_named_snippet(tmp_path):
    from cody import patches

    (tmp_path / "m.py").write_text("def f(n):\n    return f'{n} minutes'\n\n\ndef g():\n    return 2\n")
    result = patches.apply_patches(
        str(tmp_path),
        [{"operation_type": "modify", "file_path": "m.py",
          "old_content": "    return f'{n} minutes'",
          "new_content": "    return f'{n} minute' if n == 1 else f'{n} minutes'"}],
        allowed_roots=[tmp_path],
    )
    assert result["ok"], result
    text = (tmp_path / "m.py").read_text()
    assert "def g():\n    return 2\n" in text and "n == 1" in text and text.startswith("def f(n):")


def test_modify_with_unmatched_snippet_is_refused_and_leaves_the_file(tmp_path):
    from cody import patches

    (tmp_path / "m.py").write_text("x = 1\n")
    result = patches.apply_patches(
        str(tmp_path),
        [{"operation_type": "modify", "file_path": "m.py", "old_content": "y = 2", "new_content": "y = 3"}],
        allowed_roots=[tmp_path],
    )
    assert not result["ok"]
    assert result["results"][0]["error"] == "old_content_not_found"
    assert (tmp_path / "m.py").read_text() == "x = 1\n"
