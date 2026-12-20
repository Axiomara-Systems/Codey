from cody import agent as ag
from cody.episodes import EpisodeStore, kind_of, render

from tests.test_agent import Reply, Scripted, edit, make, repo  # noqa: F401  (repo is a fixture)

SEARCH = '<tool name="search" q="Stub"/>'
READ = '<tool name="read_file" path="app/src/main/java/x/Core.kt"/>'


def store(tmp_path):
    return EpisodeStore(tmp_path / "episodes.db")


def test_every_attempt_leaves_an_episode_with_the_agents_lessons(repo, tmp_path):
    eps = store(tmp_path)
    agent, _ = make(repo, tmp_path, READ, '<tool name="give_up">cannot tell</tool>',
                    "The cause is the stub binding in Core.kt. Next time start with find_symbol Stub.",
                    episodes=eps, task_id="t1")
    agent.run("Mic broken", "Stub engine is bound")
    [row] = eps.recall("alfred", "Mic broken", "stub engine")
    assert row["outcome"] == "gave_up" and row["task_id"] == "t1"
    assert "app/src/main/java/x/Core.kt" in row["files_read"]
    assert "stub binding in Core.kt" in row["lessons"]


def test_a_patch_attempt_is_remembered_and_the_verdict_is_added_later(repo, tmp_path):
    eps = store(tmp_path)
    agent, _ = make(repo, tmp_path, edit("Stub()", "Real()"), "<tool name=\"check\"/>", "<tool name=\"done\">bound Real</tool>",
                    "Rebinding fixed the symptom.", episodes=eps, task_id="t2")
    agent.run("Mic broken", "Stub engine is bound")
    assert eps.set_verdict("t2", "no_regression", "nothing proven") == 1
    [row] = eps.recall("alfred", "Mic broken", "stub")
    assert (row["outcome"], row["verdict"]) == ("patches", "no_regression")
    assert kind_of(row["outcome"], row["verdict"]) == "near miss"
    assert "near miss" in render([row]) and "Core.kt" in render([row])


def test_lessons_fall_back_to_plain_facts_when_the_model_cannot_answer(repo, tmp_path):
    eps = store(tmp_path)
    agent, _ = make(repo, tmp_path, READ, '<tool name="give_up">no</tool>', episodes=eps)   # no reply left for the question
    agent.run("Mic broken", "Stub engine")
    [row] = eps.recall("alfred", "Mic broken", "stub")
    assert "gave_up" in row["lessons"] and "Core.kt" in row["lessons"]


def test_a_new_attempt_is_shown_the_closest_earlier_episode(repo, tmp_path):
    eps = store(tmp_path)
    eps.save(repo="alfred", task_id="old", title="Stub engine bound in release", report="the stub engine is bound",
             outcome="gave_up", steps=100, files_read=["x.kt"], files_edited=[], lessons="Look at CoreModule first.")
    eps.save(repo="other", task_id="o", title="Stub engine somewhere else", report="stub engine", outcome="gave_up",
             steps=3, files_read=[], files_edited=[], lessons="WRONG REPO")
    agent, client = make(repo, tmp_path, '<tool name="give_up">x</tool>', "lessons", episodes=eps)
    agent.run("Mic broken", "The stub engine is bound")
    first_prompt = client.seen[0][1]["content"]
    assert "Look at CoreModule first." in first_prompt and "WRONG REPO" not in first_prompt


def test_nothing_is_added_to_the_prompt_when_no_episode_matches(repo, tmp_path):
    agent, client = make(repo, tmp_path, '<tool name="give_up">x</tool>', "lessons", episodes=store(tmp_path))
    agent.run("Mic broken", "Stub engine")
    assert "earlier attempts" not in client.seen[0][1]["content"]


def test_budget_notes_push_an_agent_that_only_reads(repo, tmp_path):
    steps = [SEARCH] * 12 + ['<tool name="give_up">x</tool>', "lessons"]
    agent, client = make(repo, tmp_path, *steps, max_steps=20, episodes=store(tmp_path))
    agent.run("t", "d")
    shown = [m["content"] for m in client.seen[-1] if m["role"] == "user"]
    assert any("[step 8 of 20] You have not changed anything yet" in m for m in shown)
    assert any("[step 14 of 20]" in m for m in shown) is False      # the run ended before step 14
    assert agent._budget_note(10) == "[10 steps left] Submit with done, or give_up and state your findings."


def test_budget_note_asks_for_check_when_edited_but_unchecked(repo, tmp_path):
    agent, _ = make(repo, tmp_path, max_steps=20, episodes=store(tmp_path))
    agent.tool_edit({"path": "app/src/main/java/x/Core.kt"}, "<old>Stub()</old><new>Real()</new>")
    assert "edited but not checked" in agent._budget_note(14)
    assert agent._budget_note(3) == ""


def test_store_failures_never_break_an_attempt(repo, tmp_path):
    broken = EpisodeStore(tmp_path)          # a directory, not a database file
    agent, _ = make(repo, tmp_path, '<tool name="give_up">x</tool>', "lessons", episodes=broken)
    assert agent.run("t", "d") == []
