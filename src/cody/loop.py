"""Codey's own background loop: work he does for himself while nobody is talking to him.

Until now every step of a task was driven from outside, by an Orty thread. If that thread died (an Orty restart is
enough) the task sat forever in whatever state it had reached. The loop is Codey's side of that: it picks up what was
left half done, and keeps an eye on his own workspaces. It runs inside the Codey server, polls cheaply, and does
nothing at all unless a job is due. It never starts new work: no triage, no patches, no merges.

Jobs (seconds between runs are settings; 0 turns one off):
  verify_pending     a task has been `verifying` for a while with nobody asking: judge the fix (fix_verification)
  stalled_report     a task has been in an active state far too long: record it once, change nothing
  workspace_report   isolated clones of long-finished tasks: count them and their size, delete nothing
  knowledge_refresh  bring each configured repository's knowledge index (symbols, imports) up to date
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import time
from pathlib import Path
from typing import Callable

from . import fix_verification

logger = logging.getLogger("cody.loop")

VERIFYING_GRACE_SECONDS = 120   # Orty normally verifies at once; this only catches tasks nobody came back for
STALLED_AFTER_SECONDS = 30 * 60
ACTIVE_STATUSES = {"tracing", "executing", "verifying"}
FINISHED_STATUSES = {"completed", "failed", "cancelled"}
OLD_WORKSPACE_DAYS = 7
DEFAULT_SCHEDULE = {"verify_pending": 60.0, "stalled_report": 600.0, "workspace_report": 3600.0,
                    "knowledge_refresh": 900.0}


def schedule_from_env(env=os.environ) -> dict[str, float]:
    return {
        "verify_pending": float(env.get("CODEY_LOOP_VERIFY_SECONDS", DEFAULT_SCHEDULE["verify_pending"])),
        "stalled_report": float(env.get("CODEY_LOOP_STALLED_SECONDS", DEFAULT_SCHEDULE["stalled_report"])),
        "workspace_report": float(env.get("CODEY_LOOP_WORKSPACE_SECONDS", DEFAULT_SCHEDULE["workspace_report"])),
        "knowledge_refresh": float(env.get("CODEY_LOOP_KNOWLEDGE_SECONDS", DEFAULT_SCHEDULE["knowledge_refresh"])),
    }


def enabled_from_env(env=os.environ) -> bool:
    return str(env.get("CODEY_LOOP_ENABLED", "false")).strip().lower() in {"1", "true", "yes", "on"}


class CodeyLoop:
    def __init__(
        self,
        store,
        *,
        state_path: str | Path,
        schedule: dict[str, float] | None = None,
        poll_seconds: float = 5.0,
        clock: Callable[[], float] = time.time,
        knowledge=None,
    ):
        self.knowledge = knowledge  # a cody.knowledge.KnowledgeBase, or None when no repositories are configured
        self.store = store
        self.state_path = Path(state_path)
        self.schedule = {k: v for k, v in (schedule or DEFAULT_SCHEDULE).items() if v > 0}
        self.poll_seconds = poll_seconds
        self.clock = clock
        self._task: asyncio.Task | None = None
        self._stop = asyncio.Event()
        self.jobs: dict[str, Callable[[], dict]] = {
            "verify_pending": self.verify_pending,
            "stalled_report": self.stalled_report,
            "workspace_report": self.workspace_report,
            "knowledge_refresh": self.knowledge_refresh,
        }

    # ---- state -------------------------------------------------------------------------

    def _load(self) -> dict:
        try:
            return json.loads(self.state_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {"last_run": {}, "last_result": {}, "flagged": []}

    def _save(self, state: dict) -> None:
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.state_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(state, indent=2, sort_keys=True), encoding="utf-8")
        tmp.replace(self.state_path)

    def status(self) -> dict:
        state = self._load()
        return {
            "running": bool(self._task and not self._task.done()),
            "schedule": {k: {"every_seconds": v, "last_run": state["last_run"].get(k), "last_result": state["last_result"].get(k)} for k, v in self.schedule.items()},
        }

    # ---- lifecycle ----------------------------------------------------------------------

    def start(self) -> None:
        if self._task and not self._task.done():
            return
        self._stop.clear()
        self._task = asyncio.create_task(self._run(), name="codey-loop")

    async def stop(self) -> None:
        self._stop.set()
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass

    async def _run(self) -> None:
        logger.info("loop.started")
        while not self._stop.is_set():
            try:
                await asyncio.to_thread(self.run_due_jobs)  # jobs run tests; keep them off the server's event loop
            except Exception:
                logger.exception("loop.iteration_failed")
            try:
                await asyncio.wait_for(self._stop.wait(), timeout=self.poll_seconds)
            except asyncio.TimeoutError:
                pass

    def run_due_jobs(self) -> list[str]:
        """Run each job whose interval has passed, one after another. Returns the names that ran."""
        state = self._load()
        ran = []
        for name, every in self.schedule.items():
            last = state["last_run"].get(name)
            if last is not None and self.clock() - last < every:
                continue
            state["last_run"][name] = self.clock()
            self._save(state)  # mark first: a job that crashes the process must not be retried in a tight loop
            try:
                state["last_result"][name] = self.jobs[name]()
            except Exception as exc:
                logger.exception("loop.job_failed job=%s", name)
                state["last_result"][name] = {"error": f"{type(exc).__name__}: {exc}"}
            state = self._merge(state)
            self._save(state)
            ran.append(name)
        return ran

    def _merge(self, state: dict) -> dict:
        """Jobs record what they flagged in the state file; keep that when saving the run bookkeeping."""
        on_disk = self._load()
        state["flagged"] = on_disk.get("flagged", state.get("flagged", []))
        return state

    # ---- helpers ------------------------------------------------------------------------

    def _tasks(self):
        base = Path(self.store.base_path)
        for task_file in sorted(base.glob("*/task.json")):
            try:
                yield json.loads(task_file.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue

    def _age_seconds(self, task: dict) -> float:
        return self.clock() - task.get("updated_at", 0) / 1000.0

    # ---- jobs ---------------------------------------------------------------------------

    def verify_pending(self) -> dict:
        verified = []
        for task in self._tasks():
            if task["status"] != "verifying" or self._age_seconds(task) < VERIFYING_GRACE_SECONDS:
                continue
            try:
                artifact = self.store.run_verification(task["task_id"], fix_verification_type(), "")
                verdict = artifact["payload"]["result"].get("verdict")
            except Exception as exc:  # one broken task must not stop the others
                logger.exception("loop.verify_failed task=%s", task["task_id"])
                verdict = f"error: {type(exc).__name__}"
            verified.append({"task_id": task["task_id"], "verdict": verdict})
        return {"verified": verified}

    def stalled_report(self) -> dict:
        state = self._load()
        flagged = set(state.get("flagged", []))
        newly = []
        for task in self._tasks():
            if task["status"] not in ACTIVE_STATUSES or self._age_seconds(task) < STALLED_AFTER_SECONDS:
                continue
            key = f"{task['task_id']}:{task['updated_at']}"  # flagged once per stretch of inactivity
            if key in flagged:
                continue
            self.store._append_event(
                task["task_id"], "TASK_STALLED",
                f"No progress for {int(self._age_seconds(task) // 60)} minutes in status {task['status']}; nothing was changed.",
                {"status": task["status"]},
            )
            flagged.add(key)
            newly.append(task["task_id"])
        state["flagged"] = sorted(flagged)[-500:]
        self._save(state)
        return {"flagged": newly}

    def workspace_report(self) -> dict:
        cutoff = self.clock() - OLD_WORKSPACE_DAYS * 86400
        old = []
        total_bytes = 0
        for task in self._tasks():
            if task["status"] not in FINISHED_STATUSES or task.get("updated_at", 0) / 1000.0 > cutoff:
                continue
            artifact = Path(self.store.base_path) / task["task_id"] / "artifacts" / "patch_execution.json"
            try:
                workspace = json.loads(artifact.read_text(encoding="utf-8"))["payload"].get("isolated_workspace")
            except (OSError, ValueError, KeyError):
                continue
            if workspace and Path(workspace).is_dir():
                size = sum(f.stat().st_size for f in Path(workspace).rglob("*") if f.is_file())
                total_bytes += size
                old.append({"task_id": task["task_id"], "workspace": workspace, "bytes": size})
        return {"old_workspaces": len(old), "bytes": total_bytes, "workspaces": old[:20]}  # reports only; deleting is the operator's call


    def knowledge_refresh(self) -> dict:
        if self.knowledge is None:
            return {"repos": 0}
        return self.knowledge.refresh_all()


def fix_verification_type() -> str:
    from .tasks import FIX_VERIFICATION

    return FIX_VERIFICATION
