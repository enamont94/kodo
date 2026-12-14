import html
import re
import time

from . import checks, gateway, scm, store, team


def task(j, cfg):
    i = j["id"]
    folder = store.root() / i
    folder.mkdir(exist_ok=True)
    p = folder / "repo"

    def log(s):
        return store.event(i, s)

    deadline = time.monotonic() + min(900, cfg.get("seconds", 600))

    def guard():
        if time.monotonic() >= deadline or store.get(i)["state"] != j["state"]:
            raise TimeoutError()

    if j["state"] == "merging":
        try:
            scm.merge(j, cfg)
        except Exception as e:
            log("Fusion non confirmée · " + type(e).__name__)
            return "pr_open"
        return "merged"
    if j["state"] == "publishing":
        status = scm.publish(j, cfg, p)
        if (
            status == "pr_open"
            and cfg.get("auto_merge") is True
            and cfg.get("merge") is True
            and j.get("auto_merge") is True
        ):
            log("Fusion automatique demandée")
            return "merge_requested"
        return status
    log("Explorer · " + j["repo"] + " / " + j["branch"])
    scm.clone(j, cfg, p)
    rollback = j.get("rollback")
    if rollback:
        prev = store.get(rollback)
        if prev["owner"] != j["owner"] or prev["repo"] != j["repo"]:
            raise ValueError("Origine refusée")
        if store.demo():
            scm.git(p, "fetch", "origin", prev["head"])
            scm.git(p, "reset", "--hard", "FETCH_HEAD")
            j["base"] = prev["sha"]
        scm.git(p, "revert", "--no-commit", prev.get("merged_sha", prev["sha"]))
    errors = ""
    for attempt in range(1, 2 if store.demo() or rollback else 4):
        guard()
        j["attempt"] = attempt
        try:
            if not rollback:
                if store.demo():
                    match = re.fullmatch(
                        r"(?i)remplace (.+?) par (.+?)(?: dans index.html)?",
                        j["prompt"].strip(),
                    )
                    if not match:
                        raise ValueError("Utilisez « Remplace Bonjour par Salut »")
                    plan = {
                        "plan": "Modifier index.html puis vérifier le titre et la structure HTML.",
                        "edits": [
                            {
                                "path": "index.html",
                                "old": match[1],
                                "new": html.escape(match[2]),
                            }
                        ],
                    }
                else:
                    context = checks.files(p, j["prompt"])
                    plan = team.implement(j, cfg, context, errors, guard)
                log("Plan · " + gateway.clean(plan["plan"]))
                guard()
                checks.patch(p, plan["edits"])
            log("Security Engineer · vérification du diff")
            checks.review(p, j)
            if (p / "index.html").is_file() and not (p / "index.html").is_symlink():
                body = (p / "index.html").read_text()[:40000]
                if not gateway.SECRET.search(body):
                    j["preview"] = body
            checks.checks(j, cfg, p, guard)
            guard()
            if not store.demo() and not rollback:
                changed = scm.git(p, "diff", "--cached", "--name-only").splitlines()
                team.verify(j, cfg, {k: (p / k).read_text() for k in changed})
                guard()
            log("DevOps · contrôles terminés")
            if store.demo():
                return scm.publish(j, cfg, p)
            return "review"
        except (ValueError, KeyError) as e:
            errors = str(e)[:1400]
            if gateway.SECRET.search(errors):
                errors = "Résultat masqué"
            log(errors)
            if rollback or store.demo() or attempt == 3:
                raise
    return "failed"


def run(i):
    j = store.get(i)
    if not j or j["state"] not in store.READY:
        return
    if not store.change(
        j,
        {"queued": "running", "approved": "publishing", "merge_requested": "merging"}[
            j["state"]
        ],
    ):
        return
    try:
        cfg = store.projects(j["owner"])[j["repo"]]
        if j["branch"] not in cfg["branches"]:
            raise ValueError("Branche interdite")
        status = task(j, cfg)
    except Exception as e:
        store.event(
            i,
            str(e)
            if type(e) in (ValueError, RuntimeError)
            and not gateway.SECRET.search(str(e))
            else type(e).__name__,
        )
        status = "failed"
    store.change(j, status)


if __name__ == "__main__":
    store.init()
    while True:
        job = store.next_job()
        if job:
            run(job)
        else:
            time.sleep(0.4)
