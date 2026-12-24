"""The Actions worker gets its credentials by proving its identity, never otherwise."""

import logging
import sys
import time
from types import SimpleNamespace

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from server import api, broker, scm, worker

KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
OTHER = rsa.generate_private_key(public_exponent=65537, key_size=2048)
REPO = "alice/kodo"


def signed(key=KEY, algorithm="RS256", **changes):
    now = int(time.time())
    claims = {
        "iss": broker.ISSUER,
        "aud": broker.AUDIENCE,
        "iat": now,
        "exp": now + 300,
        "repository": REPO,
        "ref": "refs/heads/main",
        "workflow_ref": REPO + "/.github/workflows/kodo-worker.yml@refs/heads/main",
        "event_name": "workflow_dispatch",
        "runner_environment": "github-hosted",
        **changes,
    }
    claims = {k: v for k, v in claims.items() if v is not None}
    return {"Authorization": "Bearer " + jwt.encode(claims, key, algorithm=algorithm)}


@pytest.fixture
def site(fake, monkeypatch):
    monkeypatch.setenv("KODO_RUNNER", "github")
    monkeypatch.setenv("KODO_ALLOW_ACTIONS", "1")
    monkeypatch.setenv("KODO_RUNNER_REPO", REPO)
    monkeypatch.setattr(
        broker._jwks,
        "get_signing_key_from_jwt",
        lambda raw: SimpleNamespace(key=KEY.public_key()),
    )
    return TestClient(api.app)


def test_a_genuine_run_gets_the_settings_but_never_the_app_key(site):
    r = site.post("/worker/session", headers=signed())
    assert r.status_code == 200
    assert {"DATABASE_URL", "REDIS_URL", "GEMINI_API_KEY", "PROJECTS"} <= set(r.json())
    assert not {"GITHUB_PRIVATE_KEY", "CRON_SECRET"} & set(r.json())


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"Authorization": "Bearer x"},
        signed(OTHER),
        signed("x" * 32, "HS256"),
        signed(aud="other"),
        signed(iss="https://evil.example"),
        signed(exp=int(time.time()) - 60),
        signed(exp=None),
        signed(repository="mallory/kodo"),
        signed(ref="refs/heads/evil"),
        signed(ref="refs/pull/1/merge"),
        signed(event_name="pull_request"),
        signed(event_name="pull_request_target"),
        signed(runner_environment="self-hosted"),
        signed(workflow_ref=REPO + "/.github/workflows/ci.yml@refs/heads/main"),
        signed(workflow_ref=REPO + "/.github/workflows/kodo-worker.yml@refs/heads/x"),
    ],
)
def test_anyone_else_is_refused(site, headers):
    assert site.post("/worker/session", headers=headers).status_code == 401
    body = {"installation": 7, "permissions": {"metadata": "read"}}
    assert site.post("/worker/token", headers=headers, json=body).status_code == 401


def test_closed_while_actions_are_not_enabled(site, monkeypatch):
    monkeypatch.delenv("KODO_ALLOW_ACTIONS")
    assert site.post("/worker/session", headers=signed()).status_code == 404


def test_tokens_are_limited_to_what_a_mission_needs(site):
    def ask(perms, repos=("app",), inst=7):
        body = {"installation": inst, "permissions": perms, "repositories": repos and list(repos)}  # fmt: skip
        return site.post("/worker/token", headers=signed(), json=body).status_code

    assert ask({"contents": "write", "pull_requests": "write"}) == 200
    assert ask({"metadata": "read"}, None) == 200
    assert ask({"actions": "write"}) == 403
    assert ask({"administration": "write"}) == 403
    assert ask({"workflows": "write"}) == 403
    assert ask({"checks": "write"}) == 403
    assert ask({}) == 403
    assert ask({"contents": "read"}, None) == 403
    assert ask({"contents": "read"}, []) == 403
    assert ask({"contents": "read"}, ("a", "b")) == 422
    assert ask({"contents": "read"}, inst=8) == 403


def test_worker_side_uses_the_broker_end_to_end(site, monkeypatch):
    def post(url, headers, json, timeout):
        return site.post(url.removeprefix("https://kodo.test"), headers=headers, json=json)  # fmt: skip

    monkeypatch.setattr(broker, "_identity", lambda: signed()["Authorization"][7:])
    direct = scm.token(7, {"contents": "read"}, ["app"])
    asked = []
    monkeypatch.setattr(
        broker, "httpx", SimpleNamespace(post=post, TransportError=httpx.TransportError)
    )
    monkeypatch.setenv("KODO_BROKER", "https://kodo.test")
    monkeypatch.setattr(broker, "grant", lambda *a: asked.append(a) or direct)
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    broker.login()
    scm._tokens.clear()
    assert scm.has_key() and scm.token(7, {"contents": "read"}, ["app"]) == direct
    assert asked == [(7, {"contents": "read"}, ["app"])]


def test_public_logs_never_quote_an_error(capsys, monkeypatch):
    root = logging.getLogger()
    before, level = root.handlers[:], root.level
    monkeypatch.setattr(sys, "excepthook", sys.excepthook)
    monkeypatch.setattr("threading.excepthook", None)
    try:
        worker.quiet()
        try:
            raise ValueError("alice/private postgres://u:p@host/db")
        except ValueError:
            logging.exception("Mission failed")
            sys.excepthook(*sys.exc_info())
        logging.getLogger("httpx").warning("GET /repos/alice/private")
    finally:
        root.handlers[:] = before
        root.setLevel(level)
    err = capsys.readouterr().err
    assert "Mission failed" in err and "ValueError · test_broker.py:" in err
    assert "private" not in err and "postgres" not in err
