import tempfile
import unittest
from pathlib import Path

from cody.triage import normalize_bug_report_payload, triage_bug_report


class BugTriageTests(unittest.TestCase):
    def _create_seeded_workspace(self) -> str:
        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)
        root = Path(temp_dir.name) / "Alfred"
        files = {
            "app/src/main/java/com/alfred/data/speech/HybridWakeWordDetector.kt": "class HybridWakeWordDetector",
            "app/src/main/java/com/alfred/presentation/overlay/AssistantOverlayActivity.kt": "class AssistantOverlayActivity",
            "app/src/main/java/com/alfred/presentation/MainActivity.kt": "class MainActivity",
            "app/src/main/java/com/alfred/integration/location/DeviceLocationSupport.kt": "class DeviceLocationSupport",
            "app/src/main/java/com/alfred/integration/navigation/AndroidDestinationResolver.kt": "class AndroidDestinationResolver",
            "app/src/main/java/com/alfred/integration/bugreport/AndroidBugReportHandler.kt": "class AndroidBugReportHandler",
            "app/src/main/java/com/alfred/integration/orty/RetrofitOrtyGateway.kt": "class RetrofitOrtyGateway",
            "app/src/main/cpp/llama_wrapper.cpp": "int llama_wrapper() { return 0; }",
            "app/src/test/java/com/alfred/WakeWordDetectorTest.kt": "class WakeWordDetectorTest",
            "app/src/test/java/com/alfred/AssistantOverlayViewModelTest.kt": "class AssistantOverlayViewModelTest",
            "app/src/test/java/com/alfred/LocationLookupTest.kt": "class LocationLookupTest",
            "app/src/test/java/com/alfred/BugReportHandlerTest.kt": "class BugReportHandlerTest",
        }
        for relative_path, content in files.items():
            path = root / relative_path
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
        return str(root)

    def test_normalize_bug_report_payload_merges_structured_context(self):
        normalized = normalize_bug_report_payload(
            {
                "build_version": "1.0.0-beta",
                "environment": {"mode": "overlay", "device": "S21"},
                "logs": ["line 1", "line 2"],
            },
            source_product="alfred",
            title="Overlay issue",
            description="Chat is visible behind overlay.",
            conversation_id="conv-1",
            workspace_ref="",
            repo_ref="ortluk/Alfred",
            attachments=["screenshot.png"],
        )

        self.assertEqual(normalized["build_version"], "1.0.0-beta")
        self.assertEqual(normalized["environment"]["mode"], "overlay")
        self.assertEqual(normalized["logs"], "line 1\nline 2")
        self.assertEqual(normalized["attachments"], ["screenshot.png"])

    def test_triage_returns_structured_output_for_representative_bug_reports(self):
        workspace_ref = self._create_seeded_workspace()
        cases = [
            {
                "title": "Wake word missed first command",
                "description": "Background wake heard notification but no voice hits after that.",
                "expected": "speech_recognition",
            },
            {
                "title": "Overlay opens with main chat behind it",
                "description": "Overlay comes up over another app but main chat is visible behind it.",
                "expected": "overlay_ui",
            },
            {
                "title": "Rotation scrolls away from bottom",
                "description": "Main chat scroll no longer stays bottom bound after rotation.",
                "expected": "conversation_ui",
            },
            {
                "title": "Nearest walmart goes to the wrong city",
                "description": "Nearest walmart took me to Ogden even though I only said nearest walmart.",
                "expected": "location_navigation",
            },
            {
                "title": "Where am I says can't determine location",
                "description": "Asked where am I and got can't determine location.",
                "expected": "location_navigation",
            },
            {
                "title": "Email draft is blank after report a bug",
                "description": "Bug report opens email draft but there is no body content.",
                "expected": "bug_reporting",
            },
            {
                "title": "Orty lookup fallback failed",
                "description": "Cloud fallback looked unauthorized and Alfred said connection failed.",
                "expected": "orty_integration",
            },
            {
                "title": "Detailed plan crashed offline mode",
                "description": "Keep going and detailed plan crashed the local llama runtime with a native ggml abort.",
                "expected": "local_llm_runtime",
            },
            {
                "title": "Health says docker missing on Windows",
                "description": "Codey status reported docker missing even though Docker works through WSL.",
                "expected": "runtime_status",
            },
            {
                "title": "Let's play dnd sounds like a web browser",
                "description": "Friendly chat about d&d turns into website excerpts instead of conversation.",
                "expected": "conversation_quality",
            },
        ]

        for index, case in enumerate(cases, start=1):
            with self.subTest(case=index, title=case["title"]):
                task = {
                    "task_id": f"task-{index}",
                    "task_type": "bug_report",
                    "task_payload": normalize_bug_report_payload(
                        {
                            "build_version": "1.0.0-beta",
                            "environment": {"mode": "field"},
                            "reproduction_notes": "Reproduced on demand.",
                        },
                        source_product="codey" if index == 9 else "alfred",
                        title=case["title"],
                        description=case["description"],
                        conversation_id=f"conv-{index}",
                        workspace_ref=workspace_ref if index <= 8 else "",
                        repo_ref="ortluk/Alfred" if index <= 8 else "ortluk/Codey",
                        attachments=[],
                    ),
                }

                artifact = triage_bug_report(task, allowed_workspace_roots=[workspace_ref])

                self.assertEqual(artifact["artifact_type"], "bug_triage")
                self.assertTrue(artifact["read_only"])
                self.assertTrue(artifact["summary"])
                self.assertGreaterEqual(len(artifact["reproduction_plan"]), 2)
                self.assertIsInstance(artifact["evidence_gaps"], list)
                self.assertTrue(artifact["recommended_next_step"])
                self.assertEqual(
                    artifact["likely_subsystems"][0]["subsystem_id"],
                    case["expected"],
                )

        first_artifact = triage_bug_report(
            {
                "task_id": "task-related-files",
                "task_type": "bug_report",
                "task_payload": normalize_bug_report_payload(
                    {
                        "environment": {"mode": "background wake"},
                        "reproduction_notes": "Launch from another app.",
                    },
                    source_product="alfred",
                    title="Wake word drops follow up",
                    description="Wake word hits, overlay appears, then no recognizer capture.",
                    conversation_id="conv-files",
                    workspace_ref=workspace_ref,
                    repo_ref="ortluk/Alfred",
                    attachments=[],
                ),
            },
            allowed_workspace_roots=[workspace_ref],
        )
        self.assertTrue(
            any("HybridWakeWordDetector.kt" in path for path in first_artifact["related_files"])
        )


if __name__ == "__main__":
    unittest.main()
