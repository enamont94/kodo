import pytest
from fastapi.testclient import TestClient

from server import api, checks, gateway, sandbox, scm, store, worker, workspace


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
    worker.run(store.candidates()[0])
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


def test_auth(monkeypatch):
    monkeypatch.delenv("KODO_DEMO", raising=False)
    with pytest.raises(api.HTTPException) as exc:
        api.auth("")
    assert exc.value.status_code == 401


def test_merge_protections(monkeypatch):
    monkeypatch.delenv("KODO_DEMO", raising=False)
    job = dict(repo="o/r", pr=4, sha="expected", branch="main", base="base")
    pr = dict(
        head={"sha": "expected"}, base={"ref": "main"}, draft=False, state="open",
        mergeable_state="clean",
    )  # fmt: skip
    protected = {"protected": True}

    def call(repo, cfg, method, path, body=None, **kw):
        if method == "PUT":
            assert body == {"sha": "expected", "merge_method": "squash"}
            return {"merged": True, "sha": "squashed"}
        return protected if path.startswith("/branches/") else pr

    monkeypatch.setattr(scm, "call", call)
    with pytest.raises(ValueError):
        scm.merge(job, {})
    for key, bad in (
        ("mergeable_state", "blocked"),
        ("head", {"sha": "other"}),
        ("draft", True),
    ):
        good, pr[key] = pr[key], bad
        with pytest.raises(ValueError):
            scm.merge(job, dict(merge=True))
        pr[key] = good
    protected["protected"] = False
    with pytest.raises(ValueError):
        scm.merge(job, dict(merge=True))
    protected["protected"] = True
    scm.merge(job, dict(merge=True))
    assert job["merged_sha"] == "squashed"


def test_encrypted_app_key(tmp_path, monkeypatch):
    import httpx
    import jwt
    from cryptography.hazmat.primitives import serialization as ser
    from cryptography.hazmat.primitives.asymmetric import rsa

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = key.private_bytes(
        ser.Encoding.PEM,
        ser.PrivateFormat.PKCS8,
        ser.BestAvailableEncryption(b"fixture"),
    )
    (tmp_path / "app.pem").write_bytes(pem)
    (tmp_path / "pw").write_bytes(b"fixture")
    monkeypatch.delenv("GITHUB_PRIVATE_KEY", raising=False)
    monkeypatch.setenv("GITHUB_KEY_FILE", str(tmp_path / "app.pem"))
    monkeypatch.setenv("GITHUB_KEY_PASSWORD_FILE", str(tmp_path / "pw"))
    monkeypatch.setenv("GITHUB_APP_ID", "123")
    scm._tokens.clear()

    def handler(url, headers, json, timeout):
        assert url.endswith("/42/access_tokens")
        token = headers["Authorization"].split()[1]
        assert jwt.decode(token, key.public_key(), algorithms=["RS256"])["iss"] == "123"
        assert json == {"repositories": ["demo"], "permissions": {"contents": "read"}}
        return httpx.Response(
            201, json={"token": "ephemeral"}, request=httpx.Request("POST", url)
        )

    monkeypatch.setattr(scm.httpx, "post", handler)
    assert scm.reader({"repo": "org/demo"}, {"installation": 42}) == "ephemeral"
    scm._tokens.clear()


def test_container_arguments():
    cmd = sandbox.run_args("kodo", "image", "none")
    for flag in ("--read-only", "--cap-drop=ALL", "--pull=never", "--user=65533:65533",
                 "--security-opt=no-new-privileges", "--memory=3g", "--pids-limit=512"):  # fmt: skip
        assert flag in cmd
    assert cmd[cmd.index("--network") + 1] == "none"
    assert "docker.sock" not in str(cmd) and "-v" not in cmd and "--mount" not in cmd


@pytest.mark.parametrize(
    "text",
    [
        "ghp_" + "a" * 36,
        "AIza" + "b" * 35,
        "postgres://user:motdepasse@host/db",
        "-----BEGIN RSA PRIVATE KEY-----\nabc\n-----END RSA PRIVATE KEY-----",
        'password = "correct-horse"',
        "API_KEY=abcdef123456",
        "client_secret: 'zzzzzzzzzz'",
        "Authorization: Bearer " + "x" * 30,
    ],
)
def test_redaction(text):
    out = gateway.redact("avant\n" + text + "\naprès")
    assert gateway.MASK in out and out.startswith("avant") and out.endswith("après")


@pytest.mark.parametrize(
    "code",
    [
        "token = get_token()",
        "password = form.password",
        "const apiKey = process.env.API_KEY;",
        "token: str = Header()",
        "sha = '" + "a1" * 20 + "'",
        "url = f'https://{user}:{password}@{host}'",
    ],
)
def test_redaction_leaves_code_alone(code):
    assert gateway.redact(code) == code and gateway.clean(code) == code


def test_workspace_paths(tmp_path):
    for bad in ("../x", "/etc/passwd", "a/../../b", ".git/config", "x/.GIT/hooks/a", ".env",
                "web/.env.local", "id_rsa", "deploy.pem", "a\x00b", ""):  # fmt: skip
        with pytest.raises(ValueError):
            workspace.check(bad)
    assert workspace.check("./.env.example") == ".env.example"
    assert workspace.check("tests/a.py", write=True)
    with pytest.raises(ValueError):
        workspace.check(".github/workflows/ci.yml", write=True)


def test_archive_cannot_escape(tmp_path):
    import io
    import tarfile

    def pack(*members):
        with tarfile.open(tmp_path / "a.tgz", "w:gz") as tar:
            for name, kind, link in members:
                m = tarfile.TarInfo(name)
                m.type, m.linkname, m.size = (
                    kind,
                    link,
                    2 if kind == tarfile.REGTYPE else 0,
                )
                tar.addfile(m, io.BytesIO(b"ok"))

    pack(("r/a.txt", tarfile.REGTYPE, ""), ("r/link", tarfile.SYMTYPE, "/etc"))
    ws = workspace.Workspace.unpack(tmp_path / "a.tgz", tmp_path / "w", "sha")
    assert ws.paths() == ["a.txt"]
    pack(("r/../../evil", tarfile.REGTYPE, ""))
    with pytest.raises(ValueError):
        workspace.Workspace.unpack(tmp_path / "a.tgz", tmp_path / "w", "sha")
    assert not (tmp_path / "evil").exists()


def test_diff_applies_with_git(tmp_path):
    """The displayed diff is a valid patch, including new, deleted and unterminated files."""
    src = tmp_path / "w"
    src.mkdir()
    before = {"a.txt": "un\ndeux", "b.txt": "x\n", "c.txt": "crlf\r\nfin\r\n"}
    for k, v in before.items():
        (src / k).write_bytes(v.encode())
    ref = tmp_path / "ref"
    __import__("shutil").copytree(src, ref)
    ws = workspace.Workspace(src, "sha")
    ws.edit("a.txt", "deux", "trois")
    ws.delete("b.txt")
    ws.write("d/e.txt", "neuf\n")
    ws.edit("c.txt", "crlf\nfin", "CRLF\nfin")
    diff, files = ws.diff()
    (tmp_path / "p.diff").write_bytes(diff.encode())
    scm.git(ref, "init", "-q")
    scm.git(ref, "apply", str(tmp_path / "p.diff"))
    assert (ref / "a.txt").read_text() == "un\ntrois" and not (ref / "b.txt").exists()
    assert (ref / "d/e.txt").read_text() == "neuf\n"
    assert (ref / "c.txt").read_bytes() == b"CRLF\r\nfin\r\n" and len(files) == 4
    ws.edit("a.txt", "trois", "deux")
    assert "a.txt" not in ws.changes
