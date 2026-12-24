"""Integration: the whole mission life cycle on PostgreSQL and Redis."""

import json
import threading
import time

import pytest
from fastapi.testclient import TestClient

from server import api, gateway, sandbox, store, worker
from tests.fakes import QUOTA_DAY, QUOTA_MINUTE, tool

ALICE = {"Authorization": "Bearer alice-token"}
BOB = {"Authorization": "Bearer bob-token"}
FIX = [
    [tool("search", query="def add"), tool("read_file", path="calc.py")],
    [tool("edit_file", path="calc.py", old="a - b", new="a + b")],
    "L’addition est corrigée dans calc.py.",
]


@pytest.fixture
def client(fake, monkeypatch):
    # Launch is explicit in these tests; test_background covers the real thread.
    monkeypatch.setattr(api, "launch", lambda i=None: None)
    with TestClient(api.app, headers=ALICE) as c:
        yield c


def ask(c, prompt="Corrige add", **kw):
    r = c.post(
        "/jobs", json={"repo": "org/project", "branch": "main", "prompt": prompt, **kw}
    )
    assert r.status_code == 200, r.text
    return r.json()["id"]


def state(c, i):
    return c.get("/jobs/" + i).json()


def test_question_reads_real_files_and_changes_nothing(client, fake):
    fake.turns = [[tool("read_file", path="calc.py")], "calc.py contient add."]
    i = ask(client, "Que fait calc.py ?")
    assert worker.run(i)
    j = state(client, i)
    assert j["state"] == "answered" and j["answer"] == "calc.py contient add."
    sent = json.dumps(fake.requests[1][1])
    assert "return a - b" in sent and "diff" not in j
    assert [s["kind"] for s in j["steps"]][2:] == [
        "repository",
        "model",
        "read",
        "model",
        "status",
    ]


def test_fix_review_publish_refresh_rollback(client, fake):
    fake.turns = list(FIX)
    i = ask(client)
    worker.run(i)
    j = state(client, i)
    assert j["state"] == "review", j["events"]
    assert "-    return a - b\n+    return a + b" in j["diff"]
    assert j["files"] == [
        {"path": "calc.py", "status": "modified", "additions": 1, "deletions": 1}
    ]
    assert j["tests"]["status"] == "not_run"  # no Docker here: never claimed as passed
    assert list(fake.refs) == ["main"]  # nothing leaves before the approval
    assert client.post(f"/jobs/{i}/approve").status_code == 200
    worker.run(i)
    j = state(client, i)
    assert j["state"] == "pr_open" and j["pr"] == 1, j.get("error")
    branch = fake.at("kodo/" + i)
    assert branch["calc.py"].endswith("a + b\n") and branch["README.md"] == "# Projet\n"
    assert fake.at("main")["calc.py"].endswith("a - b\n")
    assert "Tests non exécutés" in fake.pulls[1]["body"]
    assert client.post(f"/jobs/{i}/merge").status_code == 409  # not allowed by policy
    client.post(f"/jobs/{i}/refresh")
    assert state(client, i)["pr_status"]["checks"] == "success"
    fake.merge_on_github(1)
    client.post(f"/jobs/{i}/refresh")
    assert state(client, i)["state"] == "merged"
    calls = len(fake.requests)
    r = client.post(f"/jobs/{i}/rollback").json()["id"]
    worker.run(r)
    assert state(client, r)["state"] == "review", state(client, r)
    assert (
        "+    return a - b" in state(client, r)["diff"] and len(fake.requests) == calls
    )
    fake.push("main", calc__py="something else\n")
    store.queue().flushdb()  # same request again: skip the double-tap protection
    r = client.post(f"/jobs/{i}/rollback").json()["id"]
    worker.run(r)
    assert "modifié depuis" in state(client, r)["error"]


def test_multifile_create_delete_and_mode(client, fake):
    fake.turns = [
        [
            tool("set_plan", steps=[{"text": "Ajouter mul", "done": False}]),
            tool(
                "write_file",
                path="mul.py",
                content="def mul(a, b):\n    return a * b\n",
            ),
            tool("delete_file", path="README.md"),
            tool("edit_file", path="run.sh", old="ok", new="ko"),
        ],
        "Fait.",
    ]
    i = ask(client, "Ajoute mul")
    worker.run(i)
    j = state(client, i)
    assert {f["path"]: f["status"] for f in j["files"]} == {
        "README.md": "deleted", "mul.py": "added", "run.sh": "modified"}  # fmt: skip
    assert j["plan"] == [{"text": "Ajouter mul", "done": False}]
    client.post(f"/jobs/{i}/approve")
    worker.run(i)
    tree = fake.at("kodo/" + i)
    assert "mul.py" in tree and "README.md" not in tree
    entries = next(
        b["tree"] for m, p, b in fake.log if p.endswith("/git/trees") and m == "POST"
    )
    assert {e["path"]: e["mode"] for e in entries}["run.sh"] == "100755"


def test_graph_dependencies_are_real(client, fake):
    fake.turns = list(FIX)
    i = ask(client)
    worker.run(i)
    steps = {s["id"]: s for s in state(client, i)["steps"]}
    models = [s for s in steps.values() if s["kind"] == "model"]
    first = [s for s in steps.values() if s["kind"] in ("search", "read")]
    assert all(s["depends"] == [models[0]["id"]] for s in first)
    assert set(models[1]["depends"]) == {s["id"] for s in first}
    assert all(s["duration"] >= 0 and s["output"] for s in models)


def test_secrets_never_reach_the_model(client, fake):
    fake.turns = [
        [tool("read_file", path=".env"), tool("read_file", path="settings.py"),
         tool("read_file", path="../../etc/passwd"), tool("search", query="hunter2"), tool("search", query="never-leaves")],
        [tool("write_file", path=".github/workflows/x.yml", content="on: push"),
         tool("edit_file", path="settings.py", old=f'"{gateway.MASK}"', new='"x"'),
         tool("write_file", path="k.py", content="K = 'ghp_" + "a" * 36 + "'"),
         tool("run_command", command="env")],
        "Terminé.",
    ]  # fmt: skip
    i = ask(client, "Lis la configuration")
    worker.run(i)
    j = state(client, i)
    sent = json.dumps([r[1] for r in fake.requests], ensure_ascii=False)
    assert j["state"] == "answered" and "diff" not in j
    assert (
        "hunter2hunter2" not in sent
        and "=never-leaves" not in sent
        and "root:" not in sent
    )
    assert "DEBUG = True" in sent
    results = [
        p["functionResponse"]["response"]["result"]
        for p in fake.requests[2][1]["contents"][-1]["parts"]
    ]
    assert all(r.startswith("ERREUR") for r in results), results
    assert "hunter2hunter2" not in json.dumps(j)


def test_crashed_worker_resumes_from_checkpoint(client, fake):
    """The process dies after the edit; another one finishes without repeating it."""

    class Killed(BaseException):
        pass

    def die(n):
        if n == 3:
            raise SystemExit

    fake.turns = list(FIX)
    i = ask(client)
    real = gateway._stream
    calls = []

    def stream(*a):
        calls.append(1)
        if len(calls) == 3:
            raise Killed()
        return real(*a)

    gateway._stream = stream
    try:
        with pytest.raises(Killed):
            worker.run(i)
    finally:
        gateway._stream = real
    assert store.get(i)["state"] == "running"
    assert not worker.run(i)  # the lease still protects the mission
    with store.db() as sql:
        sql("UPDATE kodo.jobs SET lease_until=0 WHERE id=?", (i,))
    assert store.candidates(0)[0] == i and worker.run(i)
    j = state(client, i)
    assert j["state"] == "review" and "a + b" in j["diff"] and len(fake.requests) == 3


def test_two_workers_never_run_the_same_mission(client, fake):
    fake.turns = list(FIX) * 2
    fake.gate = lambda n: time.sleep(0.2)
    i = ask(client)
    won = []
    ts = [threading.Thread(target=lambda: won.append(worker.run(i))) for _ in range(4)]
    [t.start() for t in ts], [t.join() for t in ts]
    assert sorted(won) == [False, False, False, True] and len(fake.requests) == 3


def test_stop_during_a_turn_and_pause_resume(client, fake):
    fake.turns = list(FIX)
    i = ask(client)
    fake.gate = lambda n: n == 2 and client.post(f"/jobs/{i}/pause")
    # Guard polls every 1.5 s; make the check immediate.
    guard = worker.Mission.guard
    worker.Mission.guard = lambda self: (setattr(self, "checked", -9), guard(self))
    try:
        worker.run(i)
        assert state(client, i)["state"] == "paused"
        fake.gate, fake.turns = None, FIX[1:]
        client.post(f"/jobs/{i}/resume")
        worker.run(i)
        assert state(client, i)["state"] == "review"
        fake.turns = list(FIX)
        k = ask(client, "Encore")
        fake.gate = lambda n: client.post(f"/jobs/{k}/stop")
        worker.run(k)
        j = state(client, k)
        assert j["state"] == "stopped" and "answer" not in j
    finally:
        worker.Mission.guard = guard


def test_daily_quota_suspends_then_resumes_without_paid_model(client, fake):
    fake.turns = [FIX[0], QUOTA_DAY, QUOTA_DAY]
    i = ask(client)
    worker.run(i)
    j = state(client, i)
    assert j["state"] == "paused" and j["wait_reason"] == "quota"
    assert j["resume_at"] > time.time()
    assert {m for m, _ in fake.requests} == {
        "gemini-3.5-flash",
        "gemini-3.1-flash-lite",
    }
    store.housekeeping()
    assert store.get(i)["state"] == "paused"
    j = store.get(i)
    j["resume_at"] = 1
    store.put(j)
    store.queue().flushdb()
    fake.turns = FIX[1:]
    assert store.candidates(0)[0] == i
    worker.run(i)
    assert state(client, i)["state"] == "review"


def test_rate_limit_is_retried(client, fake, monkeypatch):
    monkeypatch.setattr(gateway, "_sleep", lambda *a: None)
    fake.turns = [QUOTA_MINUTE, (503, {}), "Bonjour !"]
    i = ask(client, "Bonjour")
    worker.run(i)
    assert state(client, i)["answer"] == "Bonjour !"


def test_kodo_daily_cap(client, fake, monkeypatch):
    monkeypatch.setenv("KODO_DAILY_CALLS", "1")
    fake.turns = list(FIX)
    i = ask(client)
    worker.run(i)
    assert state(client, i)["wait_reason"] == "quota" and len(fake.requests) == 1


def test_loop_is_detected(client, fake):
    fake.turns = [[tool("list_files", pattern="x")]] * 12
    i = ask(client)
    worker.run(i)
    assert "Boucle" in state(client, i)["error"]


def test_conflict_keeps_the_reviewed_draft(client, fake):
    fake.turns = list(FIX)
    i = ask(client)
    worker.run(i)
    fake.push("main", calc__py="def add(a, b):\n    return b - a\n")
    client.post(f"/jobs/{i}/approve")
    worker.run(i)
    j = state(client, i)
    assert (
        j["state"] == "review"
        and "Conflit" in j["error"]
        and list(fake.refs) == ["main"]
    )


def test_unrelated_change_on_base_still_publishes(client, fake):
    fake.turns = list(FIX)
    i = ask(client)
    worker.run(i)
    fake.push("main", README__md="# Autre\n")
    client.post(f"/jobs/{i}/approve")
    worker.run(i)
    assert state(client, i)["state"] == "pr_open"


def test_publication_is_replayable(client, fake):
    fake.turns = list(FIX)
    i = ask(client)
    worker.run(i)
    fake.denied = {("POST", "/pulls"): 403}
    client.post(f"/jobs/{i}/approve")
    worker.run(i)
    j = state(client, i)
    assert j["state"] == "review" and "Permission" in j["error"]
    fake.denied = {}
    client.post(f"/jobs/{i}/approve")
    worker.run(i)
    j = state(client, i)
    assert j["state"] == "pr_open" and "error" not in j
    commits = [1 for m, p, _ in fake.log if m == "POST" and p.endswith("/git/commits")]
    assert len(commits) == 1 and len(fake.pulls) == 1


def test_tampered_draft_is_not_published(client, fake):
    fake.turns = list(FIX)
    i = ask(client)
    worker.run(i)
    saved = store.checkpoint(i)
    saved["changes"]["calc.py"] = "import os\n"
    with store.db() as sql:
        store.query(
            sql, "UPDATE @checkpoints SET data=? WHERE job=?", (json.dumps(saved), i)
        )
    client.post(f"/jobs/{i}/approve")
    worker.run(i)
    assert "diff approuvé" in state(client, i)["error"] and list(fake.refs) == ["main"]


def test_revoked_github_token(client, fake):
    fake.turns = list(FIX)
    i = ask(client)
    fake.token = 401
    api.scm._tokens.clear()
    worker.run(i)
    j = state(client, i)
    assert j["state"] == "failed" and "Clé privée" in j["error"]


def test_follow_up_continues_the_draft_then_the_pr(client, fake):
    fake.turns = list(FIX)
    a = ask(client)
    worker.run(a)
    fake.turns = [
        [tool("write_file", path="NOTES.md", content="ok\n")],
        "Notes ajoutées.",
    ]
    b = ask(client, "Ajoute des notes", parent=a)
    worker.run(b)
    assert {f["path"] for f in state(client, b)["files"]} == {"calc.py", "NOTES.md"}
    assert state(client, a)["state"] == "closed"
    client.post(f"/jobs/{b}/approve")
    worker.run(b)
    fake.turns = [
        [tool("edit_file", path="NOTES.md", old="ok", new="encore")],
        "Complété.",
    ]
    c = ask(client, "Complète", parent=b)
    worker.run(c)
    client.post(f"/jobs/{c}/approve")
    worker.run(c)
    j = state(client, c)
    assert j["state"] == "pr_open" and j["pr"] == 1 and len(fake.pulls) == 1
    assert fake.at("kodo/" + b)["NOTES.md"] == "encore\n"
    client.post(f"/jobs/{c}/close")
    assert state(client, c)["state"] == "closed" and list(fake.refs) == ["main"]


def test_access_between_users_and_consent(client, fake, monkeypatch):
    fake.turns = ["ok"]
    i = ask(client, "Bonjour")
    projects = {"*": {"users": ["alice", "bob"], "installation": 7}}
    monkeypatch.setenv("PROJECTS", json.dumps(projects))
    for path in ("", "/events", "/files"):
        assert client.get(f"/jobs/{i}{path}", headers=BOB).status_code == 404
    assert client.post(f"/jobs/{i}/stop", headers=BOB).status_code == 404
    body = {"repo": "org/project", "branch": "main", "prompt": "Bonjour"}
    assert client.post("/jobs", json=body, headers=BOB).status_code == 412
    assert client.post(
        "/jobs", json={**body, "parent": i}, headers=BOB
    ).status_code in (404, 412)
    assert client.get("/studio", headers=BOB).json()["history"] == []
    assert (
        client.get("/studio", headers={"Authorization": "Bearer nope"}).status_code
        == 401
    )
    client.post("/consent", json={"repo": "org/project", "share": False})
    worker.run(i)
    assert "non autorisée" in state(client, i)["error"] and not fake.requests


def test_browse_repository(client, fake):
    assert client.get("/repos/branches?repo=org/project").json()["branches"] == ["main"]
    assert (
        "calc.py"
        in client.get("/repos/tree?repo=org/project&branch=main").json()["files"]
    )
    q = "/repos/file?repo=org/project&branch=main&path="
    assert gateway.MASK in client.get(q + "settings.py").json()["content"]
    assert client.get(q + ".env").status_code == 422
    assert client.get(q + "../x").status_code == 422
    assert client.get("/repos/tree?repo=other/x&branch=main").status_code == 403


def test_double_tap_creates_one_mission(client, fake):
    assert ask(client, "Bonjour") == ask(client, "Bonjour")


def test_tick_requires_the_internal_key(client, fake):
    assert client.post("/tick").status_code == 401
    ok = {"Authorization": "Bearer " + store.internal_key()}
    assert client.post("/tick", headers=ok).status_code == 200


def test_integrations_and_status_do_not_consume_inference(client, fake):
    items = {x["id"]: x["state"] for x in client.get("/integrations").json()["items"]}
    assert items == dict.fromkeys(
        ("github", "gemini", "supabase", "redis"), "CONNECTED"
    )
    assert client.get("/status").json()["ready"] and not fake.requests


def test_slice_ends_and_continues(client, fake):
    fake.turns = [FIX[0]]
    i = ask(client)
    fake.gate = lambda n: time.sleep(1.2)
    worker.run(i, slice_seconds=101)
    assert store.get(i)["state"] == "queued"
    fake.gate, fake.turns = None, FIX[1:]
    worker.run(i, slice_seconds=300)
    assert state(client, i)["state"] == "review"


def test_background_runs_without_the_browser(fake):
    """POST, then nothing else from the client: the mission must finish alone."""
    fake.turns = list(FIX)
    with TestClient(api.app, headers=ALICE) as c:
        i = ask(c)
        deadline = time.time() + 15
        while store.get(i)["state"] != "review" and time.time() < deadline:
            time.sleep(0.2)
        assert store.get(i)["state"] == "review"


needs_docker = pytest.mark.skipif(not sandbox.available(), reason="Docker absent")


@needs_docker
def test_real_container_runs_tests_and_fixes_a_real_failure(client, fake):
    def second(body):
        assert "assert" in json.dumps(body["contents"][-1])  # real pytest output
        return [tool("edit_file", path="calc.py", old="a * b", new="a + b")]

    fake.turns = [
        [tool("edit_file", path="calc.py", old="a - b", new="a * b")],
        "Corrigé.", second, "Corrigé pour de bon.",
    ]  # fmt: skip
    i = ask(client)
    worker.run(i, executes=True)
    j = state(client, i)
    assert j["state"] == "review" and j["tests"]["status"] == "passed", j
    assert j["attempt"] == 2 and "1 passed" in json.dumps(j["events"])
    assert "a + b" in j["diff"]


@needs_docker
def test_real_container_isolation(client, fake):
    commands = {
        "id -u": "65534",
        "cat .env || echo absent": "absent",
        "touch /etc/x || echo readonly": "readonly",
        "python -c \"import socket; socket.create_connection(('1.1.1.1', 443), 3)\" || echo offline": "offline",
        "ls /var/run/docker.sock || echo nosocket": "nosocket",
        "env | grep -c -i -E 'DATABASE|GEMINI|GITHUB' || true": "0",
    }
    fake.turns = [[tool("run_command", command=c) for c in commands], "ok"]
    i = ask(client, "Diagnostic")
    worker.run(i, executes=True)
    results = [
        p["functionResponse"]["response"]["result"]
        for p in fake.requests[1][1]["contents"][-1]["parts"]
    ]
    for expected, got in zip(commands.values(), results, strict=True):
        assert expected in got, got


@needs_docker
def test_stop_kills_a_running_command(client, fake):
    import subprocess

    fake.turns = [[tool("run_command", command="echo started; sleep 100")], "ok"]
    i = ask(client, "Attends")
    t = threading.Thread(target=worker.run, args=(i, True))
    t.start()
    deadline = time.time() + 30
    while "started" not in [m for _, m in store.events(i)] and time.time() < deadline:
        time.sleep(0.2)
    began = time.time()
    client.post(f"/jobs/{i}/stop")
    t.join(20)
    assert not t.is_alive() and time.time() - began < 15
    assert store.get(i)["state"] == "stopped"
    out = subprocess.run(
        ["docker", "ps", "-aq", "--filter", "name=" + i], capture_output=True, text=True
    )
    assert out.stdout == ""
