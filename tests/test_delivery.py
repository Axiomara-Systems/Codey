import subprocess
from pathlib import Path

from cody import delivery


def git(path, *args):
    return subprocess.run(["git", "-C", str(path), *args], capture_output=True, text=True, check=True).stdout.strip()


def make_chain(tmp_path):
    canonical = tmp_path / "canonical"
    canonical.mkdir()
    git(canonical, "init", "-q", "-b", "main")
    git(canonical, "config", "user.email", "t@t"); git(canonical, "config", "user.name", "t")
    (canonical / "a.py").write_text("x = 1\n")
    git(canonical, "add", "."); git(canonical, "commit", "-qm", "init")
    reference = tmp_path / "reference"
    subprocess.run(["git", "clone", "-q", str(canonical), str(reference)], check=True)
    isolated = tmp_path / "isolated"
    subprocess.run(["git", "clone", "-q", str(reference), str(isolated)], check=True)
    git(isolated, "config", "user.email", "c@c"); git(isolated, "config", "user.name", "codey")
    git(isolated, "checkout", "-qb", "fix/bug-12345678")
    (isolated / "a.py").write_text("x = 2\n")
    git(isolated, "commit", "-qam", "Fix bug: x\n\nCodey task: abcdef123456")
    return canonical, reference, isolated


RESULT = {"verdict": "verified", "reason": "1 test fixed", "fixed_tests": ["tests/test_a.py::test_x"],
          "changed_files": ["a.py"]}


def test_branch_name():
    assert delivery.branch_name("abcdef123456", "Crash on Start!") == "codey/fix-abcdef12-crash-on-start"
    assert delivery.branch_name("abcdef123456") == "codey/fix-abcdef12"


def test_delivers_branch_with_evidence_and_leaves_main_alone(tmp_path):
    canonical, reference, isolated = make_chain(tmp_path)
    main_before = git(canonical, "rev-parse", "main")
    out = delivery.deliver(isolated, reference, task_id="abcdef123456", title="Crash on start",
                           result=RESULT, bundle_dir=tmp_path / "b")
    assert out["ok"], out
    assert out["remote"] == str(canonical)
    assert git(canonical, "rev-parse", "main") == main_before
    msg = git(canonical, "log", "-1", "--format=%B", out["branch"])
    assert "Verification: verified - 1 test fixed" in msg and "Fixed tests: tests/test_a.py::test_x" in msg
    assert msg.count("Codey task:") == 1
    assert git(canonical, "show", f"{out['branch']}:a.py") == "x = 2"


def test_failed_push_saves_a_bundle(tmp_path):
    canonical, reference, isolated = make_chain(tmp_path)
    out = delivery.deliver(isolated, reference, task_id="abcdef123456", title="t", result=RESULT,
                           bundle_dir=tmp_path / "b", remote=str(tmp_path / "does-not-exist"))
    assert not out["ok"] and out["error"]
    assert Path(out["bundle"]).is_file()
    subprocess.run(["git", "bundle", "verify", out["bundle"]], cwd=reference, check=True, capture_output=True)


def test_nothing_to_deliver_and_never_raises(tmp_path):
    canonical, reference, isolated = make_chain(tmp_path)
    git(isolated, "reset", "-q", "--hard", "HEAD~1")
    out = delivery.deliver(isolated, reference, task_id="abcdef123456", title="t", result=RESULT, bundle_dir=tmp_path / "b")
    assert not out["ok"] and "no commits" in out["error"]
    out = delivery.deliver(tmp_path / "nope", tmp_path / "nope2", task_id="x", title="", result={}, bundle_dir=tmp_path / "b")
    assert not out["ok"] and out["error"]


def _store_with_task(tmp_path):
    from cody.tasks import TaskStore
    store = TaskStore(tmp_path / "tasks")
    created = store.create_task({"task_type": "bug_report", "source_product": "alfred",
                                 "title": "Crash on start", "requested_by_client_id": "c1"})
    return store, created["task_id"]


def test_task_store_records_delivery_and_keeps_status(tmp_path):
    canonical, reference, isolated = make_chain(tmp_path)
    store, task_id = _store_with_task(tmp_path)
    task = store._read_task(task_id)
    from dataclasses import asdict, replace
    from cody.tasks import CodeyTask
    store._write_task(CodeyTask(**{**asdict(task), "status": "completed", "status_reason": "1 test fixed."}))
    out = store._deliver_verified_fix(store._read_task(task_id), reference, isolated, RESULT)
    assert out["ok"]
    after = store._read_task(task_id)
    assert after.status == "completed" and "Delivered as branch codey/fix-" in after.status_reason
    assert store.get_artifact(task_id, "delivery")["payload"]["ok"] is True
    assert any(e["event_type"] == "FIX_DELIVERED" for e in store.list_events(task_id))


def test_task_store_reports_failed_delivery_without_unverifying(tmp_path):
    canonical, reference, isolated = make_chain(tmp_path)
    git(reference, "remote", "set-url", "origin", str(tmp_path / "gone"))
    store, task_id = _store_with_task(tmp_path)
    from dataclasses import asdict
    from cody.tasks import CodeyTask
    task = store._read_task(task_id)
    store._write_task(CodeyTask(**{**asdict(task), "status": "completed", "status_reason": "ok."}))
    out = store._deliver_verified_fix(store._read_task(task_id), reference, isolated, RESULT)
    assert not out["ok"] and out["bundle"]
    after = store._read_task(task_id)
    assert after.status == "completed" and "not delivered" in after.status_reason
    assert any(e["event_type"] == "FIX_DELIVERY_FAILED" for e in store.list_events(task_id))


def test_github_slug_and_https_conversion():
    assert delivery.github_slug("git@github.com:ortluk-hub/Alfred.git") == "ortluk-hub/Alfred"
    assert delivery.github_slug("https://github.com/ortluk-hub/Codey.git") == "ortluk-hub/Codey"
    assert delivery.github_slug("https://user@github.com/o/r") == "o/r"
    assert delivery.github_slug("/home/x/repo") == ""
    assert delivery.to_https("git@github.com:o/r.git") == "https://github.com/o/r.git"
    assert delivery.to_https("/home/x/repo") == "/home/x/repo"


def test_configured_remote_prefers_env_mapping(tmp_path, monkeypatch):
    canonical, reference, isolated = make_chain(tmp_path)
    assert delivery.configured_remote(reference) == str(canonical)
    monkeypatch.setenv("CODEY_DELIVERY_REMOTES", '{"REFERENCE": "git@github.com:o/Ref.git"}')
    assert delivery.configured_remote(reference) == "git@github.com:o/Ref.git"
    monkeypatch.setenv("CODEY_DELIVERY_REMOTES", "not json")
    assert delivery.configured_remote(reference) == str(canonical)


def test_token_reaches_git_and_gh_without_appearing_in_argv(tmp_path, monkeypatch):
    tok = tmp_path / "tok"
    tok.write_text("s3cret-token\n")
    monkeypatch.setenv("CODEY_GITHUB_TOKEN_FILE", str(tok))
    creds = delivery._Credentials()
    assert creds.available
    env = creds.git_env()
    helper = env["GIT_ASKPASS"]
    user = subprocess.run([helper, "Username for 'https://github.com':"], capture_output=True, text=True).stdout.strip()
    pw = subprocess.run([helper, "Password for 'https://x@github.com':"], capture_output=True, text=True).stdout.strip()
    assert (user, pw) == ("x-access-token", "s3cret-token")
    assert "s3cret-token" not in open(helper).read()
    assert creds.gh_env()["GH_TOKEN"] == "s3cret-token"
    creds.cleanup()
    assert not Path(helper).exists()


def test_no_token_means_no_credentials(tmp_path, monkeypatch):
    monkeypatch.setenv("CODEY_GITHUB_TOKEN_FILE", str(tmp_path / "missing"))
    creds = delivery._Credentials()
    assert not creds.available and creds.git_env() is None
    out = delivery.open_pull_request(tmp_path, "o/r", "codey/fix-1", "main", "t1", "T", {}, creds)
    assert "no GitHub token" in out["pr_error"]


def test_pull_request_is_opened_with_gh_and_evidence(tmp_path, monkeypatch):
    stub = tmp_path / "bin"
    stub.mkdir()
    log = tmp_path / "gh.log"
    (stub / "gh").write_text(f'#!/bin/sh\necho "$@" > {log}\necho "GH_TOKEN=$GH_TOKEN" >> {log}\necho https://github.com/o/r/pull/7\n')
    (stub / "gh").chmod(0o755)
    monkeypatch.setenv("PATH", f"{stub}:/usr/bin:/bin")
    tok = tmp_path / "tok"
    tok.write_text("tkn")
    monkeypatch.setenv("CODEY_GITHUB_TOKEN_FILE", str(tok))
    out = delivery.open_pull_request(tmp_path, "o/r", "codey/fix-abc", "main", "abc123", "Crash on start", RESULT, delivery._Credentials())
    assert out == {"pr_url": "https://github.com/o/r/pull/7"}
    called = log.read_text()
    assert "pr create --repo o/r --head codey/fix-abc --base main" in called and "GH_TOKEN=tkn" in called
    assert "Verification:** verified" in called or "verified - 1 test fixed" in called
    assert delivery.open_pull_request(tmp_path, "o/r", "b", "", "t", "T", RESULT, delivery._Credentials())["pr_error"]


def test_token_file_default_accepts_either_name(tmp_path, monkeypatch):
    monkeypatch.delenv("CODEY_GITHUB_TOKEN_FILE", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    folder = tmp_path / ".config" / "codey"
    folder.mkdir(parents=True)
    assert delivery.token_file() == folder / "github.token"          # nothing there yet: the documented name
    (folder / "github-token").write_text("a")
    assert delivery.token_file() == folder / "github-token"
    (folder / "github.token").write_text("b")
    assert delivery.token_file() == folder / "github.token"          # the documented name wins
    monkeypatch.setenv("CODEY_GITHUB_TOKEN_FILE", str(tmp_path / "x"))
    assert delivery.token_file() == tmp_path / "x"
