import base64
import time

import httpx
import pytest

from server import inspection, scm, store, worker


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


def test_fresh_runner_restores_approved_tree(job):
    path = store.root() / "original"
    scm.clone(job, {}, path)
    worker.checks.patch(path, [dict(path="index.html", old="Bonjour", new="Salut")])
    worker.checks.review(path, job)
    job["state"] = "publishing"
    assert worker.task(job, {}) == "pushed"
    assert scm.git(path, "ls-remote", "origin", job["head"]).startswith(job["sha"])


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


@pytest.mark.parametrize(
    "age,run,expected",
    [(1, 12, False), (12, 12, True), (240, None, False), (301, None, True)],
)
def test_bounded_watch(monkeypatch, age, run, expected):
    monkeypatch.delenv("KODO_DEMO", raising=False)
    monkeypatch.setenv("KODO_RUNNER", "github")
    monkeypatch.setattr(store, "last_beat", lambda: 0)

    class Redis:
        def set(self, *args, **kwargs):
            return True

    monkeypatch.setattr(store, "queue", Redis)
    calls = []
    monkeypatch.setattr(scm, "run_status", lambda run: "failure")
    monkeypatch.setattr(store, "worker_failure", lambda j, r: calls.append(r))
    store.monitor(
        {"state": "queued", "_updated": time.time() - age},
        [dict(id="dispatch", run=run, status="pending")],
    )
    assert bool(calls) == expected


def test_late_failure_cannot_override_claim(job):
    stale = dict(job)
    assert store.change(job, "running")
    store.worker_failure(stale, "timeout")
    assert store.get(job["id"])["state"] == "running"


def test_recoverable_dispatch_error(job):
    store.worker_failure(job, "run failed")
    assert store.get(job["id"])["worker_error"] == "run failed"
    assert job["state"] == "failed"
    worker.run(job["id"])
    assert store.get(job["id"])["state"] == "failed"


def test_independent_worker_preempts_dispatch(monkeypatch):
    monkeypatch.delenv("KODO_DEMO", raising=False)
    monkeypatch.setenv("KODO_RUNNER", "github")
    jobs = []

    class Redis:
        def get(self, k):
            return k == "kodo:persistent-worker"

        def rpush(self, k, v):
            jobs.append(v)

    monkeypatch.setattr(store, "queue", Redis)
    monkeypatch.setattr(scm, "dispatch", lambda: pytest.fail("duplicate dispatch"))
    store.wake("abc")
    assert jobs == ["abc"]


def test_inspection_is_read_only():
    def handle(request):
        assert request.method == "GET"
        path = request.url.path
        if path.endswith("commits/main"):
            body = {"sha": "base", "commit": {"tree": {"sha": "abc"}}}
        elif path.endswith("trees/abc"):
            body = {
                "tree": [
                    dict(path=p, type="blob", size=20, mode="100644", sha=str(i))
                    for i, p in enumerate(
                        ["index.html", "server.py", ".env", "tests/a.py"]
                    )
                ]
            }
        else:
            assert path.endswith(("/blobs/0", "/blobs/1"))
            data = b"Bonjour\n" if path.endswith("0") else b"password = restricted"
            body = {"content": base64.b64encode(data).decode()}
        return httpx.Response(200, json=body)

    with httpx.Client(
        base_url="https://api.github.com/repos/a/b/",
        transport=httpx.MockTransport(handle),
    ) as client:
        sha, files = inspection.sources(client, "main", "Bonjour")
    assert sha == "base" and files == {"index.html": "Bonjour\n"}
    assert "+Salut" in inspection.draft(
        "Remplace Bonjour par Salut dans index.html", files
    )
    assert not inspection.draft(
        "Remplace Bonjour par Salut dans index.html", {"index.html": "Bonjour Bonjour"}
    )
