import json

import pytest
from fastapi.testclient import TestClient

from server import api, checks, gateway, scm, store, worker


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


def test_flow(client):
    i = client.post("/jobs", json=mission).json()["id"]
    worker.run(store.next_job())
    j = client.get("/jobs/" + i).json()
    assert j["state"] == "pushed", j["events"]
    assert "+<h1>Salut</h1>" in j["diff"]
    assert j["sha"] in client.get(f"/jobs/{i}/events").text
    assert client.get(f"/jobs/{i}/files?q=Salut").json()["files"] == ["index.html"]
    d = store.root() / "bonjour.git"
    assert scm.git(d, "rev-parse", j["head"]).strip() == j["sha"]
    assert client.post(f"/jobs/{i}/merge").status_code == 409
    k = client.post(f"/jobs/{i}/rollback").json()["id"]
    worker.run(k)
    reverted = store.get(k)
    assert reverted["state"] == "pushed", store.events(k)
    assert scm.git(d, "diff", "main", reverted["head"]) == ""
    print("Git local", j["sha"], reverted["sha"])


def test_stop(client):
    i = client.post("/jobs", json=mission).json()["id"]
    client.post(f"/jobs/{i}/stop")
    worker.run(i)
    assert store.get(i)["state"] == "stopped"
    assert client.post(f"/jobs/{i}/retry").json()["id"] != i


def test_fail(client):
    i = client.post(
        "/jobs", json={**mission, "prompt": "Remplace absent par Hello"}
    ).json()["id"]
    worker.run(i)
    assert store.get(i)["state"] == "failed"
    assert (store.root() / i / "repo").exists()
    assert not scm.git(store.root() / "bonjour.git", "branch", "--list", "kodo/*")


def test_access(client):
    for k, v in [
        ("repo", "other/repo"),
        ("branch", "prod"),
        ("prompt", "password=supersecret"),
    ]:
        assert client.post("/jobs", json={**mission, k: v}).status_code in (403, 422)
    i = store.create("another", mission)
    assert client.get("/jobs/" + i).status_code == 404


@pytest.mark.parametrize(
    "name",
    [
        "../foo.py",
        "/tmp/x.js",
        ".env",
        ".github/a.js",
        "x.test.js",
        "tests/x.py",
        "x/../../a.js",
        "package.json",
        "token.key",
        "__tests__/a.ts",
        "dir/.env.js",
    ],
)
def test_paths(name):
    assert not checks.safe(name)


def test_symlink(tmp_path):
    (tmp_path / "link").symlink_to(tmp_path.parent)
    with pytest.raises(ValueError):
        checks.target(tmp_path, "link/main.py")


def test_policy(monkeypatch):
    monkeypatch.setenv(
        "MODELS",
        json.dumps({"a": {"free": False}, "b": {"free": True}, "c": {"local": True}}),
    )
    monkeypatch.delenv("FREE_ONLY", raising=False)
    cfg = dict(local=False, models=["a", "b"])
    assert not gateway.allowed(cfg, "a") and gateway.allowed(cfg, "b")
    assert not gateway.allowed({}, "b") and gateway.allowed({}, "c")
    monkeypatch.setenv("FREE_ONLY", "false")
    assert not gateway.allowed(cfg, "a")
    assert gateway.allowed(dict(cfg, paid=["a"]), "a")


def test_docker():
    cmd = checks.docker_args("kodo", "/stage", "test", "pytest")
    assert "--network=none" in cmd and "--read-only" in cmd and "--cap-drop=ALL" in cmd
    assert "docker.sock" not in str(cmd)


def test_roles():
    from server.team import roles

    assert roles("une page responsive", 18) == ["Architect", "Designer"]
    assert not roles("fix", 3)


def test_merge_protections(monkeypatch):
    monkeypatch.delenv("KODO_DEMO", raising=False)
    job = dict(pr=4, sha="expected", branch="main", base="base")

    def blocked(j, cfg, method, path, **args):
        assert method == "GET"
        if path.startswith("/branches/"):
            return {"protected": True}
        return dict(
            head={"sha": "expected"},
            base={"ref": "main", "sha": "base"},
            mergeable_state="blocked",
        )

    monkeypatch.setattr(scm, "api", blocked)
    with pytest.raises(ValueError):
        scm.merge(job, {})
    with pytest.raises(ValueError):
        scm.merge(job, dict(merge=True))


def test_publish_tampering(client):
    i = client.post("/jobs", json=mission).json()["id"]
    j = store.get(i)
    p = store.root() / "check"
    scm.clone(j, {}, p)
    checks.patch(p, [dict(path="index.html", old="Bonjour", new="Salut")])
    checks.review(p, j)
    checks.patch(p, [dict(path="index.html", old="Salut", new="Oops")])
    with pytest.raises(ValueError):
        scm.publish(j, {}, p)


@pytest.mark.parametrize("status", [429, 503])
def test_fallback(client, monkeypatch, status):
    from collections import Counter

    class Cache:
        def __init__(self):
            self.c = Counter()

        def exists(self, k):
            return self.c[k] > 0

        def incr(self, k):
            self.c[k] += 1
            return self.c[k]

        def expire(self, *args):
            pass

        def setex(self, k, t, v):
            self.c[k] = t

    cache = Cache()
    monkeypatch.setattr(store, "queue", lambda: cache)
    monkeypatch.setenv(
        "MODELS",
        json.dumps({"first": {"local": True}, "second": {"local": True}, "paid": {}}),
    )

    def call(name, m, payload, role):
        if name == "first":
            e = RuntimeError()
            e.status_code = status
            raise e
        assert name == "second"
        return {"ok": True}, 21

    monkeypatch.setattr(gateway, "complete", call)
    j = dict(id="task", prompt="title", model="first")
    assert gateway.generate(
        j, dict(fallback=["paid", "second"]), {"a.html": "a"}, ""
    ) == {"ok": True}
    assert cache.c["kodo:model:first:open"] == 120 and j["tokens"] == 21


def test_auth(monkeypatch):
    monkeypatch.delenv("KODO_DEMO", raising=False)
    with pytest.raises(api.HTTPException) as exc:
        api.auth("")
    assert exc.value.status_code == 401


def test_encrypted_app_key(tmp_path, monkeypatch):
    import jwt
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    file = tmp_path / "app.pem"
    file.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.BestAvailableEncryption(b"fixture"),
        )
    )
    phrase = tmp_path / "pw"
    phrase.write_bytes(b"fixture")
    monkeypatch.delenv("KODO_DEMO", raising=False)
    for k, v in dict(
        GITHUB_KEY_FILE=str(file),
        GITHUB_KEY_PASSWORD_FILE=str(phrase),
        GITHUB_APP_ID="123",
    ).items():
        monkeypatch.setenv(k, v)
    import httpx

    def handler(url, headers, json, timeout):
        assert url.endswith("/42/access_tokens")
        assert (
            jwt.decode(
                headers["Authorization"].split()[1],
                key.public_key(),
                algorithms=["RS256"],
            )["iss"]
            == "123"
        )
        assert json == {
            "repositories": ["demo"],
            "permissions": {"contents": "read", "pull_requests": "read"},
        }
        return httpx.Response(
            201, json={"token": "ephemeral"}, request=httpx.Request("POST", url)
        )

    monkeypatch.setattr(scm.httpx, "post", handler)
    assert scm.installation({"repo": "org/demo"}, {"installation": 42}) == "ephemeral"


def test_publish_pr(client, monkeypatch):
    i = client.post("/jobs", json=mission).json()["id"]
    j = store.get(i)
    p = store.root() / "publication"
    scm.clone(j, {}, p)
    checks.patch(p, [dict(path="index.html", old="Bonjour", new="Salut")])
    checks.review(p, j)
    monkeypatch.delenv("KODO_DEMO", raising=False)
    monkeypatch.setattr(scm, "installation", lambda *args: None)
    events = []
    monkeypatch.setattr(store, "event", lambda i, msg: events.append(msg))

    def gh(j, cfg, method, path, **args):
        if path == "/pulls":
            assert (
                method == "POST"
                and args["base"] == "main"
                and args["head"] == j["head"]
            )
            return {"number": 1, "html_url": "https://github.com/example/demo/pull/1"}
        if path == "/branches/main":
            return {"protected": True}
        if path == "/pulls/1":
            return dict(
                head={"sha": j["sha"]},
                base={"ref": "main", "sha": j["base"]},
                mergeable_state="clean",
                draft=False,
                state="open",
            )
        assert (
            method == "PUT"
            and args["sha"] == j["sha"]
            and args["merge_method"] == "squash"
        )
        return {"merged": True, "sha": "squashed"}

    monkeypatch.setattr(scm, "api", gh)
    assert scm.publish(j, {}, p) == "pr_open"
    scm.merge(j, {"merge": True})
    assert j["merged_sha"] == "squashed" and events
