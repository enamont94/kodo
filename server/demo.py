"""Local demo: real Git operations, deterministic "Remplace X par Y" edits, no AI."""

import html
import re

from . import checks, gateway, scm, store


def snapshot(j, p):
    store.save_setting(j["owner"], "snapshot/" + j["id"], checks.files(p, j["prompt"]))


def run(j, lease):
    i, folder = j["id"], store.root() / j["id"]
    folder.mkdir(exist_ok=True)
    p = folder / "repo"
    if not j.get("base"):
        with store.action(i, "repository", "Clone local", j["branch"]) as out:
            scm.clone(j, {}, p)
            out["proof"] = j["base"]
        store.save(j, lease)
        snapshot(j, p)
    lease.check()
    if j.get("ask"):
        j["answer"] = (
            "Fichiers du dépôt local · "
            + ", ".join(checks.files(p, j["prompt"]))
            + ". Le mode démo ne dispose pas de modèle IA."
        )
        return "answered"
    if not j.get("patched"):
        with store.action(i, "edit", "Modification locale") as out:
            if j.get("rollback"):
                prev = store.get(j["rollback"])
                if prev["owner"] != j["owner"]:
                    raise ValueError("Origine refusée")
                scm.git(p, "fetch", "origin", prev["head"])
                scm.git(p, "reset", "--hard", "FETCH_HEAD")
                j["base"] = prev["sha"]
                scm.git(p, "revert", "--no-commit", prev["sha"])
            else:
                m = re.fullmatch(
                    r"(?i)remplace (.+?) par (.+?)(?: dans index.html)?",
                    j["prompt"].strip(),
                )
                if not m:
                    raise ValueError(
                        "Démo sans IA : utilisez « Remplace Bonjour par Salut »"
                    )
                edit = {"path": "index.html", "old": m[1], "new": html.escape(m[2])}
                checks.patch(p, [edit])
            out["files"] = ["index.html"]
        j["patched"] = True
        store.save(j, lease)
    lease.check()
    with store.action(i, "security", "Contrôle du diff") as out:
        checks.review(p, j)
        out["proof"] = j["tree"]
    rows = j["diff"].splitlines()
    j["files"] = [
        {
            "path": "index.html",
            "status": "modified",
            "additions": sum(r[:1] == "+" and r[:3] != "+++" for r in rows),
            "deletions": sum(r[:1] == "-" and r[:3] != "---" for r in rows),
        }
    ]
    snapshot(j, p)
    page = (p / "index.html").read_text()[:40000]
    if not gateway.SECRET.search(page):
        j["preview"] = page
    with store.action(i, "test", "Structure HTML"):
        checks.checks(j, p)
    j["tests"] = {"status": "passed", "detail": "Structure HTML vérifiée"}
    lease.check()
    with store.action(i, "git", "Commit et push local") as out:
        state = scm.publish(j, {}, p)
        out["proof"] = j["sha"]
    return state
