import json

from cody.loop import CodeyLoop, STALLED_AFTER_SECONDS, VERIFYING_GRACE_SECONDS


class FakeStore:
    def __init__(self, base):
        self.base_path = base
        self.events = []
        self.verified = []

    def run_verification(self, task_id, command_type, command, **kwargs):
        self.verified.append((task_id, command_type))
        return {"payload": {"result": {"verdict": "verified"}}}

    def _append_event(self, task_id, event_type, message, payload, created_at=None):
        self.events.append((task_id, event_type))


def add_task(base, task_id, status, updated_at_s):
    folder = base / task_id
    folder.mkdir(parents=True)
    (folder / "task.json").write_text(json.dumps({"task_id": task_id, "status": status, "updated_at": int(updated_at_s * 1000)}))


def make(tmp_path, now):
    clock = {"t": now}
    store = FakeStore(tmp_path / "tasks")
    loop = CodeyLoop(store, state_path=tmp_path / "state.json", schedule={"verify_pending": 60, "stalled_report": 600, "workspace_report": 3600}, clock=lambda: clock["t"])
    return loop, store, clock


def test_a_task_left_verifying_is_verified_by_the_loop_with_the_fix_method(tmp_path):
    now = 1_000_000.0
    loop, store, _ = make(tmp_path, now)
    add_task(store.base_path, "old", "verifying", now - VERIFYING_GRACE_SECONDS - 5)
    add_task(store.base_path, "fresh", "verifying", now - 10)  # Orty is probably about to verify this one
    add_task(store.base_path, "other", "executing", now - 10)
    assert "verify_pending" in loop.run_due_jobs()
    assert store.verified == [("old", "fix")]


def test_a_stalled_task_is_flagged_once_and_left_alone(tmp_path):
    now = 1_000_000.0
    loop, store, clock = make(tmp_path, now)
    add_task(store.base_path, "stuck", "executing", now - STALLED_AFTER_SECONDS - 60)
    loop.run_due_jobs()
    assert store.events == [("stuck", "TASK_STALLED")]
    clock["t"] += 700  # the job is due again, the task has not moved
    loop.run_due_jobs()
    assert store.events == [("stuck", "TASK_STALLED")]
    assert json.loads((store.base_path / "stuck" / "task.json").read_text())["status"] == "executing"


def test_jobs_wait_for_their_interval_and_the_schedule_survives_a_restart(tmp_path):
    now = 1_000_000.0
    loop, store, clock = make(tmp_path, now)
    assert set(loop.run_due_jobs()) == {"verify_pending", "stalled_report", "workspace_report"}
    clock["t"] += 30
    assert loop.run_due_jobs() == []
    restarted = CodeyLoop(store, state_path=tmp_path / "state.json", schedule=loop.schedule, clock=lambda: clock["t"])
    assert restarted.run_due_jobs() == []  # remembered
    clock["t"] += 61
    assert restarted.run_due_jobs() == ["verify_pending"]


def test_a_job_that_raises_is_recorded_and_the_others_still_run(tmp_path):
    loop, store, _ = make(tmp_path, 1_000_000.0)
    loop.jobs["verify_pending"] = lambda: (_ for _ in ()).throw(RuntimeError("boom"))
    assert set(loop.run_due_jobs()) == {"verify_pending", "stalled_report", "workspace_report"}
    assert "boom" in loop.status()["schedule"]["verify_pending"]["last_result"]["error"]


def test_the_loop_never_deletes_workspaces(tmp_path):
    now = 10_000_000.0
    loop, store, _ = make(tmp_path, now)
    add_task(store.base_path, "done", "completed", now - 30 * 86400)
    ws = tmp_path / "clone"
    ws.mkdir()
    (ws / "f.txt").write_text("x" * 10)
    art = store.base_path / "done" / "artifacts"
    art.mkdir()
    (art / "patch_execution.json").write_text(json.dumps({"payload": {"isolated_workspace": str(ws)}}))
    result = loop.workspace_report()
    assert result["old_workspaces"] == 1 and result["bytes"] == 10 and ws.exists()
