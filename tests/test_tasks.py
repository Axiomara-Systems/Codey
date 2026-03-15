import tempfile
import unittest
from pathlib import Path

from cody.tasks import TaskStore


class TaskStoreTests(unittest.TestCase):
    def test_create_task_persists_and_reloads(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            store = TaskStore(Path(temp_dir))

            created = store.create_task(
                {
                    "task_type": "bug_report",
                    "source_product": "alfred",
                    "title": "Wake word missed first command",
                    "description": "Observed during field use.",
                    "requested_by_client_id": "client-1",
                }
            )

            reloaded_store = TaskStore(Path(temp_dir))
            fetched = reloaded_store.get_task(created["task_id"])
            events = reloaded_store.list_events(created["task_id"])

            self.assertEqual(fetched["task_id"], created["task_id"])
            self.assertEqual(fetched["status"], "queued")
            self.assertEqual(fetched["task_type"], "bug_report")
            self.assertEqual(len(events), 1)
            self.assertEqual(events[0]["event_type"], "TASK_CREATED")

    def test_cancel_task_updates_status_and_records_event(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            store = TaskStore(Path(temp_dir))
            created = store.create_task(
                {
                    "task_type": "bug_report",
                    "source_product": "alfred",
                    "title": "Overlay stayed open",
                    "requested_by_client_id": "client-2",
                }
            )

            cancelled = store.cancel_task(created["task_id"], reason="Operator paused investigation.")
            events = store.list_events(created["task_id"])

            self.assertEqual(cancelled["status"], "cancelled")
            self.assertEqual(cancelled["status_reason"], "Operator paused investigation.")
            self.assertEqual(events[-1]["event_type"], "TASK_CANCELLED")

    def test_create_task_requires_title_and_requester(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            store = TaskStore(Path(temp_dir))

            with self.assertRaises(ValueError):
                store.create_task(
                    {
                        "task_type": "bug_report",
                        "title": "",
                        "requested_by_client_id": "",
                    }
                )

    def test_workspace_attachment_is_normalized_and_survives_restart(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            workspace_path = Path(temp_dir) / "sample-repo"
            workspace_path.mkdir()
            store = TaskStore(
                Path(temp_dir) / "tasks",
                allowed_workspace_roots=[workspace_path],
            )

            created = store.create_task(
                {
                    "task_type": "implementation_plan",
                    "source_product": "orty",
                    "title": "Inspect sample repo",
                    "workspace_ref": str(workspace_path),
                    "repo_ref": "ortluk/sample-repo",
                    "requested_by_client_id": "client-3",
                }
            )

            reloaded_store = TaskStore(
                Path(temp_dir) / "tasks",
                allowed_workspace_roots=[workspace_path],
            )
            fetched = reloaded_store.get_task(created["task_id"])

            self.assertEqual(fetched["workspace_ref"], str(workspace_path.resolve()))
            self.assertEqual(fetched["repo_ref"], "ortluk/sample-repo")

    def test_invalid_repo_ref_is_rejected(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            store = TaskStore(Path(temp_dir))

            with self.assertRaises(ValueError):
                store.create_task(
                    {
                        "task_type": "bug_report",
                        "title": "Bad repo ref",
                        "repo_ref": "not a repo ref",
                        "requested_by_client_id": "client-4",
                    }
                )

    def test_bug_report_task_normalizes_payload_and_triage_persists_artifact(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            workspace = Path(temp_dir) / "Alfred"
            (workspace / "app" / "src" / "main" / "java" / "com" / "alfred" / "data" / "speech").mkdir(
                parents=True
            )
            (workspace / "app" / "src" / "main" / "java" / "com" / "alfred" / "data" / "speech" / "HybridWakeWordDetector.kt").write_text(
                "class HybridWakeWordDetector",
                encoding="utf-8",
            )
            (workspace / "app" / "src" / "test" / "java" / "com" / "alfred").mkdir(parents=True)
            (workspace / "app" / "src" / "test" / "java" / "com" / "alfred" / "WakeWordDetectorTest.kt").write_text(
                "class WakeWordDetectorTest",
                encoding="utf-8",
            )

            store = TaskStore(Path(temp_dir) / "tasks", allowed_workspace_roots=[workspace])
            created = store.create_task(
                {
                    "task_type": "bug_report",
                    "source_product": "alfred",
                    "title": "Wake word missed first command",
                    "description": "Background wake heard me but the follow up never landed.",
                    "workspace_ref": str(workspace),
                    "requested_by_client_id": "orty-client",
                    "task_payload": {
                        "build_version": "1.0.0-beta",
                        "environment": {"mode": "background wake"},
                        "reproduction_notes": "Wake Alfred from another app.",
                    },
                }
            )

            self.assertEqual(created["task_payload"]["build_version"], "1.0.0-beta")
            self.assertEqual(created["task_payload"]["source_product"], "alfred")

            artifact = store.triage_task(created["task_id"])
            fetched = store.get_task(created["task_id"])
            artifacts = store.list_artifacts(created["task_id"])
            stored = store.get_artifact(created["task_id"], "bug_triage")

            self.assertEqual(fetched["status"], "triaged")
            self.assertEqual(artifact["artifact_type"], "bug_triage")
            self.assertEqual(artifacts[0]["artifact_type"], "bug_triage")
            self.assertTrue(stored["payload"]["read_only"])
            self.assertEqual(
                stored["payload"]["likely_subsystems"][0]["subsystem_id"],
                "speech_recognition",
            )


if __name__ == "__main__":
    unittest.main()
