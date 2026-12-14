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
