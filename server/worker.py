import html
import re
import time
import threading

from . import checks, gateway, hub, scm, store, team


class Pause(InterruptedError):
    pass


def snapshot(j, p):
    # Shared read-only projection for a stateless API. Never copy .git or arbitrary files.
    data = {}
    remaining = 1000000
    for name, body in checks.files(p, j["prompt"]).items():
        size = len(body.encode())
        if size <= remaining:
            data[name] = body
            remaining -= size
    store.save_setting(j["owner"], "snapshot/" + j["id"], data)


def task(j, cfg):
    i = j["id"]
    folder = store.root() / i
    folder.mkdir(exist_ok=True)
    p = folder / "repo"

    def log(s):
        return store.event(i, s)

    deadline = time.monotonic() + min(900, cfg.get("seconds", 600))

    def guard():
        state = store.get(i)["state"]
        if state == "pausing":
            raise Pause()
        if state != j["state"]:
            raise InterruptedError()
        if time.monotonic() >= deadline:
            raise TimeoutError()

    if j["state"] == "merging":
        try:
            with store.action(i, "api", "Fusion GitHub") as out:
                scm.merge(j, cfg)
                out["proof"] = j["merged_sha"]
        except Exception as e:
            log("Fusion non confirmée · " + type(e).__name__)
            return "pr_open"
        if cfg.get("deployments"):
            try:
                with store.action(i, "api", "GitHub Deployments") as out:
                    out["proof"] = scm.deployment(j, cfg)
                    j["deployment"] = out["proof"]
            except Exception:
                log("Déploiement non vérifié")
        return "merged"
    if j["state"] == "publishing" and not (p / ".git").exists():
        # A fresh Actions runner must reconstruct exactly the approved tree.
        with store.action(i, "git", "Restauration du diff approuvé"):
            checkout = dict(j)
            scm.clone(checkout, cfg, p)
            if checkout["base"] != j["base"] or checkout["head"] != j["head"]:
                raise ValueError(
                    "Branche modifiée depuis la revue · nouvelle mission nécessaire"
                )
            patch = folder / "approved.diff"
            patch.write_text(j["diff"])
            scm.git(p, "apply", "--index", "--", str(patch))
    if j["state"] == "publishing":
        with store.action(i, "git", "DevOps · publication GitHub") as out:
            status = scm.publish(j, cfg, p)
            out["proof"] = j["sha"]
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
    if not j.get("base"):
        with store.action(
            i, "repository", "Explorer · " + j["repo"], j["branch"]
        ) as out:
            scm.clone(j, cfg, p)
            out["proof"] = j["base"]
        snapshot(j, p)
    guard()
    if j.get("services") and not j.get("facts"):
        j["facts"] = hub.context(j, cfg)
    if j.get("ask"):
        with store.action(i, "agent", "Lecture du dépôt") as out:
            files = checks.files(p, j["prompt"])
            if store.demo():
                j["answer"] = (
                    "Fichiers du dépôt local · "
                    + ", ".join(files)
                    + ". Le mode démo ne dispose pas de modèle IA."
                )
            else:
                j["answer"] = gateway.clean(
                    gateway.generate(j, cfg, files, "", "Assistant")["answer"]
                )[:5000]
            out["proof"] = str(len(files)) + " fichiers indexés"
        guard()
        return "answered"
    rollback = j.get("rollback")
    if rollback and not j.get("patched"):
        prev = store.get(rollback)
        if prev["owner"] != j["owner"] or prev["repo"] != j["repo"]:
            raise ValueError("Origine refusée")
        if store.demo():
            scm.git(p, "fetch", "origin", prev["head"])
            scm.git(p, "reset", "--hard", "FETCH_HEAD")
            j["base"] = prev["sha"]
        scm.git(p, "revert", "--no-commit", prev.get("merged_sha", prev["sha"]))
    errors = j.get("diagnostic", "")
    for attempt in range(j.get("attempt", 1), 2 if store.demo() or rollback else 4):
        guard()
        j["attempt"] = attempt
        try:
            if attempt > 1:
                store.trace(
                    i,
                    "agent",
                    "Correction " + str(attempt),
                    "retrying",
                    "retry-" + str(attempt),
                )
            if not rollback and not j.get("patched"):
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
                    with store.action(i, "agent", "Indexation du code") as out:
                        context = checks.files(p, j["prompt"])
                        out["proof"] = str(len(context)) + " fichiers"
                    plan = team.implement(j, cfg, context, errors, guard)
                log("Plan de modification reçu")
                guard()
                with store.action(i, "agent", "Developer · modification") as out:
                    checks.patch(p, plan["edits"])
                    out["proof"] = str(len(plan["edits"])) + " modifications"
            j["patched"] = True
            guard()
            log("Security Engineer · vérification du diff")
            with store.action(i, "security", "Security Engineer · diff") as out:
                checks.review(p, j)
                out["proof"] = j["tree"]
            snapshot(j, p)
            for name in scm.git(p, "diff", "--cached", "--name-only", "-z").split("\0")[
                :-1
            ]:
                store.trace(i, "file", name, "completed")
            if (p / "index.html").is_file() and not (p / "index.html").is_symlink():
                body = (p / "index.html").read_text()[:40000]
                if not gateway.SECRET.search(body):
                    j["preview"] = body
            with store.action(
                i, "test", "QA · structure HTML" if store.demo() else "QA · Docker"
            ):
                checks.checks(j, cfg, p, guard)
            guard()
            if not store.demo() and not rollback:
                changed = scm.git(p, "diff", "--cached", "--name-only").splitlines()
                team.verify(j, cfg, {k: (p / k).read_text() for k in changed})
                guard()
            log("DevOps · contrôles terminés")
            if store.demo():
                with store.action(i, "git", "DevOps · push local") as out:
                    result = scm.publish(j, cfg, p)
                    out["proof"] = j["sha"]
                    return result
            return "review"
        except (ValueError, KeyError) as e:
            errors = str(e)[:1400]
            if gateway.SECRET.search(errors):
                errors = "Résultat masqué"
            j.update(patched=False, diagnostic=errors)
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
        {
            "resuming": "running",
            "queued": "running",
            "approved": "publishing",
            "merge_requested": "merging",
        }[j["state"]],
    ):
        return
    try:
        cfg = store.projects(j["owner"])[j["repo"]]
        if j["branch"] not in cfg["branches"]:
            raise ValueError("Branche interdite")
        status = task(j, cfg)
    except Pause:
        j["state"] = "pausing"
        store.change(j, "paused")
        return
    except Exception as e:
        store.event(
            i,
            str(e)
            if type(e) in (ValueError, RuntimeError)
            and not gateway.SECRET.search(str(e))
            else type(e).__name__,
        )
        status = "failed"
    if not store.change(j, status) and store.get(i)["state"] == "pausing":
        j["state"] = "pausing"
        store.change(j, status)


def drain(idle=25):
    """Run every ready mission, then exit after `idle` quiet seconds (GitHub Actions)."""
    last = time.time()
    while time.time() - last < idle:
        store.beat()
        job = store.next_job()
        if job:
            stop = threading.Event()
            def keep_alive():
                while not stop.wait(10):
                    try:
                        store.beat()
                    except Exception:
                        pass
            thread = threading.Thread(target=keep_alive, daemon=True)
            thread.start()
            try:
                run(job)
            finally:
                stop.set()
                thread.join(timeout=1)
            last = time.time()
        else:
            time.sleep(1)


if __name__ == "__main__":
    import sys

    store.init()
    if "--drain" in sys.argv:
        drain()
        sys.exit(0)
    def heartbeat():
        while True:
            try:
                store.beat(persistent=True)
            except Exception:
                import logging
                logging.exception('Worker heartbeat failed')
            time.sleep(15)

    store.beat(persistent=True)
    threading.Thread(target=heartbeat, daemon=True).start()
    while True:
        job = store.next_job()
        if job:
            run(job)
        else:
            time.sleep(0.4)
