import os
import textwrap
import time
from pathlib import Path

import pytest

from cody.knowledge import RepoIndex


def write(root: Path, rel: str, body: str) -> None:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(textwrap.dedent(body), encoding="utf-8")


@pytest.fixture()
def repo(tmp_path):
    root = tmp_path / "repo"
    write(root, "pkg/__init__.py", "")
    write(root, "pkg/core.py", """\
        class Engine:
            def start(self):
                return helper()

        def helper():
            return 1
        """)
    write(root, "pkg/cli.py", """\
        import os
        from pkg.core import Engine
        from . import core
        """)
    write(root, "app/src/main/java/com/x/Greeter.kt", """\
        package com.x

        import com.x.util.Names

        class Greeter(val n: Int) : Base() {
            fun greet(): String { return Names.of(n) }
            companion object { fun make() = Greeter(1) }
        }
        object Single { val v = 1 }
        fun topLevel(a: Int) = a
        """)
    write(root, "app/src/main/java/com/x/util/Names.kt", """\
        package com.x.util
        object Names { fun of(n: Int) = n.toString() }
        """)
    write(root, "native/engine.cpp", """\
        #include "engine.h"
        #include <vector>
        namespace eng {
        class Runner { public: void go() {} };
        int Runner_helper(int a) { return a; }
        }
        void Free::stop() {}
        """)
    write(root, "native/engine.h", "#pragma once\nstruct Cfg { int a; };\n")
    return root, tmp_path / "idx.db"


def test_python_symbols_and_scope(repo):
    root, db = repo
    idx = RepoIndex(root, db)
    idx.refresh()
    syms = {(s["name"], s["kind"], s["scope"]) for s in idx.symbols_for_file("pkg/core.py")}
    assert ("Engine", "class", "") in syms
    assert ("start", "method", "Engine") in syms
    assert ("helper", "function", "") in syms


def test_kotlin_symbols_and_package(repo):
    root, db = repo
    idx = RepoIndex(root, db)
    idx.refresh()
    path = "app/src/main/java/com/x/Greeter.kt"
    syms = {(s["name"], s["kind"]) for s in idx.symbols_for_file(path)}
    assert ("Greeter", "class") in syms
    assert ("greet", "method") in syms
    assert ("Single", "object") in syms
    assert ("topLevel", "function") in syms
    assert idx.file_info(path)["package"] == "com.x"


def test_cpp_symbols(repo):
    root, db = repo
    idx = RepoIndex(root, db)
    idx.refresh()
    syms = {(s["name"], s["kind"]) for s in idx.symbols_for_file("native/engine.cpp")}
    assert ("eng", "namespace") in syms
    assert ("Runner", "class") in syms
    assert ("Free::stop", "method") in syms
    assert ("Cfg", "struct") in {(s["name"], s["kind"]) for s in idx.symbols_for_file("native/engine.h")}


def test_import_resolution(repo):
    root, db = repo
    idx = RepoIndex(root, db)
    idx.refresh()
    py = {i["target"]: (i["status"], i["resolved_path"]) for i in idx.imports_of("pkg/cli.py")}
    assert py["os"][0] == "external"
    assert py["pkg.core"] == ("resolved", "pkg/core.py")
    kt = idx.imports_of("app/src/main/java/com/x/Greeter.kt")
    assert kt[0]["resolved_path"] == "app/src/main/java/com/x/util/Names.kt"
    cpp = {i["target"]: i["status"] for i in idx.imports_of("native/engine.cpp")}
    assert cpp == {"engine.h": "resolved", "vector": "external"}


def test_blast_radius_and_importers(repo):
    root, db = repo
    idx = RepoIndex(root, db)
    idx.refresh()
    assert "pkg/cli.py" in idx.importers_of("pkg/core.py")
    assert idx.blast_radius("pkg/core.py") == ["pkg/cli.py"]


def test_symbol_at_is_innermost_first(repo):
    root, db = repo
    idx = RepoIndex(root, db)
    idx.refresh()
    hits = idx.symbol_at("pkg/core.py", 3)
    assert [h["name"] for h in hits] == ["start", "Engine"]


def test_incremental_refresh_and_staleness(repo):
    root, db = repo
    idx = RepoIndex(root, db)
    first = idx.refresh()
    assert first.added >= 6 and first.changed == 0
    assert not idx.is_stale()
    again = idx.refresh()
    assert again.added == 0 and again.changed == 0 and again.unchanged == first.added + first.skipped - first.skipped

    time.sleep(0.01)
    write(root, "pkg/core.py", "def only_one():\n    return 2\n")
    assert idx.stale_paths() == ["pkg/core.py"]
    res = idx.refresh()
    assert res.changed == 1
    assert [s["name"] for s in idx.symbols_for_file("pkg/core.py")] == ["only_one"]
    assert idx.find_symbol("Engine") == []

    (root / "pkg/cli.py").unlink()
    res = idx.refresh()
    assert res.removed == 1
    assert idx.imports_of("pkg/cli.py") == []


def test_touch_without_change_is_not_reindexed(repo):
    root, db = repo
    idx = RepoIndex(root, db)
    idx.refresh()
    os.utime(root / "pkg/core.py", None)
    assert idx.is_stale()
    res = idx.refresh()
    assert res.changed == 0 and not idx.is_stale()


def test_excluded_dirs_and_large_files(repo):
    root, db = repo
    write(root, "build/gen.py", "def g(): pass\n")
    write(root, ".venv/x.py", "def v(): pass\n")
    (root / "big.py").write_text("x = 1\n" * 300_000)
    idx = RepoIndex(root, db)
    idx.refresh()
    assert idx.file_info("build/gen.py") is None
    assert idx.file_info(".venv/x.py") is None
    big = idx.file_info("big.py")
    assert big["status"] == "skipped" and "large" in big["reason"]


def test_syntax_errors_fail_quiet(repo):
    root, db = repo
    write(root, "pkg/broken.py", "def ok():\n    pass\n\ndef bad(:\n")
    idx = RepoIndex(root, db)
    idx.refresh()
    info = idx.file_info("pkg/broken.py")
    assert info["status"] == "ok" and "syntax errors" in info["reason"]
    assert any(s["name"] == "ok" for s in idx.symbols_for_file("pkg/broken.py"))


def test_notes_survive_refresh_and_rebuild(repo):
    root, db = repo
    idx = RepoIndex(root, db)
    idx.refresh()
    idx.add_note("device-bound", "Hexagon dispatch; never verify from emulator",
                 path="native/engine.cpp", source="task-1")
    idx.refresh()
    idx.close()
    reopened = RepoIndex(root, db)
    reopened.refresh()
    notes = reopened.notes_for(path="native/engine.cpp")
    assert len(notes) == 1 and notes[0]["topic"] == "device-bound"
    ctx = reopened.context_for(["native/engine.cpp"])
    assert ctx["notes"][0]["source"] == "task-1"
    with pytest.raises(ValueError):
        reopened.add_note("", "x")


def test_read_only_mode(repo):
    root, db = repo
    RepoIndex(root, db).refresh()
    ro = RepoIndex(root, db, read_only=True)
    assert ro.find_symbol("helper")
    with pytest.raises(PermissionError):
        ro.refresh()
    with pytest.raises(PermissionError):
        ro.add_note("a", "b")


def test_missing_grammar_is_skipped_not_fatal(repo, monkeypatch):
    from cody.knowledge import languages
    monkeypatch.setattr(languages, "_LANG_CACHE", {"kotlin": None})
    root, db = repo
    idx = RepoIndex(root, db)
    res = idx.refresh()
    assert res.skipped >= 2
    info = idx.file_info("app/src/main/java/com/x/util/Names.kt")
    assert info["status"] == "skipped" and "grammar" in info["reason"]
    assert idx.file_info("pkg/core.py")["status"] == "ok"


def test_knowledge_base_refreshes_each_repo_and_isolates_failures(repo, tmp_path):
    from cody.knowledge.base import KnowledgeBase, repos_from_env
    root, _ = repo
    assert repos_from_env({"CODEY_KNOWLEDGE_REPOS": "a=/x, b = /y,junk,=/z"}) == {"a": "/x", "b": "/y"}
    kb = KnowledgeBase({"good": str(root), "bad": "/nonexistent/dir"}, tmp_path / "kb")
    report = kb.refresh_all()
    assert report["repos"] == 2
    assert report["good"]["added"] >= 6
    assert kb.index("good").find_symbol("helper")
    assert "bad" in report
    with pytest.raises(KeyError):
        kb.index("nope")


def test_knowledge_endpoints(repo, tmp_path, monkeypatch):
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient
    from cody import api_ui
    from cody.knowledge.base import KnowledgeBase
    root, _ = repo
    monkeypatch.setattr(api_ui, "KNOWLEDGE", KnowledgeBase({"r": str(root)}, tmp_path / "kb"))
    client = TestClient(api_ui.app)
    assert client.post("/knowledge/r/refresh").json()["added"] >= 6
    assert client.get("/knowledge/r/symbols", params={"name": "helper"}).json()["symbols"][0]["path"] == "pkg/core.py"
    assert client.get("/knowledge/r/symbols", params={"path": "pkg/core.py", "line": 3}).json()["symbols"][0]["name"] == "start"
    assert client.get("/knowledge/r/context", params={"paths": "pkg/core.py"}).json()["blast_radius"] == ["pkg/cli.py"]
    assert client.post("/knowledge/r/notes", json={"topic": "t", "body": "b", "path": "pkg/core.py"}).status_code == 200
    assert client.post("/knowledge/r/notes", json={"topic": "", "body": "b"}).status_code == 400
    assert client.get("/knowledge/nope/symbols", params={"name": "x"}).status_code == 404
    assert client.get("/knowledge").json()["repos"] == ["r"]


def test_index_can_be_used_from_another_thread(tmp_path):
    import threading
    (tmp_path / "a.py").write_text("def f():\n    return 1\n")
    idx = RepoIndex(tmp_path, tmp_path / "k.db")
    idx.refresh()
    out = {}
    t = threading.Thread(target=lambda: out.update(stats=idx.stats()))
    t.start(); t.join()
    assert out["stats"]
