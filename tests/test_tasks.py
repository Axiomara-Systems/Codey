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

    def test_plan_task_creates_fix_plan_artifact_after_triage(self):
        """Slice 6: Test that plan_task creates a structured fix plan after triage."""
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

            # Triage first
            triage_artifact = store.triage_task(created["task_id"])
            
            # Now create the fix plan
            plan_artifact = store.plan_task(created["task_id"])
            fetched = store.get_task(created["task_id"])
            artifacts = store.list_artifacts(created["task_id"])
            stored_plan = store.get_artifact(created["task_id"], "fix_plan")

            # Verify task status updated
            self.assertEqual(fetched["status"], "planned")
            self.assertEqual(fetched["status_reason"], "Fix plan created, awaiting approval.")
            
            # Verify plan artifact structure
            self.assertEqual(plan_artifact["artifact_type"], "fix_plan")
            self.assertTrue(stored_plan["payload"]["read_only"])
            self.assertTrue(stored_plan["payload"]["requires_approval"])
            self.assertEqual(stored_plan["payload"]["approval_status"], "pending")
            
            # Verify plan has ordered steps
            self.assertIsInstance(stored_plan["payload"]["ordered_steps"], list)
            self.assertGreater(len(stored_plan["payload"]["ordered_steps"]), 0)
            
            # Verify first step is reproduction
            first_step = stored_plan["payload"]["ordered_steps"][0]
            self.assertEqual(first_step["action"], "reproduce")
            
            # Verify likely files and tests are populated
            self.assertIsInstance(stored_plan["payload"]["likely_files"], list)
            self.assertIsInstance(stored_plan["payload"]["likely_tests"], list)
            
            # Verify risk notes exist
            self.assertIsInstance(stored_plan["payload"]["risk_notes"], list)
            self.assertGreater(len(stored_plan["payload"]["risk_notes"]), 0)
            
            # Verify artifact list includes both triage and plan
            artifact_types = [a["artifact_type"] for a in artifacts]
            self.assertIn("bug_triage", artifact_types)
            self.assertIn("fix_plan", artifact_types)

    def test_approve_plan_updates_status_and_records_approval(self):
        """Slice 6: Test that approve_plan records approval state."""
        with tempfile.TemporaryDirectory() as temp_dir:
            workspace = Path(temp_dir) / "Alfred"
            workspace.mkdir()
            
            store = TaskStore(Path(temp_dir) / "tasks", allowed_workspace_roots=[workspace])
            created = store.create_task(
                {
                    "task_type": "bug_report",
                    "source_product": "alfred",
                    "title": "Test bug",
                    "workspace_ref": str(workspace),
                    "requested_by_client_id": "test-client",
                }
            )

            # Triage and plan
            store.triage_task(created["task_id"])
            store.plan_task(created["task_id"])
            
            # Approve the plan
            approved = store.approve_plan(created["task_id"], approved_by="test-operator")
            fetched = store.get_task(created["task_id"])
            stored_plan = store.get_artifact(created["task_id"], "fix_plan")
            events = store.list_events(created["task_id"])

            # Verify status updated
            self.assertEqual(fetched["status"], "plan_approved")
            self.assertIn("test-operator", fetched["status_reason"])
            
            # Verify plan artifact updated
            self.assertEqual(stored_plan["payload"]["approval_status"], "approved")
            self.assertEqual(stored_plan["payload"]["approved_by"], "test-operator")
            self.assertIn("approved_at", stored_plan["payload"])
            
            # Verify event recorded
            self.assertEqual(events[-1]["event_type"], "PLAN_APPROVED")
            self.assertEqual(events[-1]["payload"]["approved_by"], "test-operator")

    def test_reject_plan_updates_status_and_records_reason(self):
        """Slice 6: Test that reject_plan records rejection with reason."""
        with tempfile.TemporaryDirectory() as temp_dir:
            workspace = Path(temp_dir) / "Alfred"
            workspace.mkdir()
            
            store = TaskStore(Path(temp_dir) / "tasks", allowed_workspace_roots=[workspace])
            created = store.create_task(
                {
                    "task_type": "bug_report",
                    "source_product": "alfred",
                    "title": "Test bug",
                    "workspace_ref": str(workspace),
                    "requested_by_client_id": "test-client",
                }
            )

            # Triage and plan
            store.triage_task(created["task_id"])
            store.plan_task(created["task_id"])
            
            # Reject the plan
            rejected = store.reject_plan(
                created["task_id"],
                reason="Plan needs more investigation on edge cases.",
            )
            fetched = store.get_task(created["task_id"])
            stored_plan = store.get_artifact(created["task_id"], "fix_plan")
            events = store.list_events(created["task_id"])

            # Verify status updated
            self.assertEqual(fetched["status"], "plan_rejected")
            self.assertIn("needs more investigation", fetched["status_reason"])
            
            # Verify plan artifact updated
            self.assertEqual(stored_plan["payload"]["approval_status"], "rejected")
            self.assertEqual(stored_plan["payload"]["rejection_reason"], "Plan needs more investigation on edge cases.")
            
            # Verify event recorded
            self.assertEqual(events[-1]["event_type"], "PLAN_REJECTED")

    def test_plan_task_requires_triaged_status(self):
        """Slice 6: Test that plan_task fails if task is not triaged."""
        with tempfile.TemporaryDirectory() as temp_dir:
            store = TaskStore(Path(temp_dir))
            created = store.create_task(
                {
                    "task_type": "bug_report",
                    "source_product": "alfred",
                    "title": "Test bug",
                    "requested_by_client_id": "test-client",
                }
            )

            # Try to plan without triage - should fail
            with self.assertRaises(ValueError):
                store.plan_task(created["task_id"])

    def test_approve_plan_requires_planned_status(self):
        """Slice 6: Test that approve_plan fails if task has no plan."""
        with tempfile.TemporaryDirectory() as temp_dir:
            store = TaskStore(Path(temp_dir))
            created = store.create_task(
                {
                    "task_type": "bug_report",
                    "source_product": "alfred",
                    "title": "Test bug",
                    "requested_by_client_id": "test-client",
                }
            )

            # Try to approve without plan - should fail
            with self.assertRaises(ValueError):
                store.approve_plan(created["task_id"])

    def test_fix_plan_is_read_only(self):
        """Slice 6: Verify fix plans are explicitly read-only with no write capability."""
        with tempfile.TemporaryDirectory() as temp_dir:
            workspace = Path(temp_dir) / "Alfred"
            (workspace / "app" / "src" / "main" / "java" / "com" / "alfred").mkdir(parents=True)
            (workspace / "app" / "src" / "main" / "java" / "com" / "alfred" / "Main.kt").write_text(
                "class Main",
                encoding="utf-8",
            )

            store = TaskStore(Path(temp_dir) / "tasks", allowed_workspace_roots=[workspace])
            created = store.create_task(
                {
                    "task_type": "bug_report",
                    "source_product": "alfred",
                    "title": "Test bug",
                    "workspace_ref": str(workspace),
                    "requested_by_client_id": "test-client",
                }
            )

            # Triage and plan
            store.triage_task(created["task_id"])
            plan_artifact = store.plan_task(created["task_id"])
            stored_plan = store.get_artifact(created["task_id"], "fix_plan")

            # Verify read_only flag is set
            self.assertTrue(stored_plan["payload"]["read_only"])
            self.assertTrue(plan_artifact["payload"]["read_only"])
            
            # Verify all steps are inspection/testing, not write operations
            for step in stored_plan["payload"]["ordered_steps"]:
                # In Slice 6, even the implement_fix step is planning-only
                # The actual write capability is not enabled
                self.assertIn(step["action"], ["reproduce", "inspect", "review_tests", "add_test", "implement_fix", "verify"])


if __name__ == "__main__":
    unittest.main()
