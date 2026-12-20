from cody.knowledge import RepoIndex, languages
from cody.llm_patches import PatchGeneratorLLM


def kotlin_repo(tmp_path):
    base = tmp_path / "app/src/main/java/x/stt"
    base.mkdir(parents=True)
    (base / "SttEngine.kt").write_text("package x.stt\n\ninterface SttEngine {\n    fun listenOnce(): Int\n}\n")
    (base / "StubSttEngine.kt").write_text("package x.stt\n\n@Singleton\nclass StubSttEngine @Inject constructor() : SttEngine {\n    override fun listenOnce() = 0\n}\n")
    (base / "Other.kt").write_text("package x.stt\n\nabstract class Base<T>(val a: Int) : Foo(), Bar<T> {}\nobject Single : Thing\n")
    return tmp_path


def test_kotlin_supertypes_are_read_from_declaration_headers(tmp_path):
    idx = RepoIndex(kotlin_repo(tmp_path), tmp_path / "k.db")
    idx.refresh()
    assert idx.supertypes_of("StubSttEngine") == ["SttEngine"]
    assert idx.supertypes_of("Base") == ["Bar", "Foo"]
    assert idx.supertypes_of("Single") == ["Thing"]
    assert [i["name"] for i in idx.implementers("SttEngine")] == ["StubSttEngine"]


def test_python_and_cpp_supertypes(tmp_path):
    py = "class A(Base, mixin.M, metaclass=Meta):\n    pass\n"
    sym = languages.extract(languages.spec_for("a.py"), py.encode()).symbols
    assert languages.supertypes("python", py, sym) == [("A", "Base"), ("A", "M")]
    cp = "class W : public Base, private Other {\n};\n"
    sym = languages.extract(languages.spec_for("a.h"), cp.encode()).symbols
    assert languages.supertypes("cpp", cp, sym) == [("W", "Base"), ("W", "Other")]


def test_an_index_from_before_supertypes_is_rebuilt_once(tmp_path):
    import sqlite3
    repo = kotlin_repo(tmp_path)
    RepoIndex(repo, tmp_path / "k.db").refresh()
    db = sqlite3.connect(tmp_path / "k.db")
    db.execute("DELETE FROM supertypes"); db.execute("UPDATE meta SET value='1' WHERE key='schema_version'"); db.commit(); db.close()
    idx = RepoIndex(repo, tmp_path / "k.db")
    idx.refresh()
    assert idx.supertypes_of("StubSttEngine") == ["SttEngine"]


def test_the_patch_prompt_gets_implementers_and_names_that_do_not_exist(tmp_path, monkeypatch):
    repo = kotlin_repo(tmp_path / "alfred")
    import cody.llm_patches as lp
    kdir = tmp_path / "knowledge"
    kdir.mkdir()
    RepoIndex(repo, kdir / "alfred.db").refresh()
    monkeypatch.setattr(lp, "DEFAULT_SETTINGS", type("S", (), {"task_store_path": str(tmp_path / "tasks.db"), "ollama_primary_url": "", "primary_model": ""})())
    gen = PatchGeneratorLLM(workspace_path=repo)
    text = gen._related_code("StubSttEngine is bound but WhisperSttEngine was used before", [])
    assert "StubSttEngine is the ONLY non-test implementation of SttEngine" in text
    assert "NOT declared anywhere in the current code: WhisperSttEngine" in text


class Reply:
    def __init__(self, text):
        self.ok, self.response, self.error = True, text, ""


class Scripted:
    def __init__(self, *texts):
        self.texts, self.prompts = list(texts), []

    def chat(self, prompt, model):
        self.prompts.append(prompt)
        return Reply(self.texts.pop(0))


def diff_for(new_type):
    return ("```diff\n--- a/app/src/main/java/x/stt/StubSttEngine.kt\n+++ b/app/src/main/java/x/stt/StubSttEngine.kt\n"
            "@@ -3,1 +3,1 @@\n-class StubSttEngine @Inject constructor() : SttEngine {\n"
            f"+class StubSttEngine @Inject constructor() : SttEngine {{ val x = {new_type}()\n```")


def gate_setup(tmp_path, monkeypatch, *replies):
    import cody.llm_patches as lp
    repo = kotlin_repo(tmp_path / "alfred")
    (tmp_path / "knowledge").mkdir()
    RepoIndex(repo, tmp_path / "knowledge" / "alfred.db").refresh()
    monkeypatch.setattr(lp, "DEFAULT_SETTINGS", type("S", (), {"task_store_path": str(tmp_path / "tasks.db"), "ollama_primary_url": "", "primary_model": ""})())
    gen = PatchGeneratorLLM(workspace_path=repo)
    gen.client = Scripted(*replies)
    return gen


def test_a_patch_that_invents_a_class_is_refused_and_the_model_is_told_why(tmp_path, monkeypatch):
    gen = gate_setup(tmp_path, monkeypatch, diff_for("MadeUpEngine"), diff_for("StubSttEngine"))
    out = gen.generate_patches_for_bug("t", "see app/src/main/java/x/stt/StubSttEngine.kt", {"related_files": []})
    assert len(gen.client.prompts) == 2 and "MadeUpEngine" in gen.client.prompts[1]
    assert out and "MadeUpEngine" not in out[0]["new_content"]


def test_a_model_that_keeps_inventing_names_yields_no_patch(tmp_path, monkeypatch):
    gen = gate_setup(tmp_path, monkeypatch, diff_for("MadeUpEngine"), diff_for("AlsoMadeUp"))
    assert gen.generate_patches_for_bug("t", "see app/src/main/java/x/stt/StubSttEngine.kt", {"related_files": []}) == []
