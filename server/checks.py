import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from . import scm, store
from .gateway import SECRET, clean


def safe(path):
    return bool(
        re.fullmatch(r"[\w/-][\w./-]{0,199}", path)
        and not path.startswith("/")
        and not re.search(
            r"(?i)(?:^|/)\.|(?:^|[./_-])(?:tests?|spec|fixtures?|conftest|e2e|cypress|playwright|jest|vitest|__mocks__|mocks?|snapshots?|migrations?|vendor|node_modules|coverage|dist|build|__tests__)(?:[./_-]|$)|(?:secret|credentials?|lockfile|password|\.lock|dockerfile|package(?:-lock)?\.json|config\.|\.pem|\.key|\.env)",
            path,
        )
        and Path(path).suffix
        in {
            ".js",
            ".jsx",
            ".tsx",
            ".ts",
            ".py",
            ".go",
            ".rs",
            ".java",
            ".html",
            ".css",
            ".md",
            ".vue",
            ".svelte",
            ".scss",
            ".json",
        }
    )


def target(p, path):
    if not safe(path):
        raise ValueError("Chemin protégé")
    f = p / path
    if f.resolve() != f or f.is_symlink():
        raise ValueError("Lien interdit")
    return f


def files(p, prompt):
    words = set(re.findall(r"\w{3,}", prompt.lower()))
    result = {}
    for path in git_paths(p):
        if not safe(path):
            continue
        f = p / path
        if not f.is_file() or f.is_symlink() or f.stat().st_size > 50000:
            continue
        body = f.read_text(errors="replace")
        if SECRET.search(body) or "\0" in body:
            continue
        result[path] = body
        if len(result) >= 500:
            break

    def score(k):
        return sum(5 * (w in k.lower()) + (w in result[k].lower()) for w in words)

    return {k: result[k] for k in sorted(result, key=score, reverse=True)}


def git_paths(p):
    return scm.git(p, "ls-files", "-z").split("\0")[:-1]


def patch(p, edits):
    if not 1 <= len(edits) <= 20:
        raise ValueError("Nombre de modifications invalide")
    pending = {}
    for edit in edits:
        path = edit["path"]
        f = target(p, path)
        old, new = edit["old"], clean(edit["new"])
        s = pending.get(path)
        if s is None:
            s = clean(f.read_text()) if f.exists() else ""
        if (not old and (f.exists() or s)) or (old and s.count(old) != 1):
            raise ValueError("Ancre non unique dans " + path)
        pending[path] = clean(s.replace(old, new, 1))
    for path, s in pending.items():
        f = target(p, path)
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(s)
        scm.git(p, "add", "--", path)


def review(p, j):
    paths = scm.git(p, "diff", "--cached", "--name-only", "-z").split("\0")[:-1]
    if not paths or len(paths) > 20:
        raise ValueError("Diff vide ou trop large")
    for path in paths:
        f = target(p, path)
        if f.exists():
            clean(f.read_text())
    diff = clean(scm.git(p, "diff", "--cached", "--no-ext-diff"))
    if len(diff) > 80000:
        raise ValueError("Diff trop volumineux")
    j.update(diff=diff, tree=scm.git(p, "write-tree").strip())
    scm.git(p, "diff", "--cached", "--check")


def docker_args(name, d, image, cmd):
    return [
        "docker",
        "run",
        "--rm",
        "--pull=never",
        "--name",
        name,
        "--network=none",
        "--read-only",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
        "--pids-limit=192",
        "--cpus=2",
        "--memory=2g",
        "--user=65534:65534",
        "--tmpfs",
        "/tmp:rw,size=1g,mode=1777",
        "--mount",
        f"type=bind,src={d},dst=/input,readonly",
        "-e",
        "HOME=/tmp",
        "--entrypoint",
        "/bin/sh",
        image,
        "-ec",
        "mkdir /tmp/src; cp -R /input/. /tmp/src/; cd /tmp/src; " + cmd,
    ]


def checks(j, cfg, p, guard):
    if store.demo():
        s = (p / "index.html").read_text()
        if not re.search(r"<h1>[^<>]+</h1>", s) or not s.endswith("</html>\n"):
            raise ValueError("Structure HTML invalide")
        store.event(j["id"], "QA · structure HTML validée")
        return
    with tempfile.TemporaryDirectory(dir=p.parent) as tmp:
        d = Path(tmp)
        d.chmod(0o755)
        for path in git_paths(p):
            f = p / path
            if re.search(
                r"(?i)(^|/)(\.env|\.git|\.npmrc|\.netrc)|\.(pem|key)$|secret|credential",
                path,
            ):
                continue
            if f.is_symlink() or not f.is_file():
                raise ValueError("Sous-module ou lien interdit")
            if f.stat().st_size > 10_000_000:
                raise ValueError("Fichier trop volumineux")
            if (
                f.suffix not in (".png", ".woff", ".woff2", ".jpg", ".webp", ".ico")
                and f.name
                not in (
                    "package-lock.json",
                    "pnpm-lock.yaml",
                    "yarn.lock",
                    "uv.lock",
                    "poetry.lock",
                )
                and SECRET.search(f.read_bytes().decode(errors="ignore"))
            ):
                raise RuntimeError("Sandbox bloquée par le contrôle de secrets")
            (d / path).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(f, d / path)
            (d / path).chmod(0o644)
        name = "kodo-" + j["id"]
        for stage in ("lint", "typecheck", "test", "build"):
            guard()
            cmd = cfg["checks"][stage]
            if not cmd.strip():
                raise ValueError("Contrôle absent")
            store.event(j["id"], "QA · " + stage)
            proc = subprocess.Popen(
                docker_args(
                    name,
                    d,
                    cfg["image"],
                    (
                        "pip install --no-index --require-hashes --find-links=/wheels -r requirements.txt --target /tmp/deps && export PYTHONPATH=/tmp/deps && "
                        if cfg.get("offline_wheels")
                        else ""
                    )
                    + cmd,
                ),
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
            )
            import os
            import selectors

            buf = b""
            with selectors.DefaultSelector() as sel:
                sel.register(proc.stdout, selectors.EVENT_READ)
                try:
                    while True:
                        guard()
                        if sel.select(0.5):
                            chunk = os.read(proc.stdout.fileno(), 4096)
                            if not chunk:
                                break
                            buf = (buf + chunk)[-4000:]
                            if cfg.get("stream_logs") and chunk.strip():
                                text = chunk.decode(errors="replace")[:500]
                                if not SECRET.search(text):
                                    store.event(j["id"], text)
                    if proc.wait(timeout=5):
                        raise ValueError(
                            "Échec "
                            + stage
                            + " "
                            + clean(buf.decode(errors="replace")[-1200:])
                        )
                finally:
                    if proc.poll() is None:
                        subprocess.run(
                            ["docker", "rm", "-f", name],
                            timeout=10,
                            capture_output=True,
                        )
                        proc.kill()
            store.event(j["id"], stage + " ✓")


def semantic(data, q):
    """Rank a bounded lexical shortlist with a local Ollama embedding model."""
    import math
    import os

    import httpx

    url = os.getenv("OLLAMA_URL", "http://127.0.0.1:11434/v1").removesuffix("/v1")
    names = list(data)[:32]
    items = [clean(q[:500])] + [k + "\n" + data[k][:1300] for k in names]
    vectors = (
        httpx.post(
            url + "/api/embed",
            json={"model": os.environ["EMBED_MODEL"], "input": items},
            timeout=30,
        )
        .raise_for_status()
        .json()["embeddings"]
    )

    def score(v):
        return sum(a * b for a, b in zip(vectors[0], v, strict=True)) / (
            math.hypot(*v) or 1
        )

    return [
        k
        for k, v in sorted(
            zip(names, vectors[1:], strict=True),
            key=lambda pair: score(pair[1]),
            reverse=True,
        )[:10]
    ]
