import base64
import os
import re
import subprocess
import time
from pathlib import Path

import httpx
import jwt

from . import store


def git(path, *args, token=None):
    env = {
        "PATH": os.environ["PATH"],
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": "/dev/null",
        "GIT_TERMINAL_PROMPT": "0",
        "LC_ALL": "C.UTF-8",
    }
    if token:
        env.update(
            GIT_CONFIG_COUNT="1",
            GIT_CONFIG_KEY_0="http.https://github.com/.extraheader",
            GIT_CONFIG_VALUE_0="Authorization: Basic "
            + base64.b64encode(("x-access-token:" + token).encode()).decode(),
        )
    return subprocess.run(
        [
            "git",
            "-c",
            "core.hooksPath=/dev/null",
            "-c",
            "user.name=Kodo",
            "-c",
            "user.email=kodo@users.noreply.github.com",
            *args,
        ],
        cwd=path,
        env=env,
        check=True,
        timeout=90,
        capture_output=True,
        text=True,
    ).stdout


def has_key():
    return bool(os.getenv("GITHUB_APP_ID")) and bool(
        os.getenv("GITHUB_PRIVATE_KEY") or os.getenv("GITHUB_KEY_FILE")
    )


def _app_jwt():
    from cryptography.hazmat.primitives.serialization import load_pem_private_key

    # GITHUB_PRIVATE_KEY holds the PEM itself (Vercel, GitHub Actions);
    # GITHUB_KEY_FILE points to it on a server.
    pem = os.getenv("GITHUB_PRIVATE_KEY", "").replace("\\n", "\n").strip()
    data = pem.encode() if pem else Path(os.environ["GITHUB_KEY_FILE"]).read_bytes()
    passfile = os.environ.get("GITHUB_KEY_PASSWORD_FILE")
    key = load_pem_private_key(
        data,
        password=Path(passfile).read_bytes().rstrip(b"\r\n") if passfile else None,
    )
    now = int(time.time())
    return jwt.encode(
        {"iat": now - 60, "exp": now + 480, "iss": os.environ["GITHUB_APP_ID"]},
        key,
        algorithm="RS256",
    )


def token(inst, perms, repos=None):
    body = {"permissions": perms}
    if repos:
        body["repositories"] = repos
    return (
        httpx.post(
            f"https://api.github.com/app/installations/{int(inst)}/access_tokens",
            headers={"Authorization": "Bearer " + _app_jwt()},
            json=body,
            timeout=15,
        )
        .raise_for_status()
        .json()["token"]
    )


def installation(j, cfg, write=False):
    if store.demo():
        return
    perms = {
        "contents": "write" if write else "read",
        "pull_requests": "write" if write else "read",
    }
    if cfg.get("deployments"):
        perms["deployments"] = "read"
    return token(cfg["installation"], perms, [j["repo"].split("/")[1]])


_found: dict = {}


def discover(inst, ttl=60):
    """Repositories the GitHub App can reach in this installation (cached)."""
    hit = _found.get(inst)
    if hit and time.time() - hit[0] < ttl:
        return hit[1]
    t = token(inst, {"metadata": "read"})
    repos, page = {}, 1
    while True:
        r = httpx.get(
            "https://api.github.com/installation/repositories",
            params={"per_page": 100, "page": page},
            headers={"Authorization": "Bearer " + t},
            timeout=15,
        ).raise_for_status()
        batch = r.json()["repositories"]
        for x in batch:
            if not x.get("archived"):
                repos[x["full_name"]] = x["default_branch"]
        if len(batch) < 100:
            break
        page += 1
    _found[inst] = (time.time(), repos)
    return repos


_granted: dict = {}

NEEDED = {
    "actions": "Actions",
    "contents": "Contents",
    "pull_requests": "Pull requests",
}


def granted(inst, ttl=60):
    """Permissions the account actually accepted for this installation (cached)."""
    hit = _granted.get(inst)
    if hit and time.time() - hit[0] < ttl:
        return hit[1]
    perms = (
        httpx.get(
            f"https://api.github.com/app/installations/{int(inst)}",
            headers={"Authorization": "Bearer " + _app_jwt()},
            timeout=15,
        )
        .raise_for_status()
        .json()
        .get("permissions", {})
    )
    _granted[inst] = (time.time(), perms)
    return perms


def missing(inst, needed=("actions", "contents", "pull_requests")):
    perms = granted(inst)
    return [NEEDED[k] for k in needed if perms.get(k) != "write"]


def explain(e):
    """French, secret-free reason for a GitHub App failure."""
    r = getattr(e, "response", None)
    if r is None:
        return "GitHub injoignable · " + type(e).__name__
    try:
        msg = str(r.json().get("message", ""))
    except ValueError:
        msg = ""
    if r.status_code == 422 and "permission" in msg.lower():
        return (
            "La GitHub App n’a pas les permissions nécessaires (Actions, Contents, "
            "Pull requests en Read and write). Ajoutez-les, acceptez-les sur "
            "l’installation, puis réessayez."
        )
    if r.status_code == 401:
        return "Clé privée de la GitHub App refusée (GITHUB_PRIVATE_KEY)."
    if r.status_code == 404:
        return "Workflow kodo-worker.yml ou dépôt introuvable pour la GitHub App."
    return f"GitHub a refusé la demande (HTTP {r.status_code}) {msg[:120]}".strip()


def dispatch():
    """Start the free GitHub Actions worker (workflow kodo-worker.yml)."""
    repo = os.environ["KODO_RUNNER_REPO"]
    t = token(
        os.environ["KODO_RUNNER_INSTALLATION"],
        {"actions": "write"},
        [repo.split("/")[1]],
    )
    response = httpx.post(
        f"https://api.github.com/repos/{repo}/actions/workflows/kodo-worker.yml/dispatches",
        headers={"Authorization": "Bearer " + t, "X-GitHub-Api-Version": "2026-03-10"},
        json={"ref": os.getenv("KODO_RUNNER_REF", "main")},
        timeout=15,
    ).raise_for_status()

    if response.status_code == 200:
        return response.json().get("workflow_run_id")


def run_status(run):
    repo = os.environ["KODO_RUNNER_REPO"]
    t = token(
        os.environ["KODO_RUNNER_INSTALLATION"],
        {"actions": "read"},
        [repo.split("/")[1]],
    )
    result = (
        httpx.get(
            f"https://api.github.com/repos/{repo}/actions/runs/{int(run)}",
            headers={"Authorization": "Bearer " + t},
            timeout=6,
        )
        .raise_for_status()
        .json()
    )
    return result.get("conclusion")


def reader(j, cfg):
    if not store.demo():
        return token(
            cfg["installation"], {"contents": "read"}, [j["repo"].split("/")[1]]
        )


def api(j, cfg, method, path, **body):
    token = installation(j, cfg, method != "GET")
    return (
        httpx.request(
            method,
            "https://api.github.com/repos/" + j["repo"] + path,
            headers={"Authorization": "Bearer " + token},
            json=body or None,
            timeout=20,
        )
        .raise_for_status()
        .json()
    )


def seed():
    d = store.root() / "bonjour.git"
    if not d.exists():
        p = store.root() / "seed"
        p.mkdir(exist_ok=True)
        git(p, "init", "-b", "main")
        (p / "index.html").write_text(
            '<!doctype html>\n<html lang="fr">\n<title>Démo</title>\n<body style="font:24px system-ui;padding:40px;background:#fff7ed">\n<h1>Bonjour</h1>\n<p>Mon premier projet</p>\n</body>\n</html>\n'
        )
        git(p, "add", "index.html")
        git(p, "commit", "-m", "Initial page")
        git(p, "clone", "--bare", ".", str(d))
    return str(d)


def clone(j, cfg, p):
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", j["repo"]):
        raise ValueError("Dépôt invalide")
    src = seed() if store.demo() else "https://github.com/" + j["repo"] + ".git"
    git(
        p.parent,
        "clone",
        "--single-branch",
        "--branch",
        j["branch"],
        "--",
        src,
        str(p),
        token=reader(j, cfg),
    )
    j["base"] = git(p, "rev-parse", "HEAD").strip()
    j["head"] = "kodo/" + j["id"]
    git(p, "switch", "-c", j["head"])


def publish(j, cfg, p):
    if (
        git(p, "write-tree").strip() != j["tree"]
        or git(p, "rev-parse", "HEAD").strip() != j["base"]
    ):
        raise ValueError("Diff modifié")
    git(p, "commit", "-m", "Kodo " + j["id"][:10])
    j["sha"] = git(p, "rev-parse", "HEAD").strip()
    git(
        p,
        "push",
        "origin",
        "HEAD:refs/heads/" + j["head"],
        token=installation(j, cfg, True),
    )
    store.event(j["id"], "Push · " + j["sha"])
    if store.demo():
        return "pushed"
    pr = api(
        j,
        cfg,
        "POST",
        "/pulls",
        base=j["branch"],
        head=j["head"],
        title="Kodo · " + j["id"][:10],
        body="Contrôles locaux validés. Revoir le diff et les contrôles GitHub.",
    )
    j.update(pr=pr["number"], url=pr["html_url"])
    return "pr_open"


def merge(j, cfg):
    if store.demo() or not cfg.get("merge"):
        raise ValueError("Fusion interdite")
    from urllib.parse import quote

    branch = api(j, cfg, "GET", "/branches/" + quote(j["branch"], safe=""))
    if not branch.get("protected"):
        raise ValueError("Branche non protégée")
    path = f"/pulls/{j['pr']}"
    pr = api(j, cfg, "GET", path)
    if (
        pr["head"]["sha"] != j["sha"]
        or pr["base"]["ref"] != j["branch"]
        or pr["base"]["sha"] != j["base"]
        or pr["mergeable_state"] != "clean"
        or pr["draft"]
        or pr["state"] != "open"
    ):
        raise ValueError("Fusion bloquée par GitHub ou base modifiée")
    result = api(j, cfg, "PUT", path + "/merge", sha=j["sha"], merge_method="squash")
    if not result.get("merged"):
        raise ValueError("Fusion refusée")
    j["merged_sha"] = result["sha"]


def deployment(j, cfg):
    if not cfg.get("deployments"):
        return "Suivi non configuré"
    sha = j.get("merged_sha", j["sha"])
    deployments = api(j, cfg, "GET", "/deployments?sha=" + sha)
    if not deployments:
        return "Aucun déploiement trouvé"
    statuses = api(j, cfg, "GET", f"/deployments/{deployments[0]['id']}/statuses")
    if not statuses:
        return "En attente"
    return deployments[0]["environment"] + " · " + statuses[0]["state"]
