"""Writing to the agent while it works, and what the conversation shows."""

import json

import pytest

from server import store, worker
from tests.fakes import tool
from tests.test_agent import FIX, ask, client, state  # noqa: F401

# ruff: noqa: F811
README = tool("edit_file", path="README.md", old="# Projet", new="# P2")


def say(client, i, text):
    return client.post(f"/jobs/{i}/message", json={"text": text})


def texts(request):
    return json.dumps(request[1]["contents"], ensure_ascii=False)


def test_a_message_reaches_the_agent_before_its_next_turn(client, fake):
    def first(_):
        assert say(client, i, "Change aussi le README").status_code == 200
        return [tool("read_file", path="calc.py")]

    fake.turns = [first, [README], "Fini."]
    i = ask(client)
    worker.run(i)
    j = state(client, i)
    assert j["state"] == "review" and j["files"][0]["path"] == "README.md"
    assert "Change aussi le README" not in texts(fake.requests[0])
    assert texts(fake.requests[1]).count("Change aussi le README") == 1
    message = next(s for s in j["steps"] if s["kind"] == "message")
    assert message["status"] == "completed"
    roles = [c["role"] for c in fake.requests[-1][1]["contents"]]
    assert all(a != b for a, b in zip(roles, roles[1:]))


def test_a_message_sent_during_the_last_turn_is_answered(client, fake):
    fake.turns = [lambda _: (say(client, i, "Et demain ?"), "Bonjour.")[1], "Demain aussi."]  # fmt: skip
    i = ask(client)
    worker.run(i)
    assert state(client, i)["answer"] == "Demain aussi."


@pytest.mark.parametrize("winner", ["request", "worker"])
def test_a_message_that_crosses_the_end_is_not_lost(client, fake, monkeypatch, winner):
    fake.turns = ["Bonjour."]
    i = ask(client)
    if winner == "worker":
        change, done = store.change, []

        def late(j, to, **kw):
            if to == "answered" and not done:
                done.append(store.trace(i, "message", "Encore", "queued"))
            return change(j, to, **kw)

        monkeypatch.setattr(store, "change", late)
        worker.run(i)
    else:
        worker.run(i)
        real, stale = store.get, dict(store.get(i), state="running")
        reads = iter([stale])
        monkeypatch.setattr(store, "get", lambda x: next(reads, None) or real(x))
        assert say(client, i, "Encore").status_code == 200
        assert real(i)["state"] == "queued"
    assert state(client, i)["state"] == "queued"
    fake.turns = ["Encore bonjour."]
    worker.run(i)
    assert state(client, i)["answer"] == "Encore bonjour."


def test_a_message_is_read_once_after_a_crash(client, fake):
    fake.turns = ["Bonjour."]
    i = ask(client)
    say(client, i, "Précision")
    worker.run(i)
    key = store.messages(i)[0][0]
    store.trace(i, "message", "Précision", "queued", key)  # died before marking it
    assert not store.unheard(store.get(i))


def test_messages_are_refused_when_nothing_runs(client, fake):
    fake.turns = ["Bonjour."]
    i = ask(client)
    worker.run(i)
    assert say(client, i, "Trop tard").status_code == 409
    j = ask(client, "Autre")
    assert say(client, j, "ghp_" + "a1" * 20).status_code == 422
    other = client.post(
        f"/jobs/{j}/message", json={"text": "x"}, headers={"Authorization": "Bearer bob"}
    )  # fmt: skip
    assert other.status_code in (401, 404)


def test_follow_ups_and_retries_remember_the_messages(client, fake):
    fake.turns = [(400, {"message": "x"})]
    i = ask(client, "Corrige")
    say(client, i, "Sans toucher aux tests")
    worker.run(i)
    again = client.post(f"/jobs/{i}/retry").json()["id"]
    assert "Sans toucher aux tests" in store.get(again)["prompt"]


def test_steps_carry_the_words_and_the_patch_of_each_edit(client, fake):
    fake.turns = [[{"text": "Je corrige l’addition."}, FIX[1][0]], "Fini."]
    i = ask(client)
    worker.run(i)
    steps = state(client, i)["steps"]
    assert any(s.get("text") == "Je corrige l’addition." for s in steps)
    edit = next(s for s in steps if s["kind"] == "edit")
    assert edit["additions"] == edit["deletions"] == 1
    assert "-    return a - b" in edit["patch"] and "+    return a + b" in edit["patch"]
