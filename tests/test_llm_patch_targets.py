from pathlib import Path

from cody.llm_patches import PatchGeneratorLLM


def make(tmp_path):
    (tmp_path / "app/src/main/java/x/di").mkdir(parents=True)
    (tmp_path / "app/src/main/java/x/di/CoreModule.kt").write_text("class CoreModule\n")
    (tmp_path / "other").mkdir()
    (tmp_path / "other/Dup.kt").write_text("a")
    (tmp_path / "app/Dup.kt").write_text("b")
    return PatchGeneratorLLM(workspace_path=tmp_path)


def test_a_bare_file_name_in_the_report_is_found(tmp_path):
    gen = make(tmp_path)
    assert gen._files_named_in_report("see CoreModule.kt line 112") == ["app/src/main/java/x/di/CoreModule.kt"]


def test_an_ambiguous_name_is_not_guessed(tmp_path):
    assert make(tmp_path)._files_named_in_report("Dup.kt is wrong") == []


def test_an_invented_directory_prefix_is_corrected(tmp_path):
    gen = make(tmp_path)
    out = gen._fix_patch_paths([{"operation_type": "modify", "file_path": "app/src/main/java/com/alfred/CoreModule.kt"}])
    assert out[0]["file_path"] == "app/src/main/java/x/di/CoreModule.kt"


def test_a_patch_for_a_file_that_does_not_exist_is_dropped(tmp_path):
    gen = make(tmp_path)
    assert gen._fix_patch_paths([{"operation_type": "modify", "file_path": "nope/Missing.kt"}]) == []
    assert gen._fix_patch_paths([{"operation_type": "create", "file_path": "new/File.kt"}])
