"""Runs missions. The same code serves a Docker worker, GitHub Actions and Vercel."""

import logging
import os
import signal
import sys
import threading
import time
import traceback
from pathlib import Path

import httpx
import psycopg
import redis

from . import broker, demo, gateway, sandbox, scm, store
from .agent import Mission, Yield

RESUMES = 5
OUTAGE = (redis.RedisError, psycopg.OperationalError)


# A refused publication or merge keeps the reviewed work.
FALLBACK = {"publishing": "review", "merging": "pr_open"}


def reason(e):
    """Message shown to the user. Unknown errors expose their type only."""
    if isinstance(e, httpx.HTTPStatusError):
        return scm.explain(e)
    if isinstance(e, httpx.HTTPError):
        return "Service distant injoignable · " + type(e).__name__
    if isinstance(e, TimeoutError):
        return "Durée maximale de la mission atteinte"
    if type(e) in (ValueError, RuntimeError, scm.Conflict):
        return gateway.redact(str(e))[:600]
    return "Erreur interne · " + type(e).__name__


def run(i, executes=False, slice_seconds=0):
    """Claim and run one mission. False when nothing could be claimed."""
    claimed = store.claim(i)
    if not claimed:
        return False
    j, lease = claimed
    entry, mission = j["state"], None
    with lease:
        try:
            j.pop("error", None)
            store.save(j, lease)
            if j.get("resumes", 0) > RESUMES:
                raise RuntimeError("Mission interrompue trop souvent")
            cfg = store.projects(j["owner"]).get(j["repo"])
            if not cfg:
                raise ValueError("Ce dépôt n’est plus autorisé")
            if store.demo():
                state = demo.run(j, lease)
            elif entry == "merging":
                with store.action(i, "api", "Fusion GitHub") as out:
                    scm.merge(j, cfg)
                    out["proof"] = j["merged_sha"]
                state = "merged"
            else:
                mission = Mission(j, cfg, lease, executes, slice_seconds)
                if entry == "publishing":
                    state = mission.publish()
                    if j.get("auto_merge") and cfg.get("auto_merge") is True:
                        state = "merge_requested"
                else:
                    if not store.shared(j["owner"], j["repo"], cfg):
                        raise ValueError(
                            "Lecture du dépôt par Gemini non autorisée. Autorisez-la, puis relancez."
                        )
                    state = mission.solve()
            j.pop("phase", None)
        except store.Lost:
            return True
        except Yield:
            state = "queued"
        except store.Pause:
            j["state"], state = "pausing", "paused"
        except InterruptedError:
            store.event(i, "Exécution interrompue")
            return True
        except gateway.Quota as e:
            store.event(i, str(e))
            j.update(wait_reason="quota", resume_at=e.resume_at)
            state = "paused"
        except (*OUTAGE, httpx.TransportError) as e:
            n = j["outages"] = j.get("outages", 0) + 1
            state = (
                "paused"
                if entry == "running" and n <= 6
                else FALLBACK.get(entry, "failed")
            )
            j["error"] = "Service momentanément indisponible · " + type(e).__name__
            store.event(i, j["error"])
            if state == "paused":
                j.pop("error")
                j.update(wait_reason="service", resume_at=int(time.time()) + 15 * 2**n)
        except Exception as e:
            try:
                lease.check()
            except store.Pause:
                pass
            except (store.Lost, InterruptedError):
                return True  # another worker owns the mission, or the user stopped it
            logging.exception("Mission failed")
            if mission:
                mission.unfinished()
            j["error"] = reason(e)
            store.event(i, j["error"])
            state = FALLBACK.get(entry, "failed")
            if isinstance(e, scm.Conflict) and entry == "publishing":
                j["conflict"] = True
        finally:
            if mission:
                try:
                    mission.close()
                except Exception:
                    logging.exception("Cleanup failed")
        if not store.change(j, state, lease=lease):
            # A pause arrived meanwhile: finished work wins, otherwise pause.
            j["state"] = "pausing"
            store.change(j, "paused" if state == "queued" else state, lease=lease)
        elif state in ("answered", "review") and store.unheard(j):
            store.change(j, "queued")  # the user wrote something at the last moment
    return True


def mine():
    """Ready missions this process may run without a container."""
    return [i for i in store.ready() if (j := store.get(i)) and not store.elsewhere(j)]


def pump(executes=False, slice_seconds=0):
    """Run every mission that is ready, within one time slice."""
    end = time.monotonic() + slice_seconds if slice_seconds else None
    tried = set()
    store.housekeeping()
    while not end or time.monotonic() < end - 120:
        i = next((x for x in mine() if x not in tried), None)
        if not i:
            return
        tried.add(i)
        left = end - time.monotonic() if end else 0
        run(i, executes, left)


def loop(executes, idle=None):
    last = time.monotonic()
    while idle is None or time.monotonic() - last < idle:
        try:
            if any(run(i, executes) for i in store.candidates()):
                last = time.monotonic()
                continue
        except OUTAGE as e:
            # The mission stays claimed; its lease expires and it is resumed.
            logging.warning("Service injoignable : %s", type(e).__name__)
            time.sleep(3)
        except Exception:
            logging.exception("Worker loop")  # one bad mission must not stop the others
            time.sleep(1)
        time.sleep(0.5)


class Discreet(logging.Formatter):
    """Actions logs of a public repository are public: an error keeps its type and
    place, never its message, which may quote a private repository."""

    def formatException(self, info):
        last = traceback.extract_tb(info[2])[-1:] if info[2] else []
        return info[0].__name__ + "".join(f" · {Path(f.filename).name}:{f.lineno}" for f in last)  # fmt: skip


def quiet():
    handler = logging.StreamHandler()
    handler.setFormatter(Discreet("%(levelname)s %(message)s"))
    logging.basicConfig(level=logging.INFO, handlers=[handler], force=True)
    # Libraries log URLs, which name repositories.
    for name in ("httpx", "httpcore", "psycopg", "psycopg.pool", "urllib3"):
        logging.getLogger(name).setLevel(logging.CRITICAL)

    def crash(kind, error, tb):
        logging.critical("Worker stopped", exc_info=(kind, error, tb))

    sys.excepthook = crash
    threading.excepthook = lambda a: crash(a.exc_type, a.exc_value, a.exc_traceback)


def main():
    logging.basicConfig(level=logging.INFO)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    if os.getenv("GITHUB_ACTIONS"):
        quiet()
    if broker.active():
        broker.login()
    store.init()
    drain = "--drain" in sys.argv
    executes = not store.demo() and sandbox.available()
    if not executes and not store.demo():
        logging.warning("Docker indisponible : aucune commande ne sera exécutée")
    if executes and not drain:
        sandbox.sweep()

    def alive():
        while True:
            store.beat(persistent=not drain, executes=executes)
            time.sleep(15)

    threading.Thread(target=alive, daemon=True).start()
    # The lease expires on its own; another worker resumes from the checkpoint.
    signal.signal(signal.SIGTERM, lambda *_: os._exit(0))
    crew = [
        threading.Thread(target=loop, args=(executes, 40 if drain else None))
        for _ in range(max(1, int(os.getenv("KODO_PARALLEL", "2"))))
    ]
    for t in crew:
        t.start()
    for t in crew:
        t.join()


if __name__ == "__main__":
    main()
