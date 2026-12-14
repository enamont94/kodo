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
    return os.getenv("KODO_DEMO") == "1" and os.getenv("VERCEL_ENV") not in {
        "preview",
        "production",
    }


def config(name):
    """PROJECTS / MODELS from the environment, else from kodo.json at the repo root."""
    raw = os.getenv(name)
    if raw:
        return json.loads(raw)
    f = Path(__file__).resolve().parent.parent / "kodo.json"
    if f.exists():
        return json.loads(f.read_text()).get(name.lower(), {})
    return {}


def projects(user):
    if demo():
        return {"local/bonjour": {"branches": ["main"], "local": True}}
    raw = config("PROJECTS")
    # "*" is a template applied to every repository the GitHub App is installed on,
    # and inherited by explicit entries.
    base = raw.pop("*", None)
    found = {}
    if base and "installation" in base:
        from . import scm

        if scm.has_key():
            try:
                found = {
                    name: {**base, "branches": [branch]}
                    for name, branch in scm.discover(base["installation"]).items()
                }
            except Exception:
                found = {}
    explicit = {k: {**(base or {}), **v} for k, v in raw.items()}
    merged = {**found, **explicit}
    return {k: v for k, v in merged.items() if user in v.get("users", [])}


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
        query(
            sql,
            "CREATE TABLE IF NOT EXISTS @settings(owner TEXT,name TEXT,value TEXT,PRIMARY KEY(owner,name))",
        )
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
        if os.getenv("KODO_RUNNER") == "github" and not direct_mode():
            try:
                if queue().get("kodo:persistent-worker"):
                    return
            except Exception:
                pass
            try:
                from . import scm

                run = scm.dispatch()
            except Exception as e:
                j = get(i)
                if j and j["state"] in READY:
                    worker_failure(j, scm.explain(e))
                return
            if run:
                trace(
                    i,
                    "worker",
                    "GitHub Actions · lancement demandé",
                    "pending",
                    "dispatch",
                    run=run,
                    proof=f"Run #{run}" if run else "",
                )


def worker_failure(j, reason):
    previous = j["state"]
    j["worker_error"] = reason
    # Never retry a publication or merge as a new coding job.
    target = {
        "approved": "review",
        "merge_requested": "pr_open",
        "resuming": "paused",
    }.get(previous, "failed")
    if change(j, target):
        trace(
            j["id"], "worker", "Worker indisponible", "failed", "dispatch", error=reason
        )
        trace(j["id"], "queue", "Mission non démarrée", "failed", "queue", error=reason)
        event(j["id"], reason)


def monitor(j, steps):
    """Observe a single dispatch. A late worker must still win the SQL claim."""
    if demo() or os.getenv("KODO_RUNNER") != "github" or j["state"] not in READY:
        return
    from . import scm

    dispatch = next((s for s in steps if s["id"] == "dispatch"), {})
    age = time.time() - j["_updated"]
    if age < 6:
        return
    run = dispatch.get("run") if dispatch.get("status") == "pending" else None
    reason = None
    if run and age < 300:
        try:
            if queue().set(f"kodo:watch:{run}", 1, nx=True, ex=10):
                conclusion = scm.run_status(run)
                if conclusion in {
                    "failure",
                    "timed_out",
                    "action_required",
                    "startup_failure",
                }:
                    reason = f"GitHub Actions #{run} · {conclusion}. Le worker n’a pas pris la mission. Consultez le journal GitHub puis réessayez."
        except Exception:
            pass  # The bounded deadline below still applies.
    if age >= 300 or reason:
        if time.time() - last_beat() < 90 and age < 1800:
            return
        worker_failure(
            j,
            reason
            or "Aucun worker n’a pris la mission dans le délai prévu. Vérifiez GitHub Actions et les secrets du worker, puis réessayez.",
        )
        return True


def kick():
    """Restart the GitHub Actions worker when missions wait and none is running.

    Covers missions queued while dispatch was impossible (missing permission,
    GitHub outage). At most one dispatch per minute across all API instances.
    """
    if demo() or os.getenv("KODO_RUNNER") != "github":
        return False
    if time.time() - last_beat() < 90:
        return False
    try:
        if not queue().set("kodo:kick", 1, nx=True, ex=60):
            return False
        from . import scm

        scm.dispatch()
        return True
    except Exception:
        return False


def event(i, msg):
    if isinstance(msg, dict):
        body = "@KODO:" + json.dumps(msg)
    else:
        from .gateway import SECRET

        body = (
            "[contenu masqué]"
            if SECRET.search(msg)
            else msg[:2000].replace("@KODO:", "")
        )
    with db() as sql:
        query(
            sql,
            "INSERT INTO @events(job,stamp,msg) VALUES(?,?,?)",
            (i, int(time.time()), body),
        )


def events(i):
    return timeline(i)[0]


def direct_mode():
    """On Vercel, avoid Actions unless explicitly enabled by an operator."""
    return (
        not demo()
        and bool(os.getenv("VERCEL") or os.getenv("VERCEL_ENV"))
        and os.getenv("KODO_RUNNER") == "github"
        and os.getenv("KODO_ALLOW_ACTIONS") != "1"
    )


def persistent():
    try:
        return bool(queue().get("kodo:persistent-worker"))
    except Exception:
        return False


def create(owner, data, direct=False):
    i = uuid4().hex
    with db() as sql:
        query(
            sql,
            "INSERT INTO @jobs VALUES(?,?,?,?,?)",
            (
                i,
                owner,
                "analyzing" if direct else "queued",
                int(time.time()),
                json.dumps(data),
            ),
        )
    event(i, "Mission créée")
    trace(
        i,
        "database",
        "Mission enregistrée",
        "completed",
        source="SQLite" if demo() else "PostgreSQL",
    )
    trace(
        i, "queue", "File locale" if demo() else "File de missions", "pending", "queue"
    )
    if direct:
        trace(i, "queue", "Analyse directe sans Actions", "completed", "queue")
    else:
        wake(i)
    return i


def get(i):
    with db() as sql:
        r = query(
            sql, "SELECT owner,state,data,updated FROM @jobs WHERE id=?", (i,)
        ).fetchone()
    if r:
        return dict(json.loads(r[2]), id=i, owner=r[0], state=r[1], _updated=r[3])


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
    if state in READY:
        j.pop("worker_error", None)
    data = {
        k: v
        for k, v in j.items()
        if k not in ["state", "owner", "id", "events", "_updated"]
    }
    with db() as sql:
        ok = query(
            sql,
            "UPDATE @jobs SET state=?,updated=?,data=? WHERE id=? AND state=?",
            (state, int(time.time()), json.dumps(data), j["id"], j["state"]),
        ).rowcount
    if ok:
        j["state"] = state
        event(j["id"], state)
        if state in ("running", "publishing", "merging"):
            if not demo():
                trace(j["id"], "worker", "Worker actif", "completed", "dispatch")
            trace(j["id"], "queue", "Mission prise en charge", "completed", "queue")
        if state == "review":
            trace(j["id"], "approval", "Revue du diff", "waiting", "review")
        if state == "approved":
            trace(j["id"], "approval", "Diff approuvé", "completed", "review")
        if state == "review" and not demo():
            from .mobile import notify

            notify(j, state)
        if state in (
            "stopped",
            "failed",
            "paused",
            "answered",
            "pr_open",
            "pushed",
            "merged",
        ):
            trace(
                j["id"],
                "status",
                state,
                {"failed": "failed", "stopped": "cancelled", "paused": "waiting"}.get(
                    state, "completed"
                ),
            )
            if not demo():
                from .mobile import notify

                notify(j, state)
        if state in READY:
            wake(j["id"])
    return bool(ok)


READY = ("queued", "approved", "merge_requested", "resuming")


def beat(persistent=False):
    """Record that a worker is alive, for the public connection status."""
    try:
        if demo():
            (root() / "worker.beat").write_text(str(int(time.time())))
        else:
            queue().set("kodo:worker", int(time.time()), ex=60)
            if persistent:
                queue().set("kodo:persistent-worker", 1, ex=45)
    except Exception:
        pass


def last_beat():
    try:
        if demo():
            return int((root() / "worker.beat").read_text())
        value = queue().get("kodo:worker")
        return int(value) if value else 0
    except Exception:
        return 0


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
            "UPDATE @jobs SET state='interrupted' WHERE state IN ('running','publishing','merging','pausing') AND updated<?",
            (int(time.time()) - 1200,),
        )
        row = query(
            sql,
            "SELECT id FROM @jobs WHERE state IN (?,?,?,?) ORDER BY updated LIMIT 1",
            READY,
        ).fetchone()
    if row:
        return row[0]


# Explicit action records share the ordered append-only log with terminal messages.
def trace(i, kind, label, status, ref=None, **details):
    row = dict(
        id=ref or uuid4().hex,
        kind=kind,
        label=label,
        status=status,
        at=int(time.time() * 1000),
        **details,
    )
    event(i, row)
    return row["id"]


@contextlib.contextmanager
def action(i, kind, label, source=""):
    start = time.monotonic()
    key = trace(i, kind, label, "running", source=source)
    result = {}
    try:
        yield result
    except BaseException as e:
        trace(
            i,
            kind,
            label,
            "cancelled" if isinstance(e, InterruptedError) else "failed",
            key,
            error=type(e).__name__,
            duration=round(1000 * (time.monotonic() - start)),
        )
        raise
    else:
        trace(
            i,
            kind,
            label,
            "completed",
            key,
            duration=round(1000 * (time.monotonic() - start)),
            **result,
        )


def timeline(i):
    with db() as sql:
        rows = query(
            sql, "SELECT stamp,msg FROM @events WHERE job=? ORDER BY seq", (i,)
        ).fetchall()
    logs = []
    steps = {}
    for stamp, msg in rows:
        if not msg.startswith("@KODO:"):
            logs.append((stamp, msg))
            continue
        row = json.loads(msg[6:])
        key = row["id"]
        if key not in steps:
            steps[key] = {"depends": list(steps)[-1:], "start": row["at"]}
        steps[key].update(row)
    return logs[-200:], list(steps.values())


def save_setting(user, key, value):
    with db() as sql:
        query(
            sql,
            "INSERT INTO @settings(owner,name,value) VALUES(?,?,?) ON CONFLICT(owner,name) DO UPDATE SET value=excluded.value",
            (user, key, json.dumps(value)),
        )


def setting(user, key, default=None):
    with db() as sql:
        row = query(
            sql, "SELECT value FROM @settings WHERE owner=? AND name=?", (user, key)
        ).fetchone()
    return json.loads(row[0]) if row else default
