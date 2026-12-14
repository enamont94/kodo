"""Bounded read-only fallback. No execution, repository writes or external model."""

import base64
import difflib
import re
from urllib.parse import quote

import httpx

from . import checks, gateway, scm, store


def sources(client, branch, prompt):
    commit = client.get("commits/" + quote(branch, safe="")).raise_for_status().json()
    tree = commit["commit"]["tree"]["sha"]
    listing = client.get(f"git/trees/{tree}?recursive=1").raise_for_status().json()
    words = set(re.findall(r"\w{3,}", prompt.lower()))
    styles = bool(words & {"logo", "animation", "css", "style", "couleur"})
    candidates = [
        f
        for f in listing["tree"]
        if f["type"] == "blob"
        and f["mode"] in ("100644", "100755")
        and 0 < f.get("size", 0) <= 50000
        and checks.safe(f["path"])
        and not gateway.SECRET.search(f["path"])
    ]

    def rank(f):
        path = f["path"].lower()
        return (
            path in prompt,
            sum(w in path for w in words),
            styles and path.endswith(".css"),
            path.split("/")[-1].split(".")[0]
            in ("page", "index", "main", "app", "readme"),
            -path.count("/"),
        )

    files = {}
    for f in sorted(candidates, key=rank, reverse=True)[:8]:
        blob = client.get("git/blobs/" + f["sha"]).raise_for_status().json()
        try:
            body = base64.b64decode(blob["content"]).decode()
        except (ValueError, KeyError):
            continue
        if "\0" not in body and not gateway.SECRET.search(body):
            files[f["path"]] = body
    return commit["sha"], files


def draft(prompt, files):
    match = re.fullmatch(
        r"(?i)remplace (.+?) par (.+?) dans ([\w./-]+)", prompt.strip()
    )
    if not match:
        return ""
    old, new, path = match.groups()
    before = files.get(path, "")
    if before.count(old) != 1 or old == new:
        return ""
    after = before.replace(old, new, 1)
    if gateway.SECRET.search(after):
        return ""
    diff = "".join(
        difflib.unified_diff(
            before.splitlines(True), after.splitlines(True), "a/" + path, "b/" + path
        )
    )
    return diff if len(diff) <= 80000 and not gateway.SECRET.search(diff) else ""


def inspect(j, cfg):
    with store.action(
        j["id"], "repository", "Lecture directe GitHub", j["branch"]
    ) as out:
        with httpx.Client(
            base_url="https://api.github.com/repos/" + j["repo"] + "/",
            headers={"Authorization": "Bearer " + scm.reader(j, cfg)},
            timeout=5,
        ) as client:
            sha, files = sources(client, j["branch"], j["prompt"])
        out["proof"] = sha
        store.save_setting(j["owner"], "snapshot/" + j["id"], files)
        summary = f"Lecture seule · {sha[:8]} · {len(files)} fichiers consultables dans Fichiers. "
        if not j.get("ask") and not j.get("rollback"):
            diff = draft(j["prompt"], files)
            if diff:
                j["diff"] = diff
                summary += "Brouillon dans Diff. Aucun test ni envoi GitHub."
        if "diff" not in j:
            words = set(re.findall(r"\w{4,}", j["prompt"].lower()))
            hits = [
                path
                for path, body in files.items()
                if any(w in body.lower() for w in words)
            ]
            if hits:
                summary += "Correspondances dans " + ", ".join(hits[:3]) + ". "
            summary += "Aucun changement appliqué."
        j["inspection"] = summary
