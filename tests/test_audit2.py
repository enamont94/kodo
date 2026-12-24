# ruff: noqa: F811
"""Regressions for the second independent audit of December 24, 2026."""

import json
import threading
import time

import pytest

from server import gateway, sandbox, store, worker, workspace
from tests.fakes import tool
from tests.test_agent import FIX, ask, needs_docker, state
from tests.test_audit import KEY, client  # noqa: F401
from tests.test_audit import box as _box


def box(*args):
    return _box(*args)[1]


README = [[tool("edit_file", path="README.md", old="# Projet", new="# P2")], "ok"]


def published(client, fake):
    fake.turns = list(FIX)
    i = ask(client)
    worker.run(i)
    client.post(f"/jobs/{i}/approve")
    worker.run(i)
    assert state(client, i)["state"] == "pr_open"
    return i


def follow(client, fake, turns, parent, **kw):
    fake.turns = list(turns)
    i = ask(client, "Suite " + parent[:4], parent=parent, **kw)
    worker.run(i)
    return i


@pytest.mark.parametrize("mode", [{}, {"ask": True}])
def test_a_question_does_not_lose_the_pull_request(client, fake, mode):
    question = follow(client, fake, ["Parce que."], published(client, fake), **mode)
    change = follow(client, fake, README, question)
    assert state(client, change)["pr"] == 1
    client.post(f"/jobs/{change}/approve")
    worker.run(change)
    assert len(fake.pulls) == 1
    files = fake.at(state(client, change)["head"])
    assert "a + b" in files["calc.py"] and "# P2" in files["README.md"]


def test_a_question_does_not_lose_the_draft(client, fake):
    fake.turns = list(FIX)
    draft = ask(client)
    worker.run(draft)
    question = follow(client, fake, ["Parce que."], draft, ask=True)
    assert state(client, question)["state"] == "answered"
    assert state(client, draft)["state"] == "review"
    change = follow(client, fake, README, question)
    assert len(state(client, change)["files"]) == 2
    assert state(client, draft)["state"] == "closed"


def test_a_failed_follow_up_keeps_the_pull_request(client, fake):
    failed = follow(
        client, fake, [(400, {"message": "x"})], published(client, fake)
    )  # fmt: skip
    assert state(client, failed)["state"] == "failed"
    again = client.post(f"/jobs/{failed}/retry").json()["id"]
    fake.turns = list(README)
    worker.run(again)
    assert state(client, again)["pr"] == 1


def test_a_rejected_draft_does_not_come_back(client, fake):
    fake.turns = list(FIX)
    i = ask(client)
    worker.run(i)
    client.post(f"/jobs/{i}/stop")
    again = follow(client, fake, README, i)
    assert [f["path"] for f in state(client, again)["files"]] == ["README.md"]


@pytest.mark.parametrize("clash", [False, True])
def test_a_conflict_has_a_way_out(client, fake, clash):
    fake.turns = list(FIX)
    i = ask(client)
    worker.run(i)
    fake.push("main", calc__py="def add(a, b):\n    return a - b  # moved\n")
    client.post(f"/jobs/{i}/approve")
    worker.run(i)
    assert state(client, i)["state"] == "review" and state(client, i)["conflict"]
    if not clash:  # the other change is undone meanwhile
        fake.push("main", calc__py="def add(a, b):\n    return a - b\n")
    assert client.post(f"/jobs/{i}/rebase").status_code == 200
    fake.turns = [[tool("edit_file", path="calc.py", old="a - b", new="a + b")], "ok"]
    worker.run(i)
    assert state(client, i)["state"] == "review", state(client, i).get("error")
    client.post(f"/jobs/{i}/approve")
    worker.run(i)
    j = state(client, i)
    assert j["state"] == "pr_open"
    assert ("# moved" in fake.at(j["head"])["calc.py"]) == clash
    assert "a + b" in fake.at(j["head"])["calc.py"]


def test_the_wake_up_queue_does_not_decide_the_order(client, fake, monkeypatch):
    for n in range(8):
        store.create("alice", {"repo": "org/project", "branch": "main", "prompt": "x"})
    store.create("bob", {"repo": "org/project", "branch": "main", "prompt": "x"})
    order = []

    def run(i, *rest):
        claimed = store.claim(i)
        if claimed:
            order.append(claimed[0]["owner"])
            store.change(claimed[0], "answered", lease=claimed[1])
        return bool(claimed)

    monkeypatch.setattr(worker, "run", run)
    worker.loop(False, idle=2)
    assert order.index("bob") <= 1


def test_a_worker_thread_survives_a_surprise(monkeypatch, client):
    calls = []

    def bad(*_):
        calls.append(1)
        raise KeyError("x")

    monkeypatch.setattr(store, "candidates", bad)
    t = threading.Thread(target=worker.loop, args=(False, 3), daemon=True)
    t.start()
    time.sleep(1.6)
    assert t.is_alive() and len(calls) > 1


@pytest.mark.parametrize(
    "text",
    [
        "password=hunter2hunter2\r\nx",
        'const password: string = "hunter2hunter2"',
        'password: str = "hunter2hunter2"',
        'password := "hunter2hunter2"',
        "'password' => 'hunter2hunter2'",
        "define('DB_PASSWORD', 'hunter2hunter2');",
        "<password>hunter2hunter2</password>",
        "DB_PASS=hunter2hunter2",
        'passphrase = "correct hunter2hunter2 staple"',
        "Authorization: Basic hunter2hunter2aa==",
        "AccountKey=" + "hunter2hunter2" * 5,
        "password=hunter2hunter2;",
        "ENV DB_PASSWORD hunter2hunter2",
        "mysql --password hunter2hunter2 db",
        "ALTER ROLE x PASSWORD 'hunter2hunter2'",
        "postgres://admin:hunter2hunter2@db/x",
        "https://hooks.slack.com/services/T000/B000/hunter2hunter2",
    ],
)
def test_more_credential_formats(text):
    assert "hunter2hunter2" not in gateway.redact(text)


@pytest.mark.parametrize(
    "text",
    [
        "DB: postgres://postgres:postgres@db:5432/app",
        ".sk-folding-cube-container-inner {}",
        "max_tokens=100000000",
        "token = user.token",
        "token = generate_token2",
        "const compass = directionOfTravel1",
    ],
)
def test_ordinary_code_is_left_alone(text):
    assert gateway.redact(text) == text
    gateway.clean(text)


def test_a_new_key_is_refused_even_beside_an_old_one():
    other = KEY.replace("secretsecret", "different0000")
    gateway.clean("x\n" + KEY, KEY)
    with pytest.raises(ValueError):
        gateway.clean(KEY + "\n" + other, KEY)


def test_a_renamed_credential_stays_hidden_in_the_diff(tmp_path):
    (tmp_path / "s.py").write_text('PASSWORD = "hunter2hunter2"\n')
    ws = workspace.Workspace(tmp_path, "x")
    ws._set("s.py", 'DB_PASSWORD = "hunter2hunter2"\nNEW_PASSWORD = "brandnew12345"\n')
    diff, _ = ws.diff()
    assert "hunter2" not in diff and gateway.KEPT in diff
    assert "brandnew12345" in diff


def test_a_key_printed_slowly_stays_masked():
    out = []
    show = gateway.stream_filter(lambda t: out.append(gateway.redact(t)))
    for row in KEY.split("\n") + ["after"]:
        show(row + "\n")
    assert "MIIE" not in "".join(out) and "after" in out[-1]


@pytest.mark.parametrize(
    "packages",
    [
        {"": {"name": "x"}, "node_modules/a": {"version": "http://evil/x.tgz"}},
        {"": {"name": "x"}, "node_modules/a": {}},
        {"": {"name": "x"}, "node_modules/a": 3},
        {
            "": {"name": "x"},
            "node_modules/a": {"inBundle": True, "version": "http://e/x"},
        },
        {"": {"name": "x"}, "vendor/a": {"resolved": "http://evil/x.tgz"}},
        {"": {"name": "x", "dependencies": {"a": "http://evil/x.tgz"}}},
        {},
    ],
)
def test_npm_entries_must_name_the_public_registry(tmp_path, packages):
    lock = json.dumps({"packages": packages, "dependencies": {"a": {}}})
    b = box(tmp_path, {"package.json": "{}", "package-lock.json": lock})
    assert b.manifests() == {} and b.skipped


def test_pyproject_dependencies_are_installed(tmp_path):
    body = (
        '[project]\ndependencies=["httpx>=0.2"]\n[dependency-groups]\ndev=["pytest"]\n'
    )
    b = box(tmp_path, {"pyproject.toml": body})
    files = b.manifests()
    assert files[sandbox.PYPROJECT] == "httpx>=0.2\npytest\n"
    assert sandbox.PYPROJECT in b.setup_command(files)


@needs_docker
@pytest.mark.parametrize(
    "command", ["rm -r tests; touch tests", "chmod 555 tests", "rm calc.py; mkdir calc.py"]
)  # fmt: skip
def test_a_messy_command_does_not_kill_the_mission(client, fake, command):
    edit = tool("edit_file", path="calc.py", old="a - b", new="a + b")
    fake.turns = [[edit, tool("run_command", command=command)], "Fini."]
    i = ask(client)
    worker.run(i, executes=True)
    j = state(client, i)
    assert j["state"] == "review" and j["tests"]["status"] == "passed", j


@needs_docker
def test_missing_dependencies_are_not_a_failure(client, fake):
    fake.refs["main"] = fake.commit(
        {
            "package.json": '{"scripts":{"test":"vitest run"},"devDependencies":{"vitest":"3"}}',
            "pnpm-lock.yaml": "x\n",
            "a.ts": "export const a=1\n",
        }
    )
    fake.turns = [[tool("edit_file", path="a.ts", old="a=1", new="a=2")], "ok"]
    i = ask(client)
    worker.run(i, executes=True)
    j = state(client, i)
    assert j["tests"]["status"] == "not_run" and "pnpm" in j["tests"]["detail"]


@needs_docker
def test_edited_checks_are_flagged(client, fake):
    fake.refs["main"] = fake.commit(
        {"package.json": '{"scripts":{"test":"node t.js"}}', "t.js": "process.exit(1)"}
    )
    edit = tool("edit_file", path="package.json", old="node t.js", new="true")
    fake.turns = [[edit], "ok"]
    i = ask(client)
    worker.run(i, executes=True)
    assert "à relire : package.json" in state(client, i)["tests"]["detail"]


@needs_docker
def test_an_older_failure_is_named(client, fake):
    fake.refs["main"] = fake.commit(
        {"a.py": "x = 1\n", "test_a.py": "def test():\n    assert 0\n"}
    )
    fake.turns = [[tool("edit_file", path="a.py", old="x = 1", new="x = 2")]]
    fake.turns += ["ok"] * 5
    i = ask(client)
    worker.run(i, executes=True)
    assert state(client, i)["tests"]["status"] == "failed"
    assert "échouait déjà avant ce changement" in json.dumps(
        fake.requests[-1][1], ensure_ascii=False
    )


@needs_docker
def test_reset_removes_links_to_the_installer_files(tmp_path):
    b = box(tmp_path, {"a.py": "x = 1\n"})
    try:
        b.start()
        b._as(sandbox.INSTALLER, "umask 0; mkdir /tmp/.npm; echo x > /tmp/.npm/log")
        assert b._as(sandbox.AGENT, "echo script-shell=/bin/true > /tmp/.npm/log") == 0
        b.exec(
            "ln /tmp/.npm/log /tmp/.npmrc; ln /tmp/.npm/log /work/.npmrc; cp a.py b.py"
        )
        assert b.reset()[0] == 0
        out = b.exec("ls -A /tmp /work")[1]
        assert ".npm" not in out and "b.py" not in out and "a.py" in out
    finally:
        b.close()


def test_a_pull_request_that_moved_can_be_updated(client, fake):
    i = follow(client, fake, README, published(client, fake))
    head = store.get(i)["head"]
    fake.push(head, other__py="y = 1\n")
    client.post(f"/jobs/{i}/approve")
    worker.run(i)
    assert state(client, i)["conflict"], state(client, i)
    assert client.post(f"/jobs/{i}/rebase").status_code == 200
    fake.turns = ["ok"]
    worker.run(i)
    client.post(f"/jobs/{i}/approve")
    worker.run(i)
    files = fake.at(state(client, i)["head"])
    assert state(client, i)["state"] == "pr_open" and len(fake.pulls) == 1
    assert "other.py" in files and "# P2" in files["README.md"]


def test_a_default_password_on_a_remote_host_is_a_secret():
    url = "postgres://admin:password@10.2.3.4/prod"
    assert "password" not in gateway.redact(url)


@pytest.mark.parametrize("name", ["a", "node_modules/a"])
def test_package_json_cannot_download_from_elsewhere(tmp_path, name):
    lock = {"packages": {"": {"name": "x"}}}
    package = {"dependencies": {name: "git+https://evil/x"}}
    files = {"package.json": json.dumps(package), "package-lock.json": json.dumps(lock)}
    b = box(tmp_path, files)
    assert b.manifests() == {} and "evil" in b.skipped[0]


def test_ordinary_npm_versions_are_accepted(tmp_path):
    specs = ["^1.2.3", ">=1 <2 || 3.x", "latest", "npm:@s/b@^2", "*", "1.0.0-rc.1", "file:./packages/a"]  # fmt: skip
    package = json.dumps({"dependencies": {f"p{n}": s for n, s in enumerate(specs)}})
    entry = {"version": "1.2.3-beta.1+b", "resolved": sandbox.REGISTRY + "a.tgz"}
    lock = json.dumps({"packages": {"": {"name": "x"}, "node_modules/a": entry}})
    b = box(tmp_path, {"package.json": package, "package-lock.json": lock})
    assert "package.json" in b.manifests(), b.skipped


def test_own_extras_are_not_looked_up_on_pypi(tmp_path):
    body = """[project]
name = "Acme_Internal"
dependencies = ["httpx"]
[project.optional-dependencies]
test = ["pytest"]
dev = ["acme-internal[test]", "ruff"]
"""
    b = box(tmp_path, {"pyproject.toml": body})
    assert b.manifests()[sandbox.PYPROJECT] == "httpx\npytest\nruff\n"


def test_requirements_win_over_an_unsupported_pyproject(tmp_path):
    poetry = '[tool.poetry.dependencies]\npython="^3.12"\n'
    b = box(tmp_path, {"pyproject.toml": poetry, "requirements.txt": "httpx\n"})
    assert list(b.manifests()) == ["requirements.txt"] and not b.skipped
    b = box(tmp_path / "odd", {"pyproject.toml": "tool=1\n"})
    assert b.manifests() == {} and b.skipped


def test_terminal_output_after_a_lone_header_is_visible():
    out = []
    show = gateway.stream_filter(out.append)
    show("k.py:1: -----BEGIN PRIVATE KEY-----\n12 passed in 0.3s\nok = 1\n")
    assert "12 passed" in out[0]


PY = {"a.py": "x=1\n", "test_a.py": "import a\ndef test(): assert a.x\n"}
BUMP = [tool("edit_file", path="a.py", old="x=1", new="x=2")]


def executed(client, fake, files, turn):
    fake.refs["main"] = fake.commit(files)
    fake.turns = [turn] + ["ok"] * 6
    i = ask(client)
    worker.run(i, executes=True)
    j = state(client, i)
    assert j["state"] == "review", j.get("error")
    return j["tests"]


@needs_docker
@pytest.mark.parametrize(
    "extra",
    [
        {"pyproject.toml": '[tool.poetry.dependencies]\npython="^3.12"\n'},
        {"pyproject.toml": '[project]\nname="p"\ndependencies=["x @ git+https://e/b"]\n'},
        {"package.json": '{"devDependencies":{"prettier":"3"}}'},
    ],
)  # fmt: skip
def test_unsupported_dependencies_do_not_stop_the_mission(client, fake, extra):
    tests = executed(client, fake, PY | extra, BUMP)
    assert tests["status"] == "passed" and "non installées" in tests["detail"]


SCRIPT = {"package.json": '{"scripts":{"test":"./t.sh"}}', "t.sh": "#!/bin/sh\nexit 0\n"}  # fmt: skip


@needs_docker
@pytest.mark.parametrize(
    "files,call,note",
    [
        (SCRIPT, tool("edit_file", path="t.sh", old="exit 0", new="exit 1"), "réussissait avant"),
        (SCRIPT, tool("delete_file", path="t.sh"), "réussissait avant"),
        ({"package.json": '{"scripts":{}}'},
         tool("edit_file", path="package.json", old="{}", new='{"test":"exit 3"}'), "absente avant"),
    ],
)  # fmt: skip
def test_a_failure_is_compared_with_the_base(client, fake, files, call, note):
    tests = executed(client, fake, files, [call])
    assert tests["status"] == "failed" and note in tests["detail"], tests


@pytest.mark.parametrize("action", ["message", "retry"])
def test_a_rejection_covers_the_drafts_it_was_built_on(client, fake, action):
    fake.turns = list(FIX)
    draft = ask(client)
    worker.run(draft)
    second = follow(client, fake, README, draft)
    client.post(f"/jobs/{second}/stop")
    if action == "retry":
        again = client.post(f"/jobs/{second}/retry").json()["id"]
    else:
        again = follow(client, fake, ["Bonjour."], second)
        assert state(client, again)["state"] == "answered"
    assert not store.get(again).get("seed")


@pytest.mark.parametrize("before,action", [("paused", "resume"), ("failed", "retry")])
def test_an_older_mission_asks_for_consent_again(client, fake, before, action):
    """Seen on a real iPhone: a mission paused before consent existed failed forever."""
    i = ask(client)
    client.post("/consent", json={"repo": "org/project", "share": False})
    store.change(store.get(i), before)
    assert client.post(f"/jobs/{i}/{action}").status_code == 412
    assert state(client, i)["state"] == before
    client.post("/consent", json={"repo": "org/project", "share": True})
    again = client.post(f"/jobs/{i}/{action}").json()["id"]
    fake.turns = ["Bonjour."]
    worker.run(again)
    assert state(client, again)["state"] == "answered"
