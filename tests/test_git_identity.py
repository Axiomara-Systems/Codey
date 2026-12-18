import subprocess

from cody.git import GitWorkspace


def ident(path):
    return [subprocess.run(["git", "-C", str(path), "config", "--get", k], capture_output=True, text=True).stdout.strip()
            for k in ("user.name", "user.email")]


def test_identity_comes_from_env_then_global_then_placeholder(tmp_path, monkeypatch):
    repo = tmp_path / "r"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    home = tmp_path / "home"
    home.mkdir()
    (home / ".gitconfig").write_text("[user]\n\tname = Global Name\n\temail = global@example.test\n")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("CODEY_GIT_EMAIL", raising=False)
    monkeypatch.delenv("CODEY_GIT_NAME", raising=False)
    GitWorkspace._configure_git_identity(repo)
    assert ident(repo) == ["Global Name", "global@example.test"]
    monkeypatch.setenv("CODEY_GIT_EMAIL", "env@example.test")
    GitWorkspace._configure_git_identity(repo)
    assert ident(repo) == ["Global Name", "env@example.test"]
    (home / ".gitconfig").write_text("")
    monkeypatch.delenv("CODEY_GIT_EMAIL")
    GitWorkspace._configure_git_identity(repo)
    assert ident(repo) == ["Codey", "codey@local"]
