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
