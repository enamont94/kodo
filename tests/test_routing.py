"""Who runs what: questions at once in the API, work that needs commands on Actions."""

import time

import pytest

from server import agent, api, scm, store, worker


@pytest.fixture
def actions(fake, monkeypatch):
    monkeypatch.setenv("KODO_RUNNER", "github")
    monkeypatch.setenv("KODO_ALLOW_ACTIONS", "1")
    runs = []
    monkeypatch.setattr(scm, "dispatch", lambda: runs.append(1) or 42)
    monkeypatch.setattr(api, "poke", lambda: pytest.fail("endless wake-up"))
    fake.runs = runs
    return fake


def create(prompt="Explique le rôle de calc.py en détail", **more):
    return store.create(
        "alice", dict(repo="org/project", branch="main", prompt=prompt, **more)
    )


def test_a_question_starts_at_once_without_a_worker(actions):
    i = create(ask=True)
    actions.turns = ["Une addition."]
    api.launch(i).join(20)
    assert store.get(i)["state"] == "answered" and not actions.runs
    model, body = actions.requests[0]
    assert body["generationConfig"]["thinkingConfig"] == {"thinkingLevel": "LOW"}
    sent = str(body["contents"])
    assert "tests/test_calc.py" in sent and "# Projet" in sent  # overview included
    assert "never-leaves" not in sent


def test_a_change_waits_for_actions_even_when_the_studio_is_open(actions):
    i = create()
    assert api.launch(i) is None and actions.runs == [1]
    api.launch().join(20)  # what every visit of the studio does
    assert store.get(i)["state"] == "queued" and not actions.requests
    store.queue().delete("kodo:kick", "kodo:drive:all")
    api.launch().join(20)
    assert actions.runs == [1, 1]  # asked again: nobody had taken it


def test_without_actions_the_change_is_still_made_and_says_untested(
    actions, monkeypatch
):
    def down():
        raise OSError("down")

    monkeypatch.setattr(scm, "dispatch", down)
    i = create()
    actions.turns = [
        [agent_tool("write_file", path="new.py", content="x = 1\n")],
        "Fichier ajouté.",
    ]
    api.launch(i).join(20)
    j = store.get(i)
    assert j["state"] == "review" and j["tests"]["status"] == "not_run"


def test_a_change_is_not_left_waiting_for_ever(actions, monkeypatch):
    j = store.get(create())
    assert store.elsewhere(j) and not worker.mine()
    j["_updated"] = time.time() - 400
    assert not store.elsewhere(j)
    store.queue().set("kodo:executes", 1)  # a worker is alive, only busy
    assert store.elsewhere(j)


def test_publication_never_waits_for_actions(actions):
    j = store.get(create())
    assert not store.elsewhere({**j, "state": "approved"})


def test_a_model_without_thinking_levels_still_answers(actions):
    i = create(ask=True)
    actions.turns = [(400, {"message": "thinking level is not supported"}), "Voilà."]
    api.launch(i).join(20)
    assert store.get(i)["answer"] == "Voilà."


def test_a_greeting_downloads_nothing(actions):
    i = create("Bonjour", ask=True)
    actions.turns = ["Bonjour !"]
    api.launch(i).join(20)
    assert "untrusted" not in str(actions.requests[0][1]["contents"])


def agent_tool(name, **args):
    assert name in agent.KINDS
    return {"functionCall": {"name": name, "args": args, "id": "1"}}
