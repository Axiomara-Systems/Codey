import subprocess

import pytest

from cody import agent as ag


class Reply:
    def __init__(self, text):
        self.ok, self.response, self.error = True, text, ""


class Scripted:
    """A model that says exactly what the test tells it to, and records what it was shown."""

    def __init__(self, *replies):
        self.replies, self.seen = list(replies), []

    def chat_messages(self, messages, model):
        self.seen.append([dict(m) for m in messages])
        return Reply(self.replies.pop(0))


@pytest.fixture()
def repo(tmp_path):
    root = tmp_path / "alfred"
    (root / "app/src/main/java/x").mkdir(parents=True)
    (root / "app/src/main/java/x/Core.kt").write_text("package x\n\nfun bind() = Stub()\nfun other() = 1\n")
    (root / "app/src/main/java/x/Stub.kt").write_text("package x\n\nclass Stub : Engine\n")
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    subprocess.run(["git", "add", "."], cwd=root, check=True)
    return root


def make(repo, tmp_path, *replies, checker=None, **kw):
    client = Scripted(*replies)
    passing = lambda files: {"status": "ok", "detail": "compiled"}
    agent = ag.PatchAgent(repo, client=client, index=None, checker=checker or passing,
                          transcript_dir=tmp_path / "runs", **kw)
    return agent, client


def edit(old, new, path="app/src/main/java/x/Core.kt"):
    return f'<tool name="edit" path="{path}">\n<old>{old}</old>\n<new>{new}</new>\n</tool>'


def test_tool_calls_are_parsed_from_replies_with_chatter_around_them():
    assert ag.parse_tool('Let me look.\n<tool name="search" q="Stub" glob="*.kt"/>') == ("search", {"q": "Stub", "glob": "*.kt"}, "")
    name, attrs, body = ag.parse_tool(edit("a", "b"))
    assert name == "edit" and attrs["path"].endswith("Core.kt") and "<old>a</old>" in body
    assert ag.parse_tool("no tool here") is None


def test_the_prompt_is_the_short_one_codey_was_asked_for(repo, tmp_path):
    agent, client = make(repo, tmp_path, '<tool name="give_up">cannot</tool>')
    agent.run("Mic does nothing", "I tap it and nothing happens")
    first = client.seen[0][1]["content"]
    assert first.startswith("You are Codey, the autonomous coding expert for the Alfred Android Assistant System.")
    assert "These are your tools" in first and "This turn is a bug fix attempt. Here is the report:" in first
    assert "Mic does nothing" in first and len(first) < 2500


def test_search_read_and_outline_work_on_the_repository(repo, tmp_path):
    agent, _ = make(repo, tmp_path)
    assert "Core.kt:3:fun bind() = Stub()" in agent.tool_search({"q": "Stub()"}, "")
    assert "no matches" in agent.tool_search({"q": "NopeNope"}, "")
    out = agent.tool_read_file({"path": "app/src/main/java/x/Core.kt", "start": "3", "end": "4"}, "")
    assert "3: fun bind() = Stub()" in out and "of 4" in out
    assert agent.tool_read_file({"path": "../etc/passwd"}, "").startswith("error")
    assert agent.tool_read_file({"path": "missing.kt"}, "").startswith("error")


def test_an_edit_must_match_exactly_once_and_shows_in_later_reads(repo, tmp_path):
    agent, _ = make(repo, tmp_path)
    path = "app/src/main/java/x/Core.kt"
    assert "occurs 0 times" in agent.tool_edit({"path": path}, "<old>nothing</old><new>x</new>")
    assert "edited" in agent.tool_edit({"path": path}, "<old>fun bind() = Stub()</old><new>fun bind() = Real()</new>")
    assert "fun bind() = Real()" in agent.tool_read_file({"path": path}, "")
    assert "fun bind() = Stub()" in (repo / path).read_text()          # the real clone is untouched


def test_done_is_refused_until_the_latest_edit_has_been_checked(repo, tmp_path):
    path = "app/src/main/java/x/Core.kt"
    agent, _ = make(repo, tmp_path,
                    edit("fun other() = 1", "fun other() = 2"),
                    '<tool name="done">too early</tool>',
                    '<tool name="check"/>',
                    '<tool name="done">changed other()</tool>')
    patches = agent.run("t", "d")
    assert patches == [{"operation_type": "modify", "file_path": path, "old_content": "fun other() = 1",
                        "new_content": "fun other() = 2", "description": "changed other()"}]
    assert agent.outcome["result"] == "patches" and agent.outcome["steps"] == 4


def test_a_failed_check_is_shown_to_the_model_and_a_later_edit_must_be_rechecked(repo, tmp_path):
    results = iter([{"status": "broken", "detail": "Unresolved reference: Real"}, {"status": "ok", "detail": "compiled"}])
    agent, client = make(repo, tmp_path,
                         edit("fun bind() = Stub()", "fun bind() = Real()"),
                         '<tool name="check"/>',
                         edit("Real()", "Stub()"),
                         '<tool name="done">premature</tool>',
                         '<tool name="check"/>',
                         '<tool name="done">reverted to a name that exists</tool>',
                         checker=lambda files: next(results))
    patches = agent.run("t", "d")
    shown = " ".join(m["content"] for m in client.seen[2])
    assert "check FAILED" in shown and "Unresolved reference: Real" in shown
    assert len(patches) == 2 and agent.outcome["result"] == "patches"


def test_give_up_returns_no_patches_and_says_why(repo, tmp_path):
    agent, _ = make(repo, tmp_path, '<tool name="give_up">needs a new recognizer class</tool>')
    assert agent.run("t", "d") == []
    assert agent.outcome["result"] == "gave_up" and "recognizer" in agent.outcome["reason"]


def test_a_new_file_is_a_create_patch_and_can_be_edited_before_submission(repo, tmp_path):
    new = "app/src/main/java/x/Real.kt"
    agent, _ = make(repo, tmp_path,
                    f'<tool name="create_file" path="{new}"><content>package x\nclass Real : Engine\n</content></tool>',
                    edit("class Real : Engine", "class Real : Engine { }", path=new),
                    '<tool name="check"/>', '<tool name="done">added Real</tool>')
    patches = agent.run("t", "d")
    assert len(patches) == 1 and patches[0]["operation_type"] == "create" and "{ }" in patches[0]["new_content"]
    assert not (repo / new).exists()


def test_replies_without_a_tool_are_nudged_and_the_run_is_bounded(repo, tmp_path):
    agent, client = make(repo, tmp_path, "I think the bug is in Core.kt", "still thinking", max_steps=2)
    assert agent.run("t", "d") == []
    assert "Reply with one tool call" in client.seen[1][-1]["content"]
    assert "no submission after 2 steps" in agent.outcome["reason"]


def test_old_tool_output_is_dropped_when_the_conversation_gets_long(repo, tmp_path):
    messages = [{"role": "system", "content": "s"}, {"role": "user", "content": "task"}]
    for i in range(30):
        messages += [{"role": "assistant", "content": "ok"}, {"role": "user", "content": "x" * 6000}]
    ag.PatchAgent._trim(messages)
    assert sum(len(m["content"]) for m in messages) <= ag.HISTORY_CHARS + 6000
    assert messages[1]["content"] == "task" and messages[-1]["content"] == "x" * 6000
    assert messages[3]["content"] == "[omitted]"


def test_the_transcript_is_saved_for_review(repo, tmp_path):
    agent, _ = make(repo, tmp_path, '<tool name="give_up">no</tool>')
    agent.run("A title", "d")
    saved = list((tmp_path / "runs").glob("*.json"))
    assert len(saved) == 1 and "A title" in saved[0].read_text()


def test_bare_tags_and_thinking_blocks_are_accepted():
    assert ag.parse_tool("<think>hmm <search q=\"no\"/></think><done>all fixed</done>") == ("done", {}, "all fixed")
    assert ag.parse_tool("<search q=\"Stub\" glob=\"*.kt\"/>") == ("search", {"q": "Stub", "glob": "*.kt"}, "")
    assert ag.parse_tool("<edit path=\"a.kt\"><old>x</old><new>y</new></edit>")[0] == "edit"


def test_a_repeated_reply_is_called_out(repo, tmp_path):
    agent, client = make(repo, tmp_path, "thinking", "thinking", "thinking", max_steps=3)
    agent.run("t", "d")
    assert "same reply again" in client.seen[2][-1]["content"]


def test_paths_with_double_slashes_are_the_same_file(repo, tmp_path):
    agent, _ = make(repo, tmp_path)
    agent.tool_edit({"path": "app/src/main/java/x/Core.kt"}, "<old>Stub()</old><new>Real()</new>")
    reply = agent.tool_edit({"path": "app/src/main/java//x/./Core.kt"}, "<old>other()</old><new>another()</new>")
    assert reply.startswith("edited") and list(agent.files) == ["app/src/main/java/x/Core.kt"]
    assert "Real()" in agent.files["app/src/main/java/x/Core.kt"] and "another()" in agent.files["app/src/main/java/x/Core.kt"]
    assert agent._safe(".github/workflows/x.yml") == ".github/workflows/x.yml"
    assert agent._safe("../x") is None


def test_a_reply_cut_off_before_the_closing_tag_is_explained(repo, tmp_path):
    cut = '<tool name="create_file" path="app/src/test/java/x/T.kt"><content>package x\n\nclass T {'
    agent, client = make(repo, tmp_path, cut, '<tool name="give_up">stop</tool>')
    agent.run("t", "d")
    assert "cut off before the closing </tool>" in client.seen[1][-1]["content"]


def test_a_dropped_model_request_is_retried(repo, tmp_path, monkeypatch):
    monkeypatch.setattr(ag.time, "sleep", lambda s: None)
    agent, client = make(repo, tmp_path, "x", '<tool name="give_up">stop</tool>')
    real = client.chat_messages
    calls = []

    def flaky(messages, model):
        calls.append(1)
        if len(calls) == 1:
            r = Reply("")
            r.ok, r.error = False, "invalid_provider_response"
            return r
        return real(messages, model)

    client.chat_messages = flaky
    agent.run("t", "d")
    assert len(calls) >= 2 and agent.outcome["result"] == "gave_up" and "could not be reached" not in agent.outcome["reason"]
