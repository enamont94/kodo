import httpx
import pytest

from server import api, scm, store


@pytest.fixture
def job(tmp_path, monkeypatch):
    monkeypatch.setenv("KODO_DEMO", "1")
    monkeypatch.setenv("KODO_HOME", str(tmp_path))
    store.init()
    return store.get(
        store.create(
            "demo",
            dict(
                repo="local/bonjour", branch="main", prompt="Remplace Bonjour par Salut"
            ),
        )
    )


def test_dispatch_scoped(monkeypatch):
    monkeypatch.setenv("KODO_RUNNER_REPO", "org/repo")
    monkeypatch.setenv("KODO_RUNNER_INSTALLATION", "8")
    calls = []

    def issue(inst, perms, repos):
        calls.append((inst, perms, repos))
        return "temporary"

    monkeypatch.setattr(scm, "token", issue)

    def launch(url, **kw):
        assert kw["headers"]["X-GitHub-Api-Version"] == "2026-03-10"
        return httpx.Response(
            200, json={"workflow_run_id": 42}, request=httpx.Request("POST", url)
        )

    monkeypatch.setattr(httpx, "post", launch)
    assert scm.dispatch() == 42
    assert scm.reader({"repo": "org/other"}, {"installation": 9}) == "temporary"
    assert calls == [
        ("8", {"actions": "write"}, ["repo"]),
        (9, {"contents": "read"}, ["other"]),
    ]


class Redis(dict):
    def set(self, k, v, nx=False, ex=None):
        if nx and k in self:
            return False
        self[k] = v
        return True

    def rpush(self, *a):
        pass


@pytest.mark.parametrize("error", [None, OSError("down")])
def test_actions_dispatch_once_a_minute_else_direct(monkeypatch, error):
    q, calls, logs = Redis(), [], []

    def start():
        calls.append(1)
        if error:
            raise error

    monkeypatch.setattr(store, "queue", lambda: q)
    monkeypatch.setattr(store, "trace", lambda *a, **k: None)
    monkeypatch.setattr(store, "event", lambda i, m: logs.append(m))
    monkeypatch.setattr(scm, "dispatch", start)
    assert store.dispatch("a") is (error is None)
    assert store.dispatch("b") and calls == [1]
    assert bool(logs) == bool(error)


def test_persistent_worker_takes_precedence(monkeypatch):
    monkeypatch.delenv("KODO_DEMO", raising=False)
    monkeypatch.setattr(store, "queue", lambda: Redis({"kodo:persistent-worker": 1}))
    monkeypatch.setattr(api.worker, "pump", lambda **k: pytest.fail("second runner"))
    assert api.launch("a") is None
