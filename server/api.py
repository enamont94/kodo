import asyncio
import hashlib
import hmac
import json
import logging
import os
import threading
import time
from contextlib import asynccontextmanager

import httpx
import psycopg
import redis
from fastapi import (
    BackgroundTasks,
    Body,
    Depends,
    FastAPI,
    Header,
    HTTPException,
    Request,
)
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field
from starlette.background import BackgroundTask
from starlette.concurrency import run_in_threadpool

from . import broker, gateway, hub, mobile, scm, status, store, worker, workspace


@asynccontextmanager
async def lifespan(app):
    if store.demo() or os.getenv("DATABASE_URL"):
        store.init()
    yield


app = FastAPI(lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[os.getenv("WEB_ORIGIN", "http://localhost:3000")],
    allow_methods=["GET", "POST"],
    allow_headers=["authorization", "content-type"],
)


@app.exception_handler(httpx.HTTPStatusError)
def upstream(_, e):
    return JSONResponse({"detail": scm.explain(e)}, 502)


@app.exception_handler(httpx.TransportError)
def unreachable(_, e):
    return JSONResponse({"detail": "Service distant injoignable"}, 502)


@app.exception_handler(redis.RedisError)
@app.exception_handler(psycopg.OperationalError)
def outage(_, e):
    logging.warning("Outage: %s", type(e).__name__)
    return JSONResponse(
        {"detail": "Service momentanément indisponible. Réessayez."}, 503
    )


def launch(i=None):
    """Make sure something runs the ready missions. Returns a joinable thread or None.

    A Docker worker takes precedence, then GitHub Actions for work that may run
    commands. The API process does the rest itself, in slices bounded by the function
    limit; the thread is joined after the response, so closing the browser does not
    stop it.
    """
    if store.demo() or store.persistent():
        return None
    if i and store.elsewhere(store.get(i)) and store.dispatch(i):
        return None
    seconds = int(os.getenv("KODO_SLICE", "280"))
    if not store.queue().set("kodo:drive:" + (i or "all"), 1, nx=True, ex=10):
        return None

    def work():
        if not i and store.actions_enabled():
            # A resumed or interrupted mission needs a new Actions run.
            lost = next(
                (x for x in store.ready() if store.elsewhere(store.get(x))), None
            )
            if lost:
                store.dispatch(lost)
        worker.pump(slice_seconds=seconds)
        if worker.mine():
            poke()

    t = threading.Thread(target=work, daemon=True)
    t.start()
    return t


def poke():
    """Continue in a fresh function invocation when the time slice is over."""
    host = os.getenv(
        "VERCEL_PROJECT_PRODUCTION_URL"
        if os.getenv("VERCEL_ENV") == "production"
        else "VERCEL_URL"
    )
    if host:
        headers = {"Authorization": "Bearer " + store.internal_key()}
        bypass = os.getenv("VERCEL_AUTOMATION_BYPASS_SECRET")
        if bypass:  # deployments behind Vercel Authentication
            headers["x-vercel-protection-bypass"] = bypass
        try:
            httpx.post(
                f"https://{host}/api/tick",
                headers=headers,
                timeout=15,
            )
        except httpx.HTTPError:
            pass  # the next visit or the scheduled tick resumes the mission


def background(tasks, i=None):
    t = launch(i)
    if t:
        tasks.add_task(t.join)


def auth(authorization: str = Header("")):
    if store.demo():
        return "demo"
    if not authorization.startswith("Bearer "):
        raise HTTPException(401, "Connexion requise")
    url, key = status.supabase()
    if (
        not url
        or not key
        or not store.config("PROJECTS")
        or not all(os.getenv(k) for k in ("DATABASE_URL", "REDIS_URL"))
    ):
        raise HTTPException(503, "Serveur à configurer · Supabase, Redis et projets")
    try:
        r = httpx.get(
            url + "/auth/v1/user",
            headers={"apikey": key, "Authorization": authorization},
            timeout=8,
        )
    except httpx.TransportError:
        raise HTTPException(503, "Supabase Auth injoignable") from None
    if r.status_code in (401, 403):
        raise HTTPException(401, "Session expirée")
    if r.status_code != 200:
        raise HTTPException(503, "Supabase Auth indisponible")
    return r.json()["id"]


def project(user, repo):
    cfg = store.projects(user).get(repo)
    if not cfg:
        raise HTTPException(403, "Accès refusé")
    return cfg


def owned(i, user=Depends(auth)):
    j = store.get(i)
    if not j or j["owner"] != user or j["repo"] not in store.projects(user):
        raise HTTPException(404, "Mission introuvable")
    return j


@app.get("/studio")
def studio(tasks: BackgroundTasks, user=Depends(auth)):
    projects = store.projects(user)
    demo = store.demo()
    runtime = store.runtime()
    shared = store.settings(user, "share/")  # one query, not one per repository
    if not demo and store.queue().set("kodo:visit", 1, nx=True, ex=20):
        background(tasks)
    return {
        "demo": demo,
        "push": "" if demo else mobile.public_key(),
        "subscribed": bool(store.setting(user, "push")),
        "semantic": False,
        "remaining": None
        if demo
        else max(0, HOURLY - int(store.queue().get(hourly(user)) or 0)),
        "quota": None if demo else gateway.usage(),
        "runtime": runtime,
        "free": True,
        "github_app": (
            f"https://github.com/apps/{os.environ['GITHUB_APP_SLUG']}/installations/new"
            if os.getenv("GITHUB_APP_SLUG") and not demo
            else ""
        ),
        "projects": {
            k: {
                "branches": v["branches"],
                "shared": demo or bool(shared.get("share/" + k, v.get("share_source"))),
                "can_run": runtime["executes"],
                "connections": hub.listing(user, k),
                "context": v.get("context", {}),
                "models": ["Git local" if demo else "Gemini Flash"],
                "merge": v.get("merge") is True,
                "auto": v.get("merge") is True and v.get("auto_merge") is True,
            }
            for k, v in projects.items()
        },
        "history": [j for j in store.history(user) if j["repo"] in projects],
    }


@app.get("/integrations")
def integrations(user=Depends(auth)):
    return {"items": status.integrations(user)}


class Consent(BaseModel):
    repo: str
    share: bool


@app.post("/consent")
def consent(c: Consent, user=Depends(auth)):
    project(user, c.repo)
    store.save_setting(user, "share/" + c.repo, c.share)
    return {"ok": True}


def browsable(repo, user=Depends(auth)):
    if store.demo():
        raise HTTPException(409, "Lancez une mission pour parcourir le dépôt de démo")
    return project(user, repo)


def allowed_branch(cfg, branch):
    if branch not in cfg["branches"] and not (
        cfg.get("any_branch") and scm.valid_branch(branch)
    ):
        raise HTTPException(403, "Branche refusée")


@app.get("/repos/branches")
def repo_branches(repo: str, cfg=Depends(browsable)):
    if not cfg.get("any_branch"):
        return {"branches": cfg["branches"]}
    names = [b for b in scm.branches(repo, cfg) if scm.valid_branch(b)]
    first = [b for b in cfg["branches"] if b in names]
    return {"branches": first + [b for b in names if b not in first]}


@app.get("/repos/tree")
def repo_tree(repo: str, branch: str, cfg=Depends(browsable)):
    allowed_branch(cfg, branch)
    files, truncated = scm.tree(repo, cfg, branch)
    return {"files": files, "truncated": truncated}


@app.get("/repos/file")
def repo_file(repo: str, branch: str, path: str, cfg=Depends(browsable)):
    allowed_branch(cfg, branch)
    return {"content": readable(repo, cfg, branch, path)}


def readable(repo, cfg, ref, path):
    try:
        body = scm.content(repo, cfg, ref, workspace.check(path))
    except ValueError as e:
        raise HTTPException(422, str(e)) from None
    if body is None:
        raise HTTPException(404, "Fichier introuvable")
    return gateway.redact(body)


HOURLY = 30


def hourly(user):
    return f"kodo:quota:{user}:{int(time.time() / 3600)}"


class Mission(BaseModel):
    repo: str
    branch: str
    prompt: str = Field(min_length=3, max_length=5000)
    attachment: str = Field(default="", max_length=12000)
    model: str = ""
    parent: str = ""
    ask: bool = False
    services: list[str] = Field(default_factory=list, max_length=10)


def refuse_secrets(text, extra=""):
    if gateway.SECRET.search(text + "\n" + extra) or gateway.MASK in (
        gateway.redact(text)
    ):
        raise HTTPException(422, "Secret potentiel détecté. Retirez-le de la demande.")


def said(j):
    """The request, with what the user added while the mission was running."""
    return "\n\n".join([j["prompt"], *(m[1] for m in store.messages(j["id"]))])


def consented(user, repo, cfg):
    """412 makes the interface ask, then send the same request again."""
    if not store.shared(user, repo, cfg):
        raise HTTPException(412, "Autorisez d’abord Gemini à lire ce dépôt.")


@app.post("/jobs")
def create(m: Mission, tasks: BackgroundTasks, user=Depends(auth)):
    cfg = project(user, m.repo)
    allowed_branch(cfg, m.branch)
    refuse_secrets(m.prompt, m.attachment)
    if any(n not in cfg.get("connections", {}) for n in m.services):
        raise HTTPException(403, "Service interdit")
    consented(user, m.repo, cfg)
    data = m.model_dump(exclude={"model"})
    prev = None
    if m.parent:
        prev = owned(m.parent, user)
        if prev["repo"] != m.repo or prev["branch"] != m.branch:
            raise HTTPException(409, "Projet différent")
        data["thread"] = (
            prev.get("thread", [])
            + [
                {
                    "prompt": said(prev),
                    "answer": prev.get("answer") or prev.get("error") or prev["state"],
                    "sha": prev.get("sha"),
                }
            ]
        )[-6:]
        if not store.demo():
            source = continue_from(prev, data, draft=prev["state"] != "stopped")
            # Its draft now lives in the follow-up. A question leaves it as it is.
            prev = None if m.ask else source
    return enqueue(data, user, tasks, prev)


def continue_from(prev, data, draft=True):
    """Continue the latest draft or open pull request of this thread.

    Questions and failed attempts in between do not lose it. Returns the mission
    whose draft is taken over."""
    first, rejected = prev, False
    for _ in range(30):
        published = prev["state"] in ("merged", "publishing", "merging")
        if published or prev["owner"] != first["owner"] or prev["repo"] != data["repo"]:
            return None
        if not prev.get("ask"):
            # A rejected draft, and those it was built on, never come back.
            rejected = rejected or bool(prev.get("rejected"))
            changes = (
                not rejected
                and draft
                and (
                    (store.checkpoint(prev["id"]) or {}).get("changes")
                    or prev.get("seed")
                )
            )
            mine = prev.get("sha")  # it published: its pull request holds the draft
            if changes and prev.get("base") and prev["state"] != "pr_open":
                data.update({k: prev[k] for k in ("base", "origin") if k in prev}, seed=changes)  # fmt: skip
                if prev.get("pr") and not mine:
                    data.update({k: prev[k] for k in ("head", "pr", "url") if k in prev})  # fmt: skip
                return prev
            if prev.get("pr") and not (mine and prev["state"] == "closed"):
                origin = prev.get("pr_origin") or prev.get("origin") or prev.get("base")
                data.update(pr=prev["pr"], url=prev.get("url"), pr_origin=origin)
                return None
        draft = True
        prev = store.get(prev["parent"]) if prev.get("parent") else None
        if not prev:
            return None
    return None


def enqueue(data, user, tasks, prev=None, again=""):
    if not store.demo():
        r = store.queue()
        same = (
            "kodo:same:"
            + hashlib.sha256(
                (user + again + json.dumps(data, sort_keys=True)).encode()
            ).hexdigest()
        )
        # A double tap or a network retry must not start the same mission twice.
        if not r.set(same, "", nx=True, ex=15):
            for _ in range(20):
                if r.get(same):
                    return {"id": r.get(same)}
                time.sleep(0.1)
            raise HTTPException(409, "Mission déjà en cours de création")
        count = r.incr(hourly(user))
        r.expire(hourly(user), 3700)
        if count > HOURLY:
            r.delete(same)
            raise HTTPException(429, "Quota horaire atteint")
    i = store.create(user, data)
    if not store.demo():
        r.set(same, i, ex=15)
        if prev and prev["state"] == "review" and data.get("seed"):
            store.change(prev, "closed")
        background(tasks, i)
    return {"id": i}


PUBLIC = (
    "id", "repo", "branch", "prompt", "state", "phase", "wait_reason", "resume_at",
    "answer", "plan", "diff", "files", "tests", "url", "pr", "sha", "merged_sha", "head",
    "base", "provider", "tokens", "calls", "attempt", "pr_status", "thread", "rollback",
    "error", "preview", "ask", "parent", "conflict",
)  # fmt: skip


def public(j):
    logs, steps = store.timeline(j["id"])
    out = {k: j[k] for k in PUBLIC if k in j}
    if j["state"] == "running" and not out.get("answer"):
        text = store.streaming(j["id"])
        if text:
            out["answer"] = text
    run = next((s.get("run") for s in steps if s["id"] == "dispatch"), None)
    if run and os.getenv("KODO_RUNNER_REPO"):
        out["workflow"] = (
            f"https://github.com/{os.environ['KODO_RUNNER_REPO']}/actions/runs/{int(run)}"
        )
    return dict(out, events=logs, steps=steps)


@app.get("/jobs/{i}")
def info(tasks: BackgroundTasks, j=Depends(owned)):
    if waiting(j):
        background(tasks, j["id"])
    return public(j)


def waiting(j):
    return j["state"] in (*store.READY, *store.BUSY) and j["id"] in store.ready()


@app.get("/jobs/{i}/events")
def stream(j=Depends(owned)):
    t = launch(j["id"]) if waiting(j) else None

    async def generate():
        # Waiting must not hold one of the server's threads for every open page.
        seen = last = None
        for n in range(50):
            mark = await run_in_threadpool(store.version, j["id"])
            if mark != seen:
                seen = mark
                now = await run_in_threadpool(store.get, j["id"])
                data = json.dumps(await run_in_threadpool(public, now))
                if data != last:
                    yield "data: " + data + "\n\n"
                last = data
                if now["state"] not in (*store.READY, *store.BUSY, "pausing"):
                    break
            elif n % 15 == 0:
                yield ": ping\n\n"
            await asyncio.sleep(0.8)

    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        background=BackgroundTask(t.join) if t else None,
    )


@app.get("/jobs/{i}/files")
def explore(q: str = "", path: str = "", j=Depends(owned)):
    if store.demo():
        data = store.setting(j["owner"], "snapshot/" + j["id"], {})
        if path:
            return {"content": data.get(path, "")}
        return {
            "files": [k for k, s in data.items() if q.lower() in (k + " " + s).lower()]
        }
    cfg = project(j["owner"], j["repo"])
    changes = (store.checkpoint(j["id"]) or {}).get("changes", {})
    if path:
        if path in changes:
            return {"content": gateway.redact(changes[path] or "")}
        return {"content": readable(j["repo"], cfg, j.get("base") or j["branch"], path)}
    files, _ = scm.tree(j["repo"], cfg, j.get("base") or j["branch"])
    names = (set(files) | set(changes)) - {k for k, v in changes.items() if v is None}
    return {"files": sorted(f for f in names if q.lower() in f.lower())}


TRANSITIONS = {
    ("review", "approve"): "approved",
    ("queued", "pause"): "paused",
    ("running", "pause"): "pausing",
    ("paused", "resume"): "resuming",
    ("pr_open", "merge"): "merge_requested",
    **{
        (s, "stop"): "stopped"
        for s in ("queued", "resuming", "running", "pausing", "paused", "review")
    },
}


class Message(BaseModel):
    text: str = Field(min_length=1, max_length=5000)


STEERABLE = ("queued", "resuming", "running")


@app.post("/jobs/{i}/message")
def steer(m: Message, tasks: BackgroundTasks, j=Depends(owned)):
    """Write to the agent while it works: it reads the message before its next turn."""
    if store.demo() or j["state"] not in STEERABLE or j.get("rollback"):
        raise HTTPException(409, "La mission est terminée")
    refuse_secrets(m.text)
    if len(store.unheard(j)) >= 10:
        raise HTTPException(429, "Trop de messages en attente")
    key = store.trace(j["id"], "message", m.text.strip(), "queued")
    now = store.get(j["id"])
    if now["state"] in ("answered", "review"):
        # It finished in between. Whichever of the worker and this request comes
        # first puts the mission back to work.
        store.change(now, "queued")
        now = store.get(j["id"])
    if now["state"] not in (*STEERABLE, "pausing", "paused"):
        store.trace(j["id"], "message", m.text.strip(), "cancelled", key)
        raise HTTPException(409, "La mission vient de se terminer")
    if now["state"] == "queued":
        background(tasks, j["id"])
    return {"id": j["id"]}


@app.post("/jobs/{i}/{action}")
def act(action: str, tasks: BackgroundTasks, j=Depends(owned)):
    s = j["state"]
    cfg = project(j["owner"], j["repo"])
    if action in ("retry", "resume", "rebase") and not j.get("rollback"):
        consented(j["owner"], j["repo"], cfg)
    if action in ("refresh", "close"):
        if store.demo() or not j.get("pr") or s not in ("pr_open", "merged"):
            raise HTTPException(409, "Aucune pull request à consulter")
        if action == "close":
            if s != "pr_open":
                raise HTTPException(409, "La pull request est déjà fusionnée")
            with store.action(j["id"], "api", "Fermeture de la PR"):
                scm.close(j, cfg)
        with store.action(j["id"], "api", "État de la PR") as out:
            state = scm.refresh(j, cfg)
            out["output"] = json.dumps(j["pr_status"], ensure_ascii=False)
        if not store.change(j, state) if state != s else not store.put(j):
            raise HTTPException(409, "Mission modifiée entre-temps")
        return {"id": j["id"]}
    if action == "retry":
        if s not in ("failed", "stopped", "interrupted", "closed"):
            raise HTTPException(409, "Cette mission ne peut pas être relancée")
        keep = ("repo", "branch", "prompt", "attachment", "ask", "services", "thread", "parent", "rollback")  # fmt: skip
        data = {k: j[k] for k in keep if k in j}
        data["prompt"] = said(j)
        if not store.demo() and not j.get("rollback"):
            # Unfinished edits are kept; a draft the user rejected starts over.
            continue_from(j, data, draft=s in ("failed", "interrupted"))
        return enqueue(data, j["owner"], tasks, again=j["id"])
    if action == "rollback":
        if s != ("pushed" if store.demo() else "merged") or not j.get("files"):
            raise HTTPException(409, "Seule une mission fusionnée peut être annulée")
        data = {
            "repo": j["repo"],
            "branch": j["branch"],
            "prompt": "Annuler « " + j["prompt"][:200] + " »",
            "rollback": j["id"],
        }
        return enqueue(data, j["owner"], tasks)
    if action == "stop" and s == "review":
        j["rejected"] = True
    if action == "rebase":
        if s != "review" or not j.get("conflict"):
            raise HTTPException(409, "Aucun conflit à résoudre")
        j["rebase"] = True
        for k in ("error", "conflict", "approved"):
            j.pop(k, None)
        if not store.change(j, "queued"):
            raise HTTPException(409, "La mission vient de changer d’état. Réessayez.")
        background(tasks, j["id"])
        return {"id": j["id"]}
    if action == "approve":
        j.pop("auto_merge", None)
    if action == "approve_auto" and cfg.get("auto_merge") and cfg.get("merge") is True:
        j["auto_merge"], action = True, "approve"
    state = TRANSITIONS.get((s, action))
    if not state or (action == "merge" and cfg.get("merge") is not True):
        raise HTTPException(409, "Action impossible dans l’état actuel")
    if s == "paused":
        for k in ("wait_reason", "resume_at"):
            j.pop(k, None)
    # While a worker holds the mission only the state is written.
    if not store.change(j, state, data=s in ("review", "paused")):
        raise HTTPException(409, "La mission vient de changer d’état. Réessayez.")
    if state in store.READY:
        background(tasks, j["id"])
    return {"id": j["id"]}


@app.post("/tick")
@app.get("/cron")
def tick(tasks: BackgroundTasks, authorization: str = Header("")):
    """Continue waiting missions: self-call at the end of a slice, or scheduled."""
    keys = [os.getenv("CRON_SECRET", "")]
    if os.getenv("DATABASE_URL"):
        keys.append(store.internal_key())
    given = authorization.removeprefix("Bearer ").encode()
    if not any(k and hmac.compare_digest(k.encode(), given) for k in keys):
        raise HTTPException(401)
    scheduled = hmac.compare_digest(keys[0].encode(), given) and bool(keys[0])
    logging.info("Wake-up: %s", "schedule" if scheduled else "slice")
    background(tasks)
    return {"ok": True}


def runner(authorization: str = Header("")):
    """Only a run of the worker workflow, proven by GitHub's signature."""
    if not store.actions_enabled():
        raise HTTPException(404)
    try:
        broker.verify(authorization)
    except broker.Refused:
        raise HTTPException(401) from None


class Grant(BaseModel):
    installation: int
    permissions: dict[str, str]
    repositories: list[str] | None = Field(default=None, max_length=1)


@app.post("/worker/session", dependencies=[Depends(runner)])
def worker_session():
    logging.info("Worker session opened")
    return broker.session()


@app.post("/worker/token", dependencies=[Depends(runner)])
def worker_token(g: Grant):
    try:
        return {"token": broker.grant(g.installation, g.permissions, g.repositories)}
    except broker.Refused:
        raise HTTPException(403) from None


@app.post("/push")
def subscription(payload: dict, user=Depends(auth)):
    return mobile.subscribe(user, payload)


@app.post("/capture")
def capture(
    raw: bytes = Body(media_type="application/octet-stream"), user=Depends(auth)
):
    return mobile.screenshot(raw)


class Connection(BaseModel):
    repo: str
    name: str
    url: str
    token: str = Field(default="", max_length=4096)
    disconnect: bool = False


@app.post("/connections")
def connection(c: Connection, user=Depends(auth)):
    return hub.connect(user, **c.model_dump())


@app.post("/hooks/{name}")
async def hook(
    name: str,
    request: Request,
    x_kodo_time: str = Header(""),
    x_kodo_signature: str = Header(""),
):
    body = await request.body()
    if len(body) > 4096:
        raise HTTPException(413)
    return hub.webhook(name, x_kodo_time, x_kodo_signature, body)


@app.get("/status")
def connection_status():
    return status.report()


@app.get("/health")
def health():
    return {"service": "app", "ok": True}
