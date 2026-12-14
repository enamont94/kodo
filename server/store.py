import contextlib
import json
import os
import sqlite3
import time
from pathlib import Path
from uuid import uuid4


def root():
    d = Path(os.getenv("KODO_HOME", ".kodo")).resolve()
    d.mkdir(exist_ok=True, mode=0o700, parents=True)
    return d


def demo():
    return os.getenv("KODO_DEMO") == "1"


def projects(user):
    if demo():
        return {"local/bonjour": {"branches": ["main"], "local": True}}
    return {
        k: v
        for k, v in json.loads(os.environ["PROJECTS"]).items()
        if user in v["users"]
    }


@contextlib.contextmanager
def db():
    if demo():
        c = sqlite3.connect(root() / "local.db", timeout=10)
    else:
        import psycopg

        c = psycopg.connect(os.environ["DATABASE_URL"], prepare_threshold=None)
    try:
        with c:
            yield lambda q, p=(): c.execute(q if demo() else q.replace("?", "%s"), p)
    finally:
        c.close()


def init():
    with db() as sql:
        if not demo():
            sql("CREATE SCHEMA IF NOT EXISTS kodo")
        for table in ["jobs", "events"]:
            name = table if demo() else "kodo." + table
            if table == "jobs":
                sql(
                    f"CREATE TABLE IF NOT EXISTS {name}(id TEXT PRIMARY KEY,owner TEXT,state TEXT,updated BIGINT,data TEXT)"
                )
            else:
                key = "INTEGER PRIMARY KEY" if demo() else "BIGSERIAL PRIMARY KEY"
                sql(
                    f"CREATE TABLE IF NOT EXISTS {name}(seq {key},job TEXT,stamp BIGINT,msg TEXT)"
                )
                sql(f"CREATE INDEX IF NOT EXISTS by_job ON {name}(job,seq)")


def query(sql, q, p=()):
    return sql(q.replace("@", "" if demo() else "kodo."), p)


def queue():
    from redis import Redis

    return Redis.from_url(
        os.environ["REDIS_URL"], decode_responses=True, socket_timeout=5
    )


def wake(i):
    if not demo():
        try:
            queue().rpush("kodo:jobs", i)
        except Exception:
            pass  # SQL is durable and polled on timeout


def event(i, msg):
    with db() as sql:
        query(
            sql,
            "INSERT INTO @events(job,stamp,msg) VALUES(?,?,?)",
            (i, int(time.time()), msg[:2000]),
        )


def events(i):
    with db() as sql:
        return query(
            sql,
            "SELECT stamp,msg FROM @events WHERE job=? ORDER BY seq DESC LIMIT 200",
            (i,),
        ).fetchall()[::-1]


def create(owner, data):
    i = uuid4().hex
    with db() as sql:
        query(
            sql,
            "INSERT INTO @jobs VALUES(?,?,?,?,?)",
            (i, owner, "queued", int(time.time()), json.dumps(data)),
        )
    event(i, "Mission créée")
    wake(i)
    return i


def get(i):
    with db() as sql:
        r = query(sql, "SELECT owner,state,data FROM @jobs WHERE id=?", (i,)).fetchone()
    if r:
        return dict(json.loads(r[2]), id=i, owner=r[0], state=r[1])


def history(owner):
    with db() as sql:
        rows = query(
            sql,
            "SELECT id,state,data FROM @jobs WHERE owner=? ORDER BY updated DESC LIMIT 50",
            (owner,),
        ).fetchall()
    return [
        dict(
            id=i,
            state=s,
            **{
                k: v
                for k, v in json.loads(d).items()
                if k in ["repo", "branch", "prompt"]
            },
        )
        for i, s, d in rows
    ]


def change(j, state):
    data = {k: v for k, v in j.items() if k not in ["state", "owner", "id", "events"]}
    with db() as sql:
        ok = query(
            sql,
            "UPDATE @jobs SET state=?,updated=?,data=? WHERE id=? AND state=?",
            (state, int(time.time()), json.dumps(data), j["id"], j["state"]),
        ).rowcount
    if ok:
        j["state"] = state
        event(j["id"], state)
        if state in READY:
            wake(j["id"])
    return bool(ok)


READY = ("queued", "approved", "merge_requested")


def next_job():
    if not demo():
        try:
            item = queue().blpop("kodo:jobs", timeout=2)
            if item:
                return item[1]
        except Exception:
            time.sleep(1)
    with db() as sql:
        query(
            sql,
            "UPDATE @jobs SET state='interrupted' WHERE state IN ('running','publishing','merging') AND updated<?",
            (int(time.time()) - 1200,),
        )
        row = query(
            sql,
            "SELECT id FROM @jobs WHERE state IN (?,?,?) ORDER BY updated LIMIT 1",
            READY,
        ).fetchone()
    if row:
        return row[0]
