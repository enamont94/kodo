import contextlib
import hashlib
import hmac
import json
import logging
import os
import sqlite3
import tempfile
import threading
import time
from pathlib import Path
from uuid import uuid4


def root():
    """Scratch directory. Serverless hosts only allow the temporary one."""
    home = os.getenv("KODO_HOME")
    if not home:
        home = Path(tempfile.gettempdir()) / "kodo" if os.getenv("VERCEL") else ".kodo"
    d = Path(home).resolve()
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
        return {"local/bonjour": {"branches": ["main"]}}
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
                    name: {**base, "branches": [branch], "any_branch": True}
                    for name, branch in scm.discover(base["installation"]).items()
                }
            except Exception as e:
                logging.warning("GitHub discovery failed: %s", type(e).__name__)
    explicit = {k: {**(base or {}), **v} for k, v in raw.items()}
    merged = {**found, **explicit}
    return {k: v for k, v in merged.items() if user in v.get("users", [])}


_idle: list = []
_pool = threading.Lock()


def _connect():
    """Reuse a few connections: opening one per query dominated every request."""
    import psycopg

    while True:
        with _pool:
            c, used = _idle.pop() if _idle else (None, 0)
        if c is None:
            return psycopg.connect(
                os.environ["DATABASE_URL"], prepare_threshold=None, connect_timeout=8
            )
        try:
            if time.monotonic() - used > 5:
                c.execute("SELECT 1")
                c.commit()
            return c
        except psycopg.Error:
            c.close()


@contextlib.contextmanager
def db():
    if demo():
        c = sqlite3.connect(root() / "local.db", timeout=10)
        try:
            with c:
                yield lambda q, p=(): c.execute(q, p)
        finally:
            c.close()
        return
    c = _connect()
    try:
        with c.transaction():
            yield lambda q, p=(): c.execute(q.replace("?", "%s"), p)
    except BaseException:
        c.close()
        raise
    with _pool:
        if len(_idle) < 4:
            _idle.append((c, time.monotonic()))
            return
    c.close()


def init():
    """Idempotent schema creation, safe when several instances start together."""
    with db() as sql:
        if not demo():
            sql("SELECT pg_advisory_xact_lock(5063601)")
            sql("CREATE SCHEMA IF NOT EXISTS kodo")
        key = "INTEGER PRIMARY KEY" if demo() else "BIGSERIAL PRIMARY KEY"
        for ddl in (
            "@settings(owner TEXT,name TEXT,value TEXT,PRIMARY KEY(owner,name))",
            "@jobs(id TEXT PRIMARY KEY,owner TEXT,state TEXT,updated BIGINT,data TEXT)",
            f"@events(seq {key},job TEXT,stamp BIGINT,msg TEXT)",
            "@checkpoints(job TEXT PRIMARY KEY,data TEXT)",
        ):
            query(sql, "CREATE TABLE IF NOT EXISTS " + ddl)
        for column in ("lease_owner TEXT", "lease_until BIGINT"):
            if not demo():
                query(sql, "ALTER TABLE @jobs ADD COLUMN IF NOT EXISTS " + column)
            elif column.split()[0] not in [
                r[1] for r in sql("PRAGMA table_info(jobs)").fetchall()
            ]:
                sql("ALTER TABLE jobs ADD COLUMN " + column)
        query(sql, "CREATE INDEX IF NOT EXISTS by_job ON @events(job,seq)")
        query(sql, "CREATE INDEX IF NOT EXISTS by_owner ON @jobs(owner,updated)")
        query(sql, "CREATE INDEX IF NOT EXISTS by_state ON @jobs(state,updated)")
        if not demo():
            # The API connects as the table owner. Nothing else may read this schema,
            # even if it were exposed through PostgREST by mistake.
            for t in ("settings", "jobs", "events", "checkpoints"):
                sql(f"ALTER TABLE kodo.{t} ENABLE ROW LEVEL SECURITY")
            sql("REVOKE ALL ON SCHEMA kodo FROM PUBLIC")
            for role in ("anon", "authenticated"):
                if sql("SELECT 1 FROM pg_roles WHERE rolname=?", (role,)).fetchone():
                    sql(f"REVOKE ALL ON SCHEMA kodo FROM {role}")
                    sql(f"REVOKE ALL ON ALL TABLES IN SCHEMA kodo FROM {role}")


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


def persistent():
    """A long-lived Docker worker reported within the last 45 seconds."""
    try:
        return demo() or bool(queue().get("kodo:persistent-worker"))
    except Exception:
        return False


def actions_enabled():
    return (
        not demo()
        and os.getenv("KODO_RUNNER") == "github"
        and os.getenv("KODO_ALLOW_ACTIONS") == "1"
    )


def elsewhere(j):
    """Must this mission wait for the Actions worker? Questions and publications run
    no command: they start at once in the API process. Without news from Actions the
    others end up there too, and say that nothing was tested."""
    if not actions_enabled() or j.get("ask"):
        return False
    if j["state"] in ("approved", "publishing", "merge_requested", "merging"):
        return False
    q = queue()
    if q.get("kodo:actions-down"):
        return False
    return bool(q.get("kodo:executes")) or time.time() - j["_updated"] < 300


def dispatch(i):
    """Ask GitHub Actions for a worker, at most once a minute. False when refused."""
    try:
        if not queue().set("kodo:kick", 1, nx=True, ex=60):
            return True
        from . import scm

        run = scm.dispatch()
    except Exception as e:
        from . import scm

        event(i, "GitHub Actions indisponible · " + scm.explain(e))
        queue().set("kodo:actions-down", 1, ex=300)
        return False
    trace(
        i,
        "worker",
        "GitHub Actions · lancement demandé",
        "pending",
        "dispatch",
        run=run,
        proof=f"Run #{run}" if run else "",
    )
    return True


def internal_key():
    """Secret shared by instances of this deployment, never sent to a browser."""
    return hmac.new(
        os.environ["DATABASE_URL"].encode(), b"kodo-internal-tick", hashlib.sha256
    ).hexdigest()


def digest(changes):
    return hashlib.sha256(json.dumps(changes, sort_keys=True).encode()).hexdigest()


def event(i, msg):
    from .gateway import redact, scrub

    if isinstance(msg, dict):
        body = "@KODO:" + json.dumps(scrub(msg))
    else:
        body = plain(scrub(redact(msg)))[:2000]
    with db() as sql:
        query(
            sql,
            "INSERT INTO @events(job,stamp,msg) VALUES(?,?,?)",
            (i, int(time.time()), body),
        )


def plain(line):
    """A message can never be read back as a graph record, which starts with @KODO:."""
    return " " + line if line.startswith("@KODO:") else line


def output(i, text):
    """Terminal output, one event per line, in a single statement."""
    import re

    from .gateway import redact, scrub

    text = scrub(re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", redact(text)))
    rows = [plain(r[:1000]) for r in text.splitlines() if r.strip()]
    if len(rows) > 120:
        rows = rows[:20] + [f"… {len(rows) - 80} lignes masquées …"] + rows[-60:]
    if rows:
        now = int(time.time())
        with db() as sql:
            query(
                sql,
                "INSERT INTO @events(job,stamp,msg) VALUES"
                + ",".join(["(?,?,?)"] * len(rows)),
                [v for r in rows for v in (i, now, r)],
            )


_said: dict = {}


def partial(i, text, now=False):
    """Answer being streamed by the model, shown before the turn is complete."""
    if not now and time.monotonic() - _said.get(i, 0) < 0.7:
        return
    _said[i] = time.monotonic()
    try:
        queue().set("kodo:partial:" + i, text[-20000:], ex=60)
    except Exception:
        pass


def streaming(i):
    try:
        return "" if demo() else queue().get("kodo:partial:" + i) or ""
    except Exception:
        return ""


def events(i):
    return timeline(i)[0]


def version(i):
    """Changes whenever the mission does: cheap enough to poll."""
    with db() as sql:
        row = query(
            sql,
            f"SELECT state,{'data' if demo() else 'md5(data::text)'},(SELECT max(seq) FROM @events WHERE job=?) FROM @jobs WHERE id=?",
            (i, i),
        ).fetchone()
    return tuple(row or ()), streaming(i)


def create(owner, data):
    i = uuid4().hex
    with db() as sql:
        query(
            sql,
            "INSERT INTO @jobs(id,owner,state,updated,data) VALUES(?,?,?,?,?)",
            (i, owner, "queued", int(time.time()), json.dumps(data)),
        )
    trace(
        i,
        "database",
        "Mission enregistrée",
        "completed",
        "created",
        source="SQLite" if demo() else "PostgreSQL",
    )
    trace(i, "queue", "File de missions", "pending", "queue", depends=["created"])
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
            "SELECT id,state,data,updated FROM @jobs WHERE owner=? ORDER BY updated DESC LIMIT 50",
            (owner,),
        ).fetchall()
    return [
        dict(
            id=i,
            state=s,
            updated=u,
            **{
                k: v
                for k, v in json.loads(d).items()
                if k in ["repo", "branch", "prompt"]
            },
        )
        for i, s, d, u in rows
    ]


def packed(j):
    return json.dumps(
        {
            k: v
            for k, v in j.items()
            if k not in ("state", "owner", "id", "events", "_updated")
        }
    )


READY = ("queued", "approved", "merge_requested", "resuming")
CLAIM = {
    "queued": "running",
    "resuming": "running",
    "approved": "publishing",
    "merge_requested": "merging",
}
BUSY = ("running", "publishing", "merging")
FINAL = {
    "failed": "failed",
    "stopped": "cancelled",
    "paused": "waiting",
    "review": "waiting",
    "closed": "cancelled",
}
QUIET = ("queued", "resuming", "approved", "merge_requested", "pausing")


def change(j, state, data=True, lease=None):
    """Compare-and-set transition. With data=False only the state is written, so an
    API request can never overwrite what a running worker just saved. A worker passes
    its lease: once another one took over, it cannot change anything."""
    q = "UPDATE @jobs SET state=?,updated=?" + (",data=?" if data else "")
    p = [state, int(time.time())] + ([packed(j)] if data else [])
    if state not in (*BUSY, "pausing"):
        q += ",lease_owner=NULL,lease_until=NULL"
    q, p = q + " WHERE id=? AND state=?", [*p, j["id"], j["state"]]
    if lease:
        q, p = q + " AND lease_owner=?", [*p, lease.owner]
    with db() as sql:
        ok = query(sql, q, p).rowcount
    if ok:
        j["state"] = state
        settled(j)
    return bool(ok)


def settled(j):
    """Graph nodes, notification and wake-up that follow a state change."""
    state, i = j["state"], j["id"]
    event(i, state)
    if state in BUSY:
        trace(i, "queue", "Mission prise en charge", "completed", "queue")
    elif state == "review":
        trace(i, "approval", "Revue du diff", "waiting", "review")
    elif state == "approved":
        trace(i, "approval", "Diff approuvé", "completed", "review")
    if state not in (*BUSY, *QUIET):
        if state != "review":
            trace(i, "status", state, FINAL.get(state, "completed"))
        if not demo():
            from .mobile import notify

            notify(j, state)
    if state in READY:
        wake(i)


class Lost(BaseException):
    """Another process owns this mission now: stop without writing anything."""


class Pause(InterruptedError):
    pass


class Lease:
    """Exclusive, renewable right to run one mission. Expires if the process dies."""

    TTL = 60

    def __init__(self, i, state):
        self.i, self.state, self.owner = i, state, uuid4().hex
        self.stop = threading.Event()

    def _beat(self):
        while not self.stop.wait(self.TTL / 4):
            try:
                with db() as sql:
                    query(
                        sql,
                        "UPDATE @jobs SET lease_until=? WHERE id=? AND lease_owner=?",
                        (int(time.time()) + self.TTL, self.i, self.owner),
                    )
            except Exception:
                logging.exception("Lease renewal failed")

    def check(self):
        with db() as sql:
            row = query(
                sql, "SELECT state,lease_owner FROM @jobs WHERE id=?", (self.i,)
            ).fetchone()
        if not row:
            raise Lost()
        if row[0] == "pausing" and row[1] == self.owner:
            raise Pause()
        if row[0] != self.state:
            raise InterruptedError()
        if row[1] != self.owner:
            raise Lost()

    def __enter__(self):
        threading.Thread(target=self._beat, daemon=True).start()
        return self

    def __exit__(self, *exc):
        self.stop.set()


def claim(i, parallel=3):
    """Take a ready mission, or one whose worker died. Returns (job, lease) or None."""
    j = get(i)
    if not j:
        return None
    now, before = int(time.time()), j["state"]
    state = CLAIM.get(before, before if before in BUSY else None)
    if not state:
        return None
    lease = Lease(i, state)
    with db() as sql:
        busy = query(
            sql,
            "SELECT count(*) FROM @jobs WHERE owner=? AND id<>? AND state IN (?,?,?) AND lease_until>?",
            (j["owner"], i, *BUSY, now),
        ).fetchone()[0]
        if busy >= parallel:
            return None
        ok = query(
            sql,
            "UPDATE @jobs SET state=?,updated=?,lease_owner=?,lease_until=? WHERE id=? AND state=?"
            + (" AND coalesce(lease_until,0)<?" if before in BUSY else ""),
            (state, now, lease.owner, now + Lease.TTL, i, before)
            + ((now,) if before in BUSY else ()),
        ).rowcount
    if not ok:
        return None
    j = get(i)
    if before in BUSY:
        j["resumes"] = j.get("resumes", 0) + 1
        event(i, "Worker interrompu · reprise au dernier point enregistré")
        for s in timeline(i)[1]:
            if s["status"] == "running":
                trace(
                    i,
                    s["kind"],
                    s["label"],
                    "cancelled",
                    s["id"],
                    error="Worker interrompu",
                )
    settled(j)
    return j, lease


def save(j, lease, checkpoint=None):
    """Persist job data, and the checkpoint with it, while holding the lease."""
    with db() as sql:
        ok = query(
            sql,
            "UPDATE @jobs SET data=?,updated=? WHERE id=? AND lease_owner=?",
            (packed(j), int(time.time()), j["id"], lease.owner),
        ).rowcount
        if ok and checkpoint is not None:
            query(
                sql,
                "INSERT INTO @checkpoints(job,data) VALUES(?,?) ON CONFLICT(job) DO UPDATE SET data=excluded.data",
                (j["id"], json.dumps(checkpoint)),
            )
    if not ok:
        lease.check()  # stopped, paused, or lost
        raise Lost()


def put(j):
    """Update the data of a mission no worker is running."""
    with db() as sql:
        return bool(
            query(
                sql,
                "UPDATE @jobs SET data=? WHERE id=? AND state=? AND lease_owner IS NULL",
                (packed(j), j["id"], j["state"]),
            ).rowcount
        )


def checkpoint(i):
    with db() as sql:
        row = query(sql, "SELECT data FROM @checkpoints WHERE job=?", (i,)).fetchone()
    return json.loads(row[0]) if row else None


def beat(persistent=False, executes=False):
    """Record that a worker is alive, for the public connection status."""
    try:
        if demo():
            (root() / "worker.beat").write_text(str(int(time.time())))
        else:
            queue().set("kodo:worker", int(time.time()), ex=60)
            if executes:
                queue().set("kodo:executes", 1, ex=45)
            if persistent:
                queue().set("kodo:persistent-worker", 1, ex=45)
    except Exception:
        pass


def runtime():
    """What the platform can really do right now, for the interface."""
    if demo():
        return {
            "mode": "demo",
            "executes": False,
            "detail": "Git local, remplacements déterministes, sans IA",
        }
    try:
        executes = bool(queue().get("kodo:executes"))
    except Exception:
        executes = False
    if executes or actions_enabled():
        return {
            "mode": "docker",
            "executes": executes,
            "detail": "Worker Docker actif : commandes et tests réels"
            if executes
            else "Exécution demandée à GitHub Actions pour chaque mission",
        }
    return {
        "mode": "direct",
        "executes": False,
        "detail": "Lecture, modifications et PR. Aucune commande ni test sans worker Docker.",
    }


def shared(user, repo, cfg):
    """Explicit, revocable consent before any source leaves for Gemini."""
    return demo() or bool(
        setting(user, "share/" + repo, cfg.get("share_source", False))
    )


def last_beat():
    try:
        if demo():
            return int((root() / "worker.beat").read_text())
        value = queue().get("kodo:worker")
        return int(value) if value else 0
    except Exception:
        return 0


def housekeeping():
    """Resume missions whose quota wait is over; settle pauses of dead workers."""
    now = int(time.time())
    with db() as sql:
        rows = query(
            sql, "SELECT id FROM @jobs WHERE state='paused' ORDER BY updated LIMIT 100"
        ).fetchall()
        dead = query(
            sql,
            "SELECT id FROM @jobs WHERE state='pausing' AND coalesce(lease_until,0)<?",
            (now,),
        ).fetchall()
    for (i,) in rows:
        j = get(i)
        if (
            j.get("wait_reason") in ("quota", "service")
            and j.get("resume_at", 0) <= now
        ):
            for k in ("wait_reason", "resume_at"):
                j.pop(k, None)
            change(j, "resuming")
    for (i,) in dead:
        change(get(i), "paused", data=False)


def ready():
    """Missions that can be claimed now, a few per user. Users take turns: what each
    was given in the last ten minutes counts against their next mission."""
    waiting = (*READY, *BUSY, int(time.time()))
    with db() as sql:
        return [
            r[0]
            for r in query(
                sql,
                "SELECT id FROM (SELECT id,owner,updated,row_number() OVER (PARTITION BY owner ORDER BY updated) AS rank FROM @jobs"
                " WHERE state IN (?,?,?,?) OR (state IN (?,?,?) AND coalesce(lease_until,0)<?)) AS waiting"
                " WHERE rank<=4 ORDER BY rank+(SELECT count(*) FROM @jobs AS served WHERE served.owner=waiting.owner"
                " AND served.updated>? AND served.state NOT IN (?,?,?,?)),updated LIMIT 40",
                (*waiting, waiting[-1] - 600, *READY),
            ).fetchall()
        ]


_tidied = 0.0


def candidates(wait=2):
    """Missions to try, fairest first. The Redis list only wakes the worker up."""
    global _tidied
    if not demo() and wait:
        try:
            queue().blpop("kodo:jobs", timeout=wait)
        except Exception:
            time.sleep(1)
    if time.monotonic() - _tidied > 20 or not wait:
        _tidied = time.monotonic()
        housekeeping()
    return ready()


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
def action(i, kind, label, source="", **details):
    """Record one real operation as a graph node: start, end, duration, result."""
    from .gateway import redact

    details = {
        k: redact(v) if isinstance(v, str) else v for k, v in details.items() if v
    }
    start, label = time.monotonic(), redact(label)
    key = trace(i, kind, label, "running", source=source, **details)
    result = {"id": key}
    status = "completed"
    try:
        yield result
    except Lost:
        status = None
        raise
    except BaseException as e:
        status = "cancelled" if isinstance(e, InterruptedError) else "failed"
        result["error"] = (
            str(e)[:500] if type(e) in (ValueError, RuntimeError) else type(e).__name__
        )
        raise
    finally:
        result.pop("id")
        final = {k: redact(v) if isinstance(v, str) else v for k, v in result.items()}
        text = final.pop("label", label)
        spent = round(1000 * (time.monotonic() - start))
        if status:
            trace(i, kind, text, status, key, duration=spent, **final)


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
        try:
            row = json.loads(msg[6:])
            key = row["id"]
        except (ValueError, KeyError, TypeError):
            continue
        if key not in steps:
            steps[key] = {
                "depends": list(steps)[-1:],
                "start": row["at"],
                "run_id": key,
            }
        steps[key].update(row)
    for step in steps.values():
        step["depends"] = [d for d in step["depends"] if d in steps and d != step["id"]]
    return logs[-400:], list(steps.values())


def messages(i):
    """What the user wrote while the mission was running: [(id, text, status)]."""
    with db() as sql:
        rows = query(
            sql,
            "SELECT msg FROM @events WHERE job=? AND msg LIKE ? ORDER BY seq",
            (i, '@KODO:%"kind": "message"%'),
        ).fetchall()
    out = {}
    for (msg,) in rows:
        row = json.loads(msg[6:])
        if row.get("kind") == "message":
            out[row["id"]] = (row["id"], row["label"], row["status"])
    return list(out.values())


def unheard(j):
    """Messages the agent has not read. `heard` is saved with its checkpoint, so a
    message is neither lost nor read twice when a worker dies."""
    heard = j.get("heard", [])
    return [m for m in messages(j["id"]) if m[2] == "queued" and m[0] not in heard]


def save_setting(user, key, value):
    with db() as sql:
        query(
            sql,
            "INSERT INTO @settings(owner,name,value) VALUES(?,?,?) ON CONFLICT(owner,name) DO UPDATE SET value=excluded.value",
            (user, key, json.dumps(value)),
        )


def add_setting(user, key, value):
    with db() as sql:
        query(
            sql,
            "INSERT INTO @settings(owner,name,value) VALUES(?,?,?) ON CONFLICT(owner,name) DO NOTHING",
            (user, key, json.dumps(value)),
        )


def settings(user, prefix):
    with db() as sql:
        rows = query(
            sql, "SELECT name,value FROM @settings WHERE owner=? AND name LIKE ?",
            (user, prefix + "%"),
        ).fetchall()  # fmt: skip
    return {k: json.loads(v) for k, v in rows}


def setting(user, key, default=None):
    with db() as sql:
        row = query(
            sql, "SELECT value FROM @settings WHERE owner=? AND name=?", (user, key)
        ).fetchone()
    return json.loads(row[0]) if row else default
