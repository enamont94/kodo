import json

import httpx
import pytest
from fastapi.testclient import TestClient

from server import api, direct, gateway, inspection, store


def test_vercel_no_actions(monkeypatch):
    monkeypatch.delenv("KODO_DEMO", raising=False)
    monkeypatch.delenv("KODO_ALLOW_ACTIONS", raising=False)
    monkeypatch.setenv("VERCEL", "1")
    monkeypatch.setenv("KODO_RUNNER", "github")
    assert store.direct_mode()


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("KODO_DEMO", "1")
    monkeypatch.setenv("KODO_HOME", str(tmp_path))
    monkeypatch.setattr(store, "direct_mode", lambda: True)
    monkeypatch.setattr(store, "persistent", lambda: False)
    monkeypatch.setattr(inspection.scm, "reader", lambda *args: "test")
    client_cls = httpx.Client
    monkeypatch.setattr(
        httpx,
        "Client",
        lambda **kw: client_cls(
            transport=httpx.MockTransport(
                lambda req: pytest.fail("unexpected network")
            ),
            **kw,
        ),
    )
    monkeypatch.setattr(store, "wake", lambda i: pytest.fail("worker dispatched"))
    monkeypatch.setattr(
        inspection,
        "sources",
        lambda *a: (
            "123456789",
            {"page.tsx": "Bonjour\n", "api.py": "from fastapi import FastAPI"},
        ),
    )
    with TestClient(api.app) as c:
        yield c


def submit(c, prompt):
    result = c.post(
        "/jobs",
        json={
            "prompt": prompt,
            "repo": "local/bonjour",
            "branch": "main",
            "model": "offline",
        },
    )
    assert result.status_code == 200
    return c.get("/jobs/" + result.json()["id"]).json()


def test_explain_offline(client, monkeypatch):
    def offline(*a):
        raise httpx.TimeoutException("offline")

    monkeypatch.setattr(direct, "assist", offline)
    j = submit(client, "explique")
    assert j["state"] == "answered" and "FastAPI" in j["answer"]
    assert "provider" not in j and "workflow" not in j
    assert j["direct"] and store.next_job() is None


def test_draft_never_publishes(client):
    j = submit(client, "Remplace Bonjour par Salut dans page.tsx")
    assert j["state"] == "draft" and "+Salut" in j["diff"]
    assert client.post("/jobs/" + j["id"] + "/approve").status_code == 409
    assert "sha" not in j


def test_free_route_never_includes_private_code(client, monkeypatch):
    model = {"free": True, "id": "test/qwen:free"}
    monkeypatch.setattr(gateway, "registry", lambda: {"m": model})
    monkeypatch.setattr(
        gateway, "endpoint", lambda m: ("https://openrouter.ai/api/v1", "test")
    )
    calls = []

    def chat(url, **kwargs):
        calls.append(kwargs["json"])
        return httpx.Response(
            200,
            request=httpx.Request("POST", url),
            json={"choices": [{"message": {"content": "Résumé"}}]},
        )

    monkeypatch.setattr(httpx, "post", chat)
    job = {"id": "job", "model": "m", "prompt": "explique"}
    cfg = {"local": False, "models": ["m"]}
    files = {"private.py": "private source"}
    assert direct.assist(job, cfg, files, [], True) == "Résumé"
    assert "private" not in json.dumps(calls)
    assert set(calls[0]["provider"]["max_price"].values()) == {0}
    model["id"] = "test/paid"
    assert direct.assist(job, cfg, files, [], True) is None
    assert len(calls) == 1


def test_logo_draft_and_existing_animation(client, monkeypatch):
    files = {"styles.css": ".logo { width: 30px; }\n"}
    monkeypatch.setattr(inspection, "sources", lambda *a: ("abc", files))
    prompt = "Je veux que tu m’animes le logo quand je lance le site"
    j = submit(client, prompt)
    assert j["state"] == "draft" and "prefers-reduced-motion" in j["diff"]
    files["styles.css"] = (
        ".hero .mark {animation: kodo-enter 650ms;}\n@keyframes kodo-enter {}"
    )
    j = submit(client, prompt)
    assert "déjà animé" in j["answer"] and "diff" not in j


def test_reject_ambiguous_or_unknown_target():
    for path in ["a.py", "other.py"]:
        with pytest.raises(ValueError):
            direct.validated_diff(
                {"a.py": "foo foo"}, [{"path": path, "old": "foo", "new": "bar"}]
            )


def test_retry_free_model_and_prepare_private_draft(client, monkeypatch):
    models = {n: {"id": n + ":free", "free": True} for n in ["offline", "backup"]}
    monkeypatch.setattr(gateway, "registry", lambda: models)
    monkeypatch.setattr(
        gateway, "endpoint", lambda m: ("https://openrouter.ai/api/v1", "test")
    )
    monkeypatch.setattr(
        store,
        "projects",
        lambda user: {
            "local/bonjour": {
                "branches": ["main"],
                "models": list(models),
                "local": False,
            }
        },
    )
    calls = []

    def chat(url, **kwargs):
        payload = kwargs["json"]
        assert "page.tsx" not in json.dumps(payload)
        calls.append(payload["model"])
        message = json.dumps(
            {"answer": "Nouveau titre", "old": "Bonjour", "new": "Salut"}
        )
        return httpx.Response(
            429 if len(calls) == 1 else 200,
            request=httpx.Request("POST", url),
            json={"choices": [{"message": {"content": message}}]},
        )

    monkeypatch.setattr(httpx, "post", chat)
    j = submit(client, "Peux-tu changer Bonjour en Salut ?")
    assert calls == ["offline:free", "backup:free"]
    assert j["state"] == "draft" and "+Salut" in j["diff"]
    assert j["provider"] == "backup" and "inspection" not in j


def test_followup_changes_only_the_duration():
    j = {"prompt": "Mets plutôt 900 ms", "thread": [{"prompt": "Anime le logo"}]}
    css = ".hero .mark { width: 65px; }\n.hero .mark,\n.brand .mark { animation: fade 650ms ease; }\n"
    assert "900 ms" in direct.local_answer(j, {"style.css": css})
    assert "+.brand .mark { animation: fade 900ms ease; }" in j["diff"]
