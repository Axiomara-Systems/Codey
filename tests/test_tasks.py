import tempfile
import unittest
from pathlib import Path

from cody.tasks import TaskStore


class TaskStoreTests(unittest.TestCase):
    def _triage_and_trace_if_needed(self, store: TaskStore, task_id: str) -> dict:
        triage_artifact = store.triage_task(task_id)
        tracing_plan = triage_artifact["payload"].get("tracing_plan")
        if tracing_plan:
            store.execute_tracing(task_id)
        return triage_artifact

    def _isolated_workspace(self, artifact: dict) -> Path:
        return Path(artifact["payload"]["isolated_workspace"])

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
            self._triage_and_trace_if_needed(store, created["task_id"])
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
            self._triage_and_trace_if_needed(store, created["task_id"])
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
            self._triage_and_trace_if_needed(store, created["task_id"])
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

    def test_execute_patch_requires_plan_approved_status(self):
        """Slice 7: Test that execute_patch fails without plan_approved status."""
        with tempfile.TemporaryDirectory() as temp_dir:
            workspace = Path(temp_dir)
            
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

            # Triage but don't approve plan
            self._triage_and_trace_if_needed(store, created["task_id"])
            store.plan_task(created["task_id"])
            
            # Try to execute without approval - should fail
            with self.assertRaises(ValueError) as ctx:
                store.execute_patch(created["task_id"], [
                    {"operation_type": "create", "file_path": "test.py", "new_content": "print(1)"}
                ])
            
            self.assertIn("plan_approved", str(ctx.exception))

    def test_execute_patch_creates_file_and_records_artifact(self):
        """Slice 7: Test successful patch execution with artifact recording."""
        with tempfile.TemporaryDirectory() as temp_dir:
            workspace = Path(temp_dir)
            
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

            # Full workflow: triage -> plan -> approve -> execute
            self._triage_and_trace_if_needed(store, created["task_id"])
            store.plan_task(created["task_id"])
            store.approve_plan(created["task_id"])
            
            # Execute patch
            patch_artifact = store.execute_patch(
                created["task_id"],
                [
                    {
                        "operation_type": "create",
                        "file_path": "fix.py",
                        "new_content": "def fix(): return True\n",
                        "description": "Add fix function",
                    }
                ],
            )
            
            fetched = store.get_task(created["task_id"])
            events = store.list_events(created["task_id"])
            
            # Verify task status progressed
            self.assertEqual(fetched["status"], "verifying")
            self.assertIn("executed successfully", fetched["status_reason"])
            
            # Verify artifact recorded
            self.assertEqual(patch_artifact["artifact_type"], "patch_execution")
            self.assertTrue(patch_artifact["payload"]["result"]["ok"])
            self.assertEqual(patch_artifact["payload"]["result"]["summary"]["success"], 1)
            
            # Verify file was created
            created_file = self._isolated_workspace(patch_artifact) / "fix.py"
            self.assertTrue(created_file.exists())
            self.assertEqual(created_file.read_text(), "def fix(): return True\n")
            
            # Verify events recorded
            event_types = [e["event_type"] for e in events]
            self.assertIn("EXECUTION_STARTED", event_types)
            self.assertIn("EXECUTION_SUCCESS", event_types)

    def test_run_verification_completes_task_on_success(self):
        """Slice 7: Test that successful verification completes the task."""
        with tempfile.TemporaryDirectory() as temp_dir:
            workspace = Path(temp_dir)
            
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

            # Full workflow: triage -> plan -> approve -> execute -> verify
            self._triage_and_trace_if_needed(store, created["task_id"])
            store.plan_task(created["task_id"])
            store.approve_plan(created["task_id"])
            store.execute_patch(
                created["task_id"],
                [
                    {
                        "operation_type": "create",
                        "file_path": "test_sample.py",
                        "new_content": "def test_pass(): assert True\n",
                        "description": "Add test",
                    }
                ],
            )
            
            # Run verification
            verification_artifact = store.run_verification(
                created["task_id"],
                command_type="test",
                command="python -m pytest test_sample.py -v",
            )
            
            fetched = store.get_task(created["task_id"])
            events = store.list_events(created["task_id"])
            
            # Verify task completed
            self.assertEqual(fetched["status"], "completed")
            self.assertIn("Verification (test) passed", fetched["status_reason"])
            
            # Verify artifact recorded
            self.assertEqual(verification_artifact["payload"]["artifact_type"], "verification")
            self.assertTrue(verification_artifact["payload"]["result"]["ok"])
            
            # Verify events recorded
            event_types = [e["event_type"] for e in events]
            self.assertIn("VERIFICATION_PASSED", event_types)

    def test_verification_failure_sets_failed_status(self):
        """Slice 7: Test that failed verification sets verification_failed status."""
        with tempfile.TemporaryDirectory() as temp_dir:
            workspace = Path(temp_dir)
            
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

            # Full workflow to verification
            self._triage_and_trace_if_needed(store, created["task_id"])
            store.plan_task(created["task_id"])
            store.approve_plan(created["task_id"])
            store.execute_patch(
                created["task_id"],
                [
                    {
                        "operation_type": "create",
                        "file_path": "test_fail.py",
                        "new_content": "def test_fail(): assert False\n",
                        "description": "Add failing test",
                    }
                ],
            )
            
            # Run verification that will fail
            store.run_verification(
                created["task_id"],
                command_type="test",
                command="python -m pytest test_fail.py -v",
            )
            
            fetched = store.get_task(created["task_id"])
            events = store.list_events(created["task_id"])
            
            # Verify task failed verification
            self.assertEqual(fetched["status"], "verification_failed")
            self.assertIn("Verification (test) failed", fetched["status_reason"])
            
            # Verify events recorded
            event_types = [e["event_type"] for e in events]
            self.assertIn("VERIFICATION_FAILED", event_types)

    def test_patch_execution_failure_sets_failed_status(self):
        """Slice 7: Test that patch execution failure is handled correctly."""
        with tempfile.TemporaryDirectory() as temp_dir:
            workspace = Path(temp_dir)
            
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

            # Triage, plan, approve
            self._triage_and_trace_if_needed(store, created["task_id"])
            store.plan_task(created["task_id"])
            store.approve_plan(created["task_id"])
            
            # Try to modify a non-existent file (will fail)
            store.execute_patch(
                created["task_id"],
                [
                    {
                        "operation_type": "modify",
                        "file_path": "nonexistent.py",
                        "new_content": "content\n",
                        "description": "Modify nonexistent file",
                    }
                ],
            )
            
            fetched = store.get_task(created["task_id"])
            events = store.list_events(created["task_id"])
            
            # Verify task status reflects failure
            self.assertEqual(fetched["status"], "execution_failed")
            self.assertIn("Patch execution failed", fetched["status_reason"])
            
            # Verify events recorded
            event_types = [e["event_type"] for e in events]
            self.assertIn("EXECUTION_STARTED", event_types)
            self.assertIn("EXECUTION_FAILED", event_types)

    def test_full_slice7_workflow_end_to_end(self):
        """Slice 7: Full end-to-end workflow from bug report to completed fix."""
        with tempfile.TemporaryDirectory() as temp_dir:
            workspace = Path(temp_dir) / "Alfred"
            (workspace / "src").mkdir(parents=True)
            
            store = TaskStore(Path(temp_dir) / "tasks", allowed_workspace_roots=[workspace])
            
            # 1. Create bug report task
            created = store.create_task(
                {
                    "task_type": "bug_report",
                    "source_product": "alfred",
                    "title": "Wake word detector crashes on None input",
                    "description": "HybridWakeWordDetector crashes when input is None.",
                    "workspace_ref": str(workspace),
                    "requested_by_client_id": "orty-client",
                    "task_payload": {
                        "build_version": "1.0.0",
                        "reproduction_notes": "Pass None to detect().",
                    },
                }
            )
            
            # 2. Triage
            triage = self._triage_and_trace_if_needed(store, created["task_id"])
            self.assertEqual(triage["artifact_type"], "bug_triage")
            
            # 3. Plan
            plan = store.plan_task(created["task_id"])
            self.assertEqual(plan["artifact_type"], "fix_plan")
            
            # 4. Approve
            approved = store.approve_plan(created["task_id"])
            self.assertEqual(approved["status"], "plan_approved")
            
            # 5. Execute patch
            patch = store.execute_patch(
                created["task_id"],
                [
                    {
                        "operation_type": "create",
                        "file_path": "src/wake_word.py",
                        "new_content": "class HybridWakeWordDetector:\n    def detect(self, audio):\n        if audio is None:\n            return False\n        return True\n",
                        "description": "Add None check to detect method",
                    }
                ],
            )
            self.assertTrue(patch["payload"]["result"]["ok"])
            
            # 6. Run verification (lint)
            verification = store.run_verification(
                created["task_id"],
                command_type="lint",
                command="python -m py_compile src/wake_word.py",
            )
            
            # Verify final state
            fetched = store.get_task(created["task_id"])
            self.assertEqual(fetched["status"], "completed")
            
            # Verify all artifacts exist
            artifacts = store.list_artifacts(created["task_id"])
            artifact_types = [a["artifact_type"] for a in artifacts]
            self.assertIn("bug_triage", artifact_types)
            self.assertIn("fix_plan", artifact_types)
            self.assertIn("patch_execution", artifact_types)
            # Verification artifacts have timestamp suffix
            self.assertTrue(any("verification" in t for t in artifact_types))
            
            # Verify full event trail
            events = store.list_events(created["task_id"])
            event_types = [e["event_type"] for e in events]
            expected_events = [
                "TASK_CREATED",
                "TASK_TRIAGED",
                "PLAN_CREATED",
                "PLAN_APPROVED",
                "EXECUTION_STARTED",
                "EXECUTION_SUCCESS",
                "VERIFICATION_PASSED",
            ]
            for expected in expected_events:
                self.assertIn(expected, event_types)


if __name__ == "__main__":
    unittest.main()
