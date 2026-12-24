"""Runs missions. The same code serves a Docker worker, GitHub Actions and Vercel."""

import logging
import os
import signal
import sys
import threading
import time

import httpx

from . import demo, gateway, sandbox, scm, store
from .agent import Mission, Yield

RESUMES = 5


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
        except Exception as e:
            logging.exception("Mission failed")
            j["error"] = reason(e)
            store.event(i, j["error"])
            # A refused publication or merge keeps the reviewed work.
            state = {"publishing": "review", "merging": "pr_open"}.get(entry, "failed")
        finally:
            if mission:
                try:
                    mission.close()
                except Exception:
                    logging.exception("Cleanup failed")
        if not store.change(j, state) and state in ("paused", "queued"):
            # Pause and end of slice may cross: settle on the user's decision.
            now = store.get(i)
            if now["state"] == "pausing":
                store.change(now, "paused", data=False)
    return True


def pump(executes=False, slice_seconds=0):
    """Run every mission that is ready, within one time slice."""
    end = time.monotonic() + slice_seconds if slice_seconds else None
    tried = set()
    store.housekeeping()
    while not end or time.monotonic() < end - 120:
        i = next((x for x in store.ready() if x not in tried), None)
        if not i:
            return
        tried.add(i)
        left = end - time.monotonic() if end else 0
        run(i, executes, left)


def loop(executes, idle=None):
    last = time.monotonic()
    while idle is None or time.monotonic() - last < idle:
        i = store.next_job()
        if i and run(i, executes):
            last = time.monotonic()
        else:
            time.sleep(0.5)


def main():
    logging.basicConfig(level=logging.INFO)
    logging.getLogger("httpx").setLevel(logging.WARNING)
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
    loop(executes, idle=40 if drain else None)


if __name__ == "__main__":
    main()
