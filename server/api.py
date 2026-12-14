import json
import os
import time
from contextlib import asynccontextmanager

import httpx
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
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from . import checks, gateway, hub, mobile, scm, status, store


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
    r = httpx.get(
        url + "/auth/v1/user",
        headers={
            "apikey": key,
            "Authorization": authorization,
        },
        timeout=8,
    )
    if r.status_code != 200:
        raise HTTPException(401, "Session expirée")
    return r.json()["id"]


def owned(i, user=Depends(auth)):
    j = store.get(i)
    if not j or j["owner"] != user or j["repo"] not in store.projects(user):
        raise HTTPException(404, "Mission introuvable")
    return j


@app.get("/studio")
def studio(user=Depends(auth)):
    projects = store.projects(user)
    history = [j for j in store.history(user) if j["repo"] in projects]
    return {
        "demo": store.demo(),
        "push": os.getenv("VAPID_PUBLIC", "") if not store.demo() else "",
        "subscribed": bool(store.setting(user, "push")),
        "semantic": bool(os.getenv("EMBED_MODEL") and not store.demo()),
        "remaining": None
        if store.demo()
        else max(
            0,
            30
            - int(
                store.queue().get(f"kodo:quota:{user}:{int(time.time() / 3600)}") or 0
            ),
        ),
        "free": os.getenv("FREE_ONLY") != "false",
        "github_app": (
            f"https://github.com/apps/{os.environ['GITHUB_APP_SLUG']}/installations/new"
            if os.getenv("GITHUB_APP_SLUG") and not store.demo()
            else ""
        ),
        "projects": {
            k: {
                "branches": v["branches"],
                "connections": hub.listing(user, k),
                "context": v.get("context", {}),
                "models": ["Git local"]
                if store.demo()
                else [n for n in gateway.registry() if gateway.allowed(v, n)],
                "merge": bool(v.get("merge")),
                "auto": v.get("merge") is True and v.get("auto_merge") is True,
            }
            for k, v in projects.items()
        },
        "history": history,
    }


class Mission(BaseModel):
    repo: str
    branch: str
    prompt: str = Field(min_length=3, max_length=5000)
    attachment: str = Field(default="", max_length=12000)
    model: str
    parent: str = ""
    ask: bool = False
    services: list[str] = Field(default_factory=list, max_length=10)


@app.post("/jobs")
def create(m: Mission, background: BackgroundTasks, user=Depends(auth)):
    cfg = store.projects(user).get(m.repo)
    if (
        not cfg
        or m.branch not in cfg["branches"]
        or (not store.demo() and not gateway.allowed(cfg, m.model))
    ):
        raise HTTPException(403, "Accès refusé")
    if gateway.SECRET.search(m.prompt + m.attachment):
        raise HTTPException(422, "Secret potentiel détecté")
    data = m.model_dump()
    if any(n not in cfg.get("connections", {}) for n in m.services):
        raise HTTPException(403, "Service interdit")
    if m.parent:
        prev = owned(m.parent, user)
        if prev["repo"] != m.repo or prev["branch"] != m.branch:
            raise HTTPException(409, "Projet différent")
        data["thread"] = (
            prev.get("thread", [])
            + [
                {
                    "prompt": prev["prompt"],
                    "answer": prev.get("answer", prev["state"]),
                    "sha": prev.get("sha"),
                }
            ]
        )[-6:]
    return enqueue(data, user, background)


def enqueue(data, user, background):
    if not store.demo():
        r = store.queue()
        key = f"kodo:quota:{user}:{int(time.time() / 3600)}"
        count = r.incr(key)
        r.expire(key, 3700)
        if count > 30:
            raise HTTPException(429, "Quota horaire atteint")
    if store.direct_mode() and not store.persistent():
        from . import direct

        if data.get("rollback") or data.get("services"):
            raise HTTPException(
                409, "Cette opération nécessite un worker Docker actif."
            )
        data["direct"] = True
        i = store.create(user, data, direct=True)
        background.add_task(direct.run, i)
        return {"id": i}
    return {"id": store.create(user, data)}


@app.get("/jobs/{i}")
def info(j=Depends(owned)):
    logs, steps = store.timeline(j["id"])
    if j["state"] == "analyzing" and time.time() - j["_updated"] > 150:
        j["answer"] = "Analyse interrompue. Réessayez."
        store.change(j, "failed")
        j = store.get(j["id"])
        logs, steps = store.timeline(j["id"])
    if store.monitor(j, steps):
        j = store.get(j["id"])
        logs, steps = store.timeline(j["id"])
    runner = os.getenv("KODO_RUNNER_REPO")
    if runner and not store.demo():
        run = next((s.get("run") for s in steps if s["id"] == "dispatch"), None)
        if run or j.get("worker_error"):
            j["workflow"] = f"https://github.com/{runner}/actions/" + (
                f"runs/{int(run)}" if run else "workflows/kodo-worker.yml"
            )
        j["can_inspect"] = j["state"] == "failed" and bool(j.get("worker_error"))
    return dict(
        {
            k: v
            for k, v in j.items()
            if k not in ("owner", "attachment", "facts", "_updated")
        },
        events=logs,
        steps=steps,
    )


@app.get("/jobs/{i}/events")
def stream(j=Depends(owned)):
    def generate():
        last = None
        for _ in range(65):
            data = json.dumps(info(store.get(j["id"])))
            if data != last:
                yield "data: " + data + "\n\n"
            elif _ % 15 == 0:
                yield ": ping\n\n"
            last = data
            if json.loads(data)["state"] not in (
                *store.READY,
                "analyzing",
                "running",
                "publishing",
                "merging",
                "pausing",
                "resuming",
            ):
                break
            time.sleep(0.6)

    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.get("/jobs/{i}/files")
def explore(q: str = "", path: str = "", semantic: bool = False, j=Depends(owned)):
    data = store.setting(j["owner"], "snapshot/" + j["id"], {})
    if not data and store.demo():
        p = store.root() / j["id"] / "repo"
        if (p / ".git").exists():
            data = checks.files(p, q)
    if path:
        return {"content": data.get(path, "")}
    if semantic and q and os.getenv("EMBED_MODEL") and not store.demo():
        return {"files": checks.semantic(data, q)}
    return {"files": [k for k, s in data.items() if q.lower() in (k + " " + s).lower()]}


@app.post("/jobs/{i}/{action}")
def act(action: str, background: BackgroundTasks, j=Depends(owned)):
    s = j["state"]
    cfg = store.projects(j["owner"])[j["repo"]]
    if action == "inspect":
        from . import inspection

        if (
            store.demo()
            or s != "failed"
            or not j.get("worker_error")
            or j.get("inspection")
            or j["branch"] not in cfg["branches"]
        ):
            raise HTTPException(409, "Analyse indisponible")
        if not store.queue().set("kodo:inspect:" + j["id"], 1, nx=True, ex=60):
            raise HTTPException(
                429, "Analyse déjà demandée. Réessayez dans une minute."
            )
        try:
            inspection.inspect(j, cfg)
        except httpx.HTTPError as e:
            raise HTTPException(502, "Lecture GitHub impossible · " + type(e).__name__)
        if not store.change(j, "failed"):
            raise HTTPException(409, "Mission modifiée")
        return {"id": j["id"]}
    if action == "deployment" and s in ("pr_open", "merged") and os.getenv("VERCEL"):
        return {"status": j.get("deployment", "Statut en attente du worker")}
    if action == "deployment" and s in ("pr_open", "merged"):
        with store.action(j["id"], "api", "GitHub Deployments") as out:
            out["proof"] = scm.deployment(j, cfg)
        return {"status": out["proof"]}
    if action in ("retry", "rollback"):
        if (
            action == "rollback"
            and s not in ("merged", "pushed")
            or action == "retry"
            and s not in ("failed", "stopped", "interrupted")
        ):
            raise HTTPException(409)
        data = {k: j[k] for k in ("repo", "branch", "prompt", "attachment", "model")}
        if action == "retry":
            data.update({k: j[k] for k in ("parent", "ask", "services") if k in j})
        if action == "rollback":
            data.update(rollback=j["id"], prompt="Annuler " + j["sha"][:8])
        elif j.get("rollback"):
            data.update(rollback=j["rollback"])
        return create_again(data, j["owner"], background)
    if (
        action == "approve_auto"
        and cfg.get("auto_merge") is True
        and cfg.get("merge") is True
    ):
        j["auto_merge"] = True
        action = "approve"
    transition = {
        ("review", "approve"): "approved",
        ("queued", "pause"): "paused",
        ("running", "pause"): "pausing",
        ("paused", "resume"): "resuming",
        ("paused", "stop"): "stopped",
        ("pausing", "stop"): "stopped",
        ("pr_open", "merge"): "merge_requested",
        ("analyzing", "stop"): "stopped",
        ("queued", "stop"): "stopped",
        ("running", "stop"): "stopped",
        ("review", "stop"): "stopped",
    }
    state = transition.get((s, action))
    if state in store.READY and store.direct_mode() and not store.persistent():
        raise HTTPException(
            409, "Publication ou reprise indisponible sans worker Docker."
        )
    if (
        not state
        or action == "merge"
        and not cfg.get("merge")
        or not store.change(j, state)
    ):
        raise HTTPException(409, "Transition refusée")
    return {"id": j["id"]}


def create_again(data, user, background):
    m = Mission(**data)
    if "rollback" not in data:
        return create(m, background, user)
    return enqueue(data, user, background)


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
