import json
import os
import time
from contextlib import asynccontextmanager

import httpx
from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from . import checks, gateway, scm, store


@asynccontextmanager
async def lifespan(app):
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
    r = httpx.get(
        os.environ["SUPABASE_URL"] + "/auth/v1/user",
        headers={
            "apikey": os.environ["SUPABASE_ANON_KEY"],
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
    return {
        "demo": store.demo(),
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
        "projects": {
            k: {
                "branches": v["branches"],
                "models": ["Git local"]
                if store.demo()
                else [n for n in gateway.registry() if gateway.allowed(v, n)],
                "merge": bool(v.get("merge")),
                "auto": v.get("merge") is True and v.get("auto_merge") is True,
            }
            for k, v in projects.items()
        },
        "history": [j for j in store.history(user) if j["repo"] in projects],
    }


class Mission(BaseModel):
    repo: str
    branch: str
    prompt: str = Field(min_length=3, max_length=5000)
    attachment: str = Field(default="", max_length=12000)
    model: str


@app.post("/jobs")
def create(m: Mission, user=Depends(auth)):
    cfg = store.projects(user).get(m.repo)
    if (
        not cfg
        or m.branch not in cfg["branches"]
        or (not store.demo() and not gateway.allowed(cfg, m.model))
    ):
        raise HTTPException(403, "Accès refusé")
    if gateway.SECRET.search(m.prompt + m.attachment):
        raise HTTPException(422, "Secret potentiel détecté")
    return enqueue(m.model_dump(), user)


def enqueue(data, user):
    if not store.demo():
        r = store.queue()
        key = f"kodo:quota:{user}:{int(time.time() / 3600)}"
        count = r.incr(key)
        r.expire(key, 3700)
        if count > 30:
            raise HTTPException(429, "Quota horaire atteint")
    return {"id": store.create(user, data)}


@app.get("/jobs/{i}")
def info(j=Depends(owned)):
    return dict(j, events=store.events(j["id"]))


@app.get("/jobs/{i}/events")
def stream(j=Depends(owned)):
    def generate():
        last = None
        for _ in range(900):
            data = json.dumps(info(store.get(j["id"])))
            if data != last:
                yield "data: " + data + "\n\n"
            elif _ % 15 == 0:
                yield ": ping\n\n"
            last = data
            if json.loads(data)["state"] not in (
                *store.READY,
                "running",
                "publishing",
                "merging",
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
    p = store.root() / j["id"] / "repo"
    if not (p / ".git").exists():
        return {}
    data = checks.files(p, q)
    if path:
        return {"content": data.get(path, "")}
    if semantic and q and os.getenv("EMBED_MODEL") and not store.demo():
        return {"files": checks.semantic(data, q)}
    return {"files": [k for k, s in data.items() if q.lower() in (k + " " + s).lower()]}


@app.post("/jobs/{i}/{action}")
def act(action: str, j=Depends(owned)):
    s = j["state"]
    cfg = store.projects(j["owner"])[j["repo"]]
    if action == "deployment" and s in ("pr_open", "merged"):
        return {"status": scm.deployment(j, cfg)}
    if action in ("retry", "rollback"):
        if (
            action == "rollback"
            and s not in ("merged", "pushed")
            or action == "retry"
            and s not in ("failed", "stopped", "interrupted")
        ):
            raise HTTPException(409)
        data = {k: j[k] for k in ("repo", "branch", "prompt", "attachment", "model")}
        if action == "rollback":
            data.update(rollback=j["id"], prompt="Annuler " + j["sha"][:8])
        elif j.get("rollback"):
            data.update(rollback=j["rollback"])
        return create_again(data, j["owner"])
    if (
        action == "approve_auto"
        and cfg.get("auto_merge") is True
        and cfg.get("merge") is True
    ):
        j["auto_merge"] = True
        action = "approve"
    transition = {
        ("review", "approve"): "approved",
        ("pr_open", "merge"): "merge_requested",
        ("queued", "stop"): "stopped",
        ("running", "stop"): "stopped",
        ("review", "stop"): "stopped",
    }
    state = transition.get((s, action))
    if (
        not state
        or action == "merge"
        and not cfg.get("merge")
        or not store.change(j, state)
    ):
        raise HTTPException(409, "Transition refusée")
    return {"id": j["id"]}


def create_again(data, user):
    m = Mission(**data)
    if "rollback" not in data:
        return create(m, user)
    return enqueue(data, user)
