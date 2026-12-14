import json

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from server import api, hub, store, worker


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("KODO_DEMO", "1")
    monkeypatch.setenv("KODO_HOME", str(tmp_path))
    with TestClient(api.app) as c:
        yield c


mission = dict(
    repo="local/bonjour",
    branch="main",
    model="Git local",
    prompt="Remplace Bonjour par Salut",
)


def test_trace_resume_and_detached_files(client, monkeypatch):
    i = client.post("/jobs", json=mission).json()["id"]
    url = "/jobs/" + i
    assert client.post(url + "/pause").status_code == 200
    worker.run(i)
    assert store.get(i)["state"] == "paused"
    assert client.post(url + "/resume").status_code == 200
    worker.run(i)
    j = client.get(url).json()
    assert j["state"] == "pushed" and j["steps"][-1]["status"] == "completed"
    assert {s["kind"] for s in j["steps"]} >= {
        "database",
        "git",
        "test",
        "file",
        "security",
        "repository",
    }
    assert any(s.get("proof") == j["sha"] and s["duration"] >= 0 for s in j["steps"])
    (store.root() / i / "repo").rename(store.root() / "detached")
    assert "Salut" in client.get(url + "/files?path=index.html").json()["content"]
    assert client.get(url + "/files?path=.env").json()["content"] == ""


def test_no_mutations_question(client):
    i = client.post("/jobs", json={**mission, "ask": True}).json()["id"]
    worker.run(i)
    j = store.get(i)
    assert j["state"] == "answered" and "sha" not in j
    n = client.post("/jobs", json={**mission, "parent": i}).json()["id"]
    assert store.get(n)["thread"][0]["answer"] == j["answer"]
    assert client.post("/jobs", json={**mission, "parent": "bad"}).status_code == 404


def test_policy(client, monkeypatch):
    assert (
        client.post("/jobs", json={**mission, "services": ["gmail"]}).status_code == 403
    )
    assert (
        client.post(
            "/connections",
            json={"name": "test", "repo": mission["repo"], "url": "http://localhost"},
        ).status_code
        == 403
    )
    assert client.post("/push", json={}).status_code == 409
    assert client.post("/hooks/bad", json={}).status_code == 403
    assert (
        client.post(
            "/capture",
            content=b"invalid",
            headers={"Content-Type": "application/octet-stream"},
        ).status_code
        == 422
    )
    monkeypatch.setenv("VERCEL_ENV", "preview")
    assert not store.demo()


def test_discovery_and_revoke(monkeypatch, client):
    config = {
        "type": "openapi",
        "url": "https://example.org/schema",
        "read": {
            "status": {
                "path": "/status",
                "url": "https://example.org/status",
                "fields": ["state"],
                "keywords": ["build"],
            }
        },
    }
    monkeypatch.setenv("KODO_VAULT_KEY", Fernet.generate_key().decode())
    monkeypatch.setattr(hub, "service", lambda *a: config)

    def fetch(method, url, headers, **kwargs):
        assert method == "GET" and headers["Authorization"] == "Bearer test-fixture"
        if url.endswith("/schema"):
            return {
                "paths": {
                    "/status": {"get": {"operationId": "status"}},
                    "/delete": {"post": {"operationId": "delete"}},
                }
            }, {}
        return {"state": "ok", "secret": "private"}, {}

    monkeypatch.setattr(hub, "request", fetch)
    assert list(hub.connect("demo", "repo", "svc", config["url"], "test-fixture")) == [
        "status"
    ]
    assert "test-fixture" not in json.dumps(store.setting("demo", "hub/repo/svc"))
    j = {
        "repo": "repo",
        "id": "a",
        "owner": "demo",
        "services": ["svc"],
        "prompt": "build",
    }
    assert hub.context(j, {"connections": {"svc": config}}) == {
        "svc/status": {"state": "ok"}
    }
    hub.connect("demo", "repo", "svc", "", "", True)
    with pytest.raises(ValueError):
        hub.context(j, {"connections": {"svc": config}})


def test_pause_after_patch(client, monkeypatch):
    from server import checks

    i = client.post("/jobs", json=mission).json()["id"]
    patch = checks.patch

    def pause(p, edits):
        patch(p, edits)
        assert client.post(f"/jobs/{i}/pause").status_code == 200

    monkeypatch.setattr(checks, "patch", pause)
    worker.run(i)
    assert store.get(i)["state"] == "paused" and store.get(i)["patched"]
    client.post(f"/jobs/{i}/resume")
    worker.run(i)
    assert store.get(i)["state"] == "pushed"


def test_v_config():
    from pathlib import Path

    config = json.loads(Path("vercel.json").read_text())
    assert config["rewrites"] == [
        {"source": "/(.*)", "destination": {"service": "web"}}
    ]
    assert config["services"]["web"]["bindings"] == [
        {"type": "service", "service": "app", "format": "url", "env": "KODO_API_URL"}
    ]
    assert config["services"]["app"]["entrypoint"] == "server.api:app"
    assert "KODO_API_URL" not in Path(".env.example").read_text()


def test_public_status_demo(client):
    r = client.get("/status")
    assert r.status_code == 200
    s = r.json()
    assert s["demo"] and s["ready"] and s["auth"] is None
    assert {c["id"] for c in s["checks"]} >= {"account", "database", "worker"}


def test_public_status_reports_missing_config_without_secrets(tmp_path, monkeypatch):
    for k in ("KODO_DEMO", "SUPABASE_URL", "SUPABASE_ANON_KEY", "SUPABASE_PUBLISHABLE_KEY",
              "NEXT_PUBLIC_SUPABASE_URL", "NEXT_PUBLIC_SUPABASE_ANON_KEY",
              "NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY", "DATABASE_URL",
              "REDIS_URL", "PROJECTS", "MODELS", "GITHUB_APP_ID"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("KODO_HOME", str(tmp_path))
    monkeypatch.setattr(store, "config", lambda name: {})
    with TestClient(api.app) as c:
        s = c.get("/status").json()
        assert not s["ready"] and s["auth"] is None
        failed = {x["id"] for x in s["checks"] if not x["ok"] and x["required"]}
        assert failed == {"account", "database", "queue", "projects", "models"}
        monkeypatch.setenv("SUPABASE_URL", "https://x.supabase.co")
        monkeypatch.setenv("SUPABASE_ANON_KEY", "anon")
        s = c.get("/status").json()
        assert s["auth"] == {"url": "https://x.supabase.co", "anon_key": "anon"}
        assert c.get("/studio").status_code == 401
        for k in ("SUPABASE_URL", "SUPABASE_ANON_KEY"):
            monkeypatch.delenv(k)
        monkeypatch.setenv("NEXT_PUBLIC_SUPABASE_URL", "https://y.supabase.co/")
        monkeypatch.setenv("NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY", "sb_publishable_x")
        s = c.get("/status").json()
        assert s["auth"] == {"url": "https://y.supabase.co", "anon_key": "sb_publishable_x"}


def test_worker_heartbeat(client):
    store.beat()
    s = client.get("/status").json()
    assert next(x for x in s["checks"] if x["id"] == "worker")["ok"]


def test_template_discovers_github_app_repositories(monkeypatch):
    from server import scm

    monkeypatch.delenv("KODO_DEMO", raising=False)
    monkeypatch.setenv(
        "PROJECTS",
        json.dumps({
            "*": {"users": ["u1"], "installation": 7, "local": False, "models": ["M"]},
            "me/pinned": {"branches": ["dev"]},
        }),
    )
    monkeypatch.setattr(scm, "has_key", lambda: True)
    monkeypatch.setattr(scm, "discover", lambda inst: {"me/a": "main", "me/pinned": "main"})
    got = store.projects("u1")
    assert set(got) == {"me/a", "me/pinned"}
    assert got["me/a"]["branches"] == ["main"] and got["me/a"]["installation"] == 7
    assert got["me/pinned"]["branches"] == ["dev"] and got["me/pinned"]["models"] == ["M"]
    assert store.projects("someone-else") == {}
    monkeypatch.setattr(scm, "discover", lambda inst: (_ for _ in ()).throw(OSError()))
    assert set(store.projects("u1")) == {"me/pinned"}


def test_private_key_from_env_with_escaped_newlines(monkeypatch):
    import jwt
    from cryptography.hazmat.primitives import serialization as ser
    from cryptography.hazmat.primitives.asymmetric import rsa

    from server import scm

    k = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = k.private_bytes(ser.Encoding.PEM, ser.PrivateFormat.PKCS8, ser.NoEncryption())
    monkeypatch.setenv("GITHUB_APP_ID", "42")
    monkeypatch.setenv("GITHUB_PRIVATE_KEY", pem.decode().replace("\n", "\\n"))
    monkeypatch.delenv("GITHUB_KEY_FILE", raising=False)
    assert scm.has_key()
    claims = jwt.decode(scm._app_jwt(), k.public_key(), algorithms=["RS256"])
    assert claims["iss"] == "42"


def test_wake_dispatches_github_actions(monkeypatch):
    from server import scm

    calls = []
    monkeypatch.delenv("KODO_DEMO", raising=False)
    monkeypatch.setenv("KODO_RUNNER", "github")
    monkeypatch.setattr(store, "queue", lambda: (_ for _ in ()).throw(OSError()))
    monkeypatch.setattr(scm, "dispatch", lambda: calls.append(1))
    store.wake("abc")
    assert calls == [1]


def test_drain_runs_ready_jobs_then_exits(client, monkeypatch):
    i = client.post("/jobs", json=mission).json()["id"]
    monkeypatch.setattr(worker.time, "sleep", lambda s: None)
    worker.drain(idle=0.05)
    assert store.get(i)["state"] == "pushed"


def test_explain_github_permission_error():
    import httpx

    from server import scm

    req = httpx.Request("POST", "https://api.github.com/x")
    resp = httpx.Response(
        422, json={"message": "The permissions requested are not granted to this installation."},
        request=req,
    )
    err = httpx.HTTPStatusError("x", request=req, response=resp)
    assert "Actions" in scm.explain(err) and "réessayez" in scm.explain(err)


def test_status_lists_missing_app_permissions(tmp_path, monkeypatch):
    from server import scm

    monkeypatch.delenv("KODO_DEMO", raising=False)
    monkeypatch.setenv("KODO_HOME", str(tmp_path))
    for k, v in {"KODO_RUNNER": "github", "KODO_RUNNER_REPO": "me/kodo",
                 "KODO_RUNNER_INSTALLATION": "1", "GITHUB_APP_ID": "2"}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setattr(scm, "has_key", lambda: True)
    monkeypatch.setattr(scm, "granted", lambda inst: {"contents": "write", "metadata": "read"})
    from server import status

    w = next(c for c in status.report()["checks"] if c["id"] == "worker")
    assert not w["ok"] and "Actions" in w["detail"] and "Pull requests" in w["detail"]
    monkeypatch.setattr(scm, "granted", lambda inst: dict.fromkeys(
        ("actions", "contents", "pull_requests"), "write"))
    w = next(c for c in status.report()["checks"] if c["id"] == "worker")
    assert w["ok"]


def test_kick_redispatches_once_per_minute_when_no_worker(monkeypatch):
    from server import scm

    class Q:
        keys = set()

        def set(self, k, v, nx=False, ex=None):
            if nx and k in self.keys:
                return False
            self.keys.add(k)
            return True

    q, calls = Q(), []
    monkeypatch.delenv("KODO_DEMO", raising=False)
    monkeypatch.setenv("KODO_RUNNER", "github")
    monkeypatch.setattr(store, "queue", lambda: q)
    monkeypatch.setattr(store, "last_beat", lambda: 0)
    monkeypatch.setattr(scm, "dispatch", lambda: calls.append(1))
    assert store.kick() and not store.kick() and calls == [1]
    q.keys.clear()
    monkeypatch.setattr(store, "last_beat", lambda: store.time.time())
    assert not store.kick() and calls == [1]
