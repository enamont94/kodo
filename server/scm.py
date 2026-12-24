import base64
import os
import re
import subprocess
import time
from pathlib import Path
from urllib.parse import quote

import httpx
import jwt

from . import broker, gateway, store


def root():
    return os.getenv("GITHUB_API", "https://api.github.com").rstrip("/")


def git(path, *args):
    env = {
        "PATH": os.environ["PATH"],
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": "/dev/null",
        "GIT_TERMINAL_PROMPT": "0",
        "LC_ALL": "C.UTF-8",
    }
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
    return (
        broker.active()
        or bool(os.getenv("GITHUB_APP_ID"))
        and bool(os.getenv("GITHUB_PRIVATE_KEY") or os.getenv("GITHUB_KEY_FILE"))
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


_tokens: dict = {}


def token(inst, perms, repos=None):
    """Short-lived installation token limited to these permissions and repositories."""
    key = (str(inst), tuple(sorted(perms.items())), tuple(repos or ()))
    hit = _tokens.get(key)
    if hit and time.time() - hit[0] < 2400:
        return hit[1]
    if broker.active():
        value = broker.token(inst, perms, repos)
        _tokens[key] = (time.time(), value)
        return value
    body = {"permissions": perms}
    if repos:
        body["repositories"] = repos
    value = (
        httpx.post(
            root() + f"/app/installations/{int(inst)}/access_tokens",
            headers={"Authorization": "Bearer " + _app_jwt()},
            json=body,
            timeout=15,
        )
        .raise_for_status()
        .json()["token"]
    )
    _tokens[key] = (time.time(), value)
    return value


_found: dict = {}


def discover(inst, ttl=60):
    """Repositories the GitHub App can reach in this installation (cached)."""
    hit = _found.get(inst)
    if hit and time.time() - hit[0] < ttl:
        return hit[1]
    try:
        repos = _discover(inst)
    except httpx.HTTPError:
        # A short GitHub outage must not make every mission disappear.
        if hit and time.time() - hit[0] < 3600:
            return hit[1]
        raise
    _found[inst] = (time.time(), repos)
    return repos


def _discover(inst):
    t = token(inst, {"metadata": "read"})
    repos, page = {}, 1
    while True:
        r = httpx.get(
            root() + "/installation/repositories",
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
            root() + f"/app/installations/{int(inst)}",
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
    if r.request.url.path.endswith("/access_tokens") and r.status_code in (403, 404):
        return "Installation de la GitHub App introuvable ou suspendue. Réinstallez-la, puis réessayez."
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
    if r.status_code == 403 and (
        "rate limit" in msg.lower() or r.headers.get("x-ratelimit-remaining") == "0"
    ):
        return "Limite d’appels GitHub atteinte. Réessayez plus tard."
    if r.status_code == 403:
        return "Permission GitHub insuffisante pour cette action sur ce dépôt."
    if r.status_code == 404 and "/dispatches" not in str(r.request.url):
        return "Dépôt, branche ou élément introuvable pour la GitHub App."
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
        root() + f"/repos/{repo}/actions/workflows/kodo-worker.yml/dispatches",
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
            root() + f"/repos/{repo}/actions/runs/{int(run)}",
            headers={"Authorization": "Bearer " + t},
            timeout=6,
        )
        .raise_for_status()
        .json()
    )
    return result.get("conclusion")


def reader(j, cfg):
    return token(cfg["installation"], {"contents": "read"}, [j["repo"].split("/")[1]])


def call(repo, cfg, method, path, body=None, perms=None, timeout=20):
    perms = perms or (
        {"contents": "read"} if method == "GET" else {"contents": "write"}
    )
    r = httpx.request(
        method,
        root() + "/repos/" + repo + path,
        headers={
            "Authorization": "Bearer "
            + token(cfg["installation"], perms, [repo.split("/")[1]]),
            "Accept": "application/vnd.github+json",
        },
        json=body,
        timeout=timeout,
    )
    if r.status_code == 401:
        _tokens.clear()  # revoked or expired: the next attempt asks for a new one
    r.raise_for_status()
    return r.json() if r.content else {}


PR = {"contents": "write", "pull_requests": "write"}
PR_READ = {"contents": "read", "pull_requests": "read"}


def valid_branch(name):
    return bool(
        re.fullmatch(r"\w[\w./-]{0,199}", name)
        and ".." not in name
        and "//" not in name
        and not name.endswith(("/", ".", ".lock"))
    )


def branches(repo, cfg):
    names = []
    for page in range(1, 6):
        batch = call(repo, cfg, "GET", f"/branches?per_page=100&page={page}")
        names += [b["name"] for b in batch]
        if len(batch) < 100:
            break
    return names


def head(repo, cfg, branch):
    if not valid_branch(branch):
        raise ValueError("Branche refusée")
    return call(repo, cfg, "GET", "/git/ref/heads/" + quote(branch))["object"]["sha"]


_trees: dict = {}


def tree(repo, cfg, ref):
    """Paths at a branch or commit: (files, truncated)."""
    sha = ref if re.fullmatch(r"[0-9a-f]{40}", ref) else head(repo, cfg, ref)
    if (repo, sha) not in _trees:
        data = call(repo, cfg, "GET", f"/git/trees/{sha}?recursive=1")
        if len(_trees) > 20:
            _trees.clear()
        _trees[repo, sha] = (
            [f["path"] for f in data["tree"] if f["type"] == "blob"][:20000],
            bool(data.get("truncated")),
        )
    return _trees[repo, sha]


def content(repo, cfg, ref, path):
    """Text of one file at a ref, or None when it does not exist."""
    try:
        f = call(repo, cfg, "GET", f"/contents/{quote(path)}?ref={quote(ref, safe='')}")
    except httpx.HTTPStatusError as e:
        if e.response.status_code == 404:
            return None
        raise
    if not isinstance(f, dict) or f.get("type") != "file":
        raise ValueError("Ce chemin n’est pas un fichier")
    if f.get("encoding") != "base64":
        raise ValueError("Fichier trop volumineux")
    try:
        return base64.b64decode(f["content"]).decode()
    except UnicodeDecodeError:
        raise ValueError("Fichier binaire") from None


def checkout(repo, cfg, sha, folder):
    """Download one commit as a workspace. No credential reaches the disk."""
    from .workspace import MAX_BYTES, Workspace

    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    archive = folder / "source.tar.gz"
    url = f"{root()}/repos/{repo}/tarball/{sha}"
    headers = {"Authorization": "Bearer " + reader({"repo": repo}, cfg)}
    for _ in range(3):
        with httpx.stream("GET", url, headers=headers, timeout=60) as r:
            if r.is_redirect:
                # The signed codeload URL must not receive the installation token.
                url, headers = r.headers["location"], {}
                continue
            if r.status_code != 200:
                r.read()
                r.raise_for_status()
            size = 0
            with open(archive, "wb") as f:
                for block in r.iter_bytes():
                    size += len(block)
                    if size > MAX_BYTES:
                        raise ValueError("Dépôt trop volumineux pour Kodo")
                    f.write(block)
            break
    else:
        raise ValueError("Téléchargement du dépôt impossible")
    try:
        return Workspace.unpack(archive, folder / "src", sha)
    finally:
        archive.unlink(missing_ok=True)


class Conflict(ValueError):
    pass


def title(j):
    line = gateway.redact(" ".join(j["prompt"].split()))
    return "Kodo · " + (line[:69] + "…" if len(line) > 70 else line)


def body(j):
    tests = j.get("tests") or {}
    state = {
        "passed": "Tests réussis dans un conteneur isolé",
        "failed": "Des tests échouent encore",
    }.get(tests.get("status"), "Tests non exécutés par Kodo")
    detail = tests.get("detail", "")[-1500:].replace("```", "~~~")
    return (
        # Model text must not close an issue or notify anyone.
        re.sub(
            r"([@#])(?=\w)", "\\1\u200b", gateway.redact(j.get("answer") or "")[:6000]
        )
        + "\n\n**"
        + state
        + "**"
        + ("\n\n```\n" + detail + "\n```" if detail else "")
        + "\n\n---\nDiff relu et approuvé dans Kodo · mission "
        + j["id"]
    )


def conflicts(j, cfg, paths):
    """Files of this mission that also changed on the target branch since its base."""
    now = head(j["repo"], cfg, j["branch"])
    origin = j.get("origin") or j["base"]
    if now == origin:
        return []
    diff = call(j["repo"], cfg, "GET", f"/compare/{origin}...{now}")
    if len(diff.get("files", [])) >= 300:  # GitHub lists 300 files at most
        return sorted(
            p for p in paths
            if content(j["repo"], cfg, origin, p) != content(j["repo"], cfg, now, p)
        )  # fmt: skip
    moved = {f["filename"] for f in diff.get("files", [])}
    moved |= {f.get("previous_filename") for f in diff.get("files", [])}
    return sorted(moved & set(paths))


def publish_api(j, cfg, changes, executable, save):
    """Commit, branch and pull request through the Git Data API.

    Every step is saved and re-checked, so a crashed publication can be replayed
    without creating a second branch or pull request. Never force-pushes.
    """
    repo = j["repo"]
    # On an open pull request, GitHub itself reports conflicts with the target.
    clash = [] if j.get("pr") else conflicts(j, cfg, changes)
    if clash:
        raise Conflict(
            "Conflit : "
            + ", ".join(clash[:5])
            + f" a changé sur {j['branch']} depuis l’analyse. Touchez « Mettre à jour »."
        )
    if not j.get("sha"):
        parent = call(repo, cfg, "GET", "/git/commits/" + j["base"])
        entries = [
            {
                "path": path,
                "mode": "100755" if executable(path) else "100644",
                "type": "blob",
                **({"sha": None} if text is None else {"content": text}),
            }
            for path, text in sorted(changes.items())
        ]
        new = {"base_tree": parent["tree"]["sha"], "tree": entries}
        t = call(repo, cfg, "POST", "/git/trees", new, timeout=60)
        commit = {
            "message": title(j) + "\n\nMission Kodo " + j["id"],
            "tree": t["sha"],
            "parents": [j["base"]],
        }
        j["sha"] = call(repo, cfg, "POST", "/git/commits", commit)["sha"]
        save()
    try:
        current = head(repo, cfg, j["head"])
    except httpx.HTTPStatusError as e:
        if e.response.status_code != 404:
            raise
        current = None
    if current is None:
        ref = {"ref": "refs/heads/" + j["head"], "sha": j["sha"]}
        call(repo, cfg, "POST", "/git/refs", ref)
    elif current != j["sha"]:
        ref = {"sha": j["sha"], "force": False}
        try:
            call(repo, cfg, "PATCH", "/git/refs/heads/" + quote(j["head"]), ref)
        except httpx.HTTPStatusError as e:
            if e.response.status_code == 422:
                raise Conflict(
                    f"La branche {j['head']} a avancé sur GitHub. Touchez « Mettre à jour »."
                ) from None
            raise
    if not j.get("pr"):
        source = quote(repo.split("/")[0] + ":" + j["head"], safe="")
        found = call(
            repo, cfg, "GET", f"/pulls?state=open&head={source}", perms=PR_READ
        )
        new = {
            "base": j["branch"],
            "head": j["head"],
            "title": title(j),
            "body": body(j),
        }
        pr = found[0] if found else call(repo, cfg, "POST", "/pulls", new, perms=PR)
        j.update(pr=pr["number"], url=pr["html_url"])
        save()
    return "pr_open"


FAILED = (
    "failure",
    "timed_out",
    "cancelled",
    "action_required",
    "startup_failure",
)


def ci(repo, cfg, sha):
    """Result of the GitHub checks for a commit, or an explicit unknown."""
    try:
        runs = call(
            repo,
            cfg,
            "GET",
            f"/commits/{sha}/check-runs?per_page=100",
            perms={"checks": "read"},
        )["check_runs"]
    except httpx.HTTPStatusError as e:
        if e.response.status_code not in (403, 404, 422):
            raise
        return "unknown", "Permission « Checks » absente de la GitHub App"
    bad = [r["name"] for r in runs if r["conclusion"] in FAILED]
    waiting = [r["name"] for r in runs if r["status"] != "completed"]
    if not runs:
        return "none", "Aucun contrôle GitHub sur ce commit"
    if bad:
        return "failure", "Échec : " + ", ".join(bad[:4])
    if waiting:
        return "pending", "En cours : " + ", ".join(waiting[:4])
    good = [r for r in runs if r["conclusion"] == "success"]
    if not good:
        return "none", "Tous les contrôles ont été ignorés"
    return "success", f"{len(good)} contrôle(s) réussis sur {len(runs)}"


def refresh(j, cfg):
    """Real state of the pull request, its checks and its deployment."""
    repo = j["repo"]
    pr = call(repo, cfg, "GET", f"/pulls/{j['pr']}", perms=PR_READ)
    if pr.get("merged"):
        j["merged_sha"] = pr["merge_commit_sha"]
    checks, detail = ci(repo, cfg, pr["head"]["sha"])
    j["pr_status"] = {
        "state": "merged" if pr.get("merged") else pr["state"],
        "mergeable": pr.get("mergeable"),
        "checks": checks,
        "detail": detail,
        "deployment": deployment(j, cfg),
        "at": int(time.time()),
    }
    if pr.get("merged"):
        return "merged"
    return "pr_open" if pr["state"] == "open" else "closed"


def close(j, cfg):
    """Close the pull request and delete the kodo/ branch this mission created."""
    if not re.fullmatch(r"kodo/[0-9a-f]{32}", j.get("head", "")):
        raise ValueError("Seule une branche créée par Kodo peut être supprimée")
    path = f"/pulls/{j['pr']}"
    call(j["repo"], cfg, "PATCH", path, {"state": "closed"}, perms=PR)
    try:
        call(j["repo"], cfg, "DELETE", "/git/refs/heads/" + quote(j["head"]))
    except httpx.HTTPStatusError as e:
        if e.response.status_code not in (404, 422):
            raise


def merge(j, cfg):
    if store.demo() or cfg.get("merge") is not True:
        raise ValueError("Fusion interdite")
    repo, path = j["repo"], f"/pulls/{j['pr']}"
    pr = call(repo, cfg, "GET", path, perms=PR_READ)
    if pr.get("merged"):  # replay after a crash
        j["merged_sha"] = pr["merge_commit_sha"]
        return
    branch = call(repo, cfg, "GET", "/branches/" + quote(j["branch"], safe=""))
    if not branch.get("protected"):
        raise ValueError("Branche non protégée")
    if (
        pr["head"]["sha"] != j["sha"]
        or pr["base"]["ref"] != j["branch"]
        or pr["mergeable_state"] != "clean"
        or pr["draft"]
        or pr["state"] != "open"
    ):
        raise ValueError("Fusion bloquée par GitHub")
    order = {"sha": j["sha"], "merge_method": "squash"}
    result = call(repo, cfg, "PUT", path + "/merge", order, perms=PR)
    if not result.get("merged"):
        raise ValueError("Fusion refusée")
    j["merged_sha"] = result["sha"]


def deployment(j, cfg):
    repo, perms = j["repo"], {"deployments": "read"}
    path = "/deployments?per_page=1&sha=" + (j.get("merged_sha") or j["sha"])
    try:
        found = call(repo, cfg, "GET", path, perms=perms)
        if not found:
            return "Aucun déploiement pour ce commit"
        path = f"/deployments/{found[0]['id']}/statuses"
        statuses = call(repo, cfg, "GET", path, perms=perms)
    except httpx.HTTPStatusError as e:
        if e.response.status_code in (403, 404, 422):
            return "Permission « Deployments » absente de la GitHub App"
        raise
    state = statuses[0]["state"] if statuses else "en attente"
    return found[0]["environment"] + " · " + state


# --- Demo: a real local Git repository, no network ----------------------------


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
    git(p.parent, "clone", "--branch", j["branch"], "--", seed(), str(p))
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
    git(p, "push", "origin", "HEAD:refs/heads/" + j["head"])
    store.event(j["id"], "Push · " + j["sha"])
    return "pushed"
