"""Tests for Slice 6 planning functionality."""

import unittest

from cody import planning


class PlanningTests(unittest.TestCase):
    """Test the fix plan creation and structure."""

    def test_create_fix_plan_produces_valid_structure(self):
        """Test that create_fix_plan returns a properly structured FixPlan."""
        task = {
            "task_id": "test-task-123",
            "task_type": "bug_report",
            "title": "Wake word missed first command",
            "source_product": "alfred",
        }
        triage_artifact = {
            "likely_subsystems": [
                {
                    "subsystem_id": "speech_recognition",
                    "label": "Speech Recognition",
                    "score": 8.5,
                    "signals": ["wake word (title)", "recognizer (description)"],
                }
            ],
            "related_files": [
                "app/src/main/java/com/alfred/data/speech/HybridWakeWordDetector.kt",
                "app/src/main/java/com/alfred/data/speech/RecognizerSession.kt",
            ],
            "relevant_tests": [
                "app/src/test/java/com/alfred/WakeWordDetectorTest.kt",
            ],
            "confidence": 0.78,
            "reproduction_plan": [
                "Confirm the reported behavior on the referenced build.",
                "Reproduce once from background wake and once from active conversation.",
            ],
            "evidence_gaps": ["No logs or crash traces were attached."],
            "recommended_next_step": "Inspect recognizer session ownership.",
        }

        fix_plan = planning.create_fix_plan(task=task, triage_artifact=triage_artifact)

        # Verify basic structure
        self.assertEqual(fix_plan.task_id, "test-task-123")
        self.assertEqual(fix_plan.artifact_type, "fix_plan")
        self.assertTrue(fix_plan.read_only)
        self.assertTrue(fix_plan.requires_approval)
        self.assertEqual(fix_plan.approval_status, "pending")

        # Verify confidence and complexity
        self.assertEqual(fix_plan.confidence, 0.78)
        self.assertIn(fix_plan.estimated_complexity, ["trivial", "small", "medium", "large"])

        # Verify ordered steps exist and are structured
        self.assertIsInstance(fix_plan.ordered_steps, list)
        self.assertGreater(len(fix_plan.ordered_steps), 0)

        # Verify each step has required fields
        for step in fix_plan.ordered_steps:
            self.assertIn("step_number", step)
            self.assertIn("action", step)
            self.assertIn("description", step)
            self.assertIn("target_files", step)
            self.assertIn("expected_outcome", step)
            self.assertIn("risk_level", step)
            self.assertIn("validation_method", step)
            self.assertIn(step["risk_level"], ["low", "medium", "high"])

        # Verify likely files and tests
        self.assertIsInstance(fix_plan.likely_files, list)
        self.assertIsInstance(fix_plan.likely_tests, list)

        # Verify risk notes
        self.assertIsInstance(fix_plan.risk_notes, list)
        self.assertGreater(len(fix_plan.risk_notes), 0)

    def test_create_fix_plan_includes_summary_and_root_cause(self):
        """Test that the plan includes meaningful summary and root cause inference."""
        task = {
            "task_id": "test-task-456",
            "task_type": "bug_report",
            "title": "Overlay stayed open during navigation",
            "source_product": "alfred",
        }
        triage_artifact = {
            "likely_subsystems": [
                {
                    "subsystem_id": "overlay_ui",
                    "label": "Overlay UI",
                    "score": 7.2,
                    "signals": ["overlay (title)", "full screen (description)"],
                }
            ],
            "related_files": ["app/src/main/java/com/alfred/ui/AssistantOverlay.kt"],
            "relevant_tests": [],
            "confidence": 0.65,
            "reproduction_plan": [],
            "evidence_gaps": [],
            "recommended_next_step": "Reproduce from lock screen.",
        }

        fix_plan = planning.create_fix_plan(task=task, triage_artifact=triage_artifact)

        # Verify summary is meaningful
        self.assertIn("overlay ui", fix_plan.summary.lower())
        self.assertIn("65%", fix_plan.summary)

        # Verify root cause is inferred
        self.assertIsInstance(fix_plan.likely_root_cause, str)
        self.assertGreater(len(fix_plan.likely_root_cause), 0)

    def test_ordered_steps_follow_logical_sequence(self):
        """Test that ordered steps follow a logical investigation sequence."""
        task = {
            "task_id": "test-task-789",
            "task_type": "bug_report",
            "title": "Test bug",
            "source_product": "test",
        }
        triage_artifact = {
            "likely_subsystems": [
                {"subsystem_id": "general_triage", "label": "General Triage", "score": 1.0, "signals": []}
            ],
            "related_files": ["src/main.py"],
            "relevant_tests": ["tests/test_main.py"],
            "confidence": 0.5,
            "reproduction_plan": [],
            "evidence_gaps": [],
            "recommended_next_step": "Investigate.",
        }

        fix_plan = planning.create_fix_plan(task=task, triage_artifact=triage_artifact)

        # Verify step sequence
        actions = [step["action"] for step in fix_plan.ordered_steps]
        
        # First step should always be reproduction
        self.assertEqual(actions[0], "reproduce")
        
        # Should have inspection step when files are present
        self.assertIn("inspect", actions)
        
        # Should have test-related steps when tests are present
        self.assertIn("review_tests", actions)
        self.assertIn("add_test", actions)
        
        # Should have implementation and verification steps
        self.assertIn("implement_fix", actions)
        self.assertIn("verify", actions)

    def test_complexity_assessment_based_on_confidence_and_files(self):
        """Test that complexity is assessed based on triage signals."""
        task = {"task_id": "test", "task_type": "bug_report", "title": "Test", "source_product": "test"}

        # High confidence + few files = small complexity
        triage_simple = {
            "likely_subsystems": [{"subsystem_id": "test", "label": "Test", "score": 10.0, "signals": []}],
            "related_files": ["file1.py"],
            "relevant_tests": [],
            "confidence": 0.85,
            "reproduction_plan": [],
            "evidence_gaps": [],
            "recommended_next_step": "Fix it.",
        }
        plan_simple = planning.create_fix_plan(task=task, triage_artifact=triage_simple)
        self.assertIn(plan_simple.estimated_complexity, ["trivial", "small"])

        # Low confidence + many files/gaps = medium complexity
        triage_complex = {
            "likely_subsystems": [{"subsystem_id": "test", "label": "Test", "score": 2.0, "signals": []}],
            "related_files": ["f" + str(i) + ".py" for i in range(10)],
            "relevant_tests": [],
            "confidence": 0.35,
            "reproduction_plan": [],
            "evidence_gaps": ["gap1", "gap2", "gap3", "gap4", "gap5"],
            "recommended_next_step": "Investigate.",
        }
        plan_complex = planning.create_fix_plan(task=task, triage_artifact=triage_complex)
        self.assertEqual(plan_complex.estimated_complexity, "medium")

    def test_risk_notes_included_for_subsystems(self):
        """Test that risk notes are generated based on subsystem type."""
        task = {"task_id": "test", "task_type": "bug_report", "title": "Test", "source_product": "test"}

        # Speech recognition should have timing-related risk notes
        triage_speech = {
            "likely_subsystems": [
                {"subsystem_id": "speech_recognition", "label": "Speech Recognition", "score": 8.0, "signals": []}
            ],
            "related_files": [],
            "relevant_tests": [],
            "confidence": 0.7,
            "reproduction_plan": [],
            "evidence_gaps": [],
            "recommended_next_step": "Test.",
        }
        plan_speech = planning.create_fix_plan(task=task, triage_artifact=triage_speech)
        risk_text = " ".join(plan_speech.risk_notes)
        self.assertIn("timing", risk_text.lower())

    def test_plan_id_is_unique_per_call(self):
        """Test that each plan creation generates a unique plan_id."""
        task = {"task_id": "test", "task_type": "bug_report", "title": "Test", "source_product": "test"}
        triage_artifact = {
            "likely_subsystems": [],
            "related_files": [],
            "relevant_tests": [],
            "confidence": 0.5,
            "reproduction_plan": [],
            "evidence_gaps": [],
            "recommended_next_step": "Test.",
        }

        plan1 = planning.create_fix_plan(task=task, triage_artifact=triage_artifact)
        plan2 = planning.create_fix_plan(task=task, triage_artifact=triage_artifact)

        self.assertNotEqual(plan1.plan_id, plan2.plan_id)


if __name__ == "__main__":
    unittest.main()
