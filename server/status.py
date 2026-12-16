"""Public, secret-free connection status shown on the Kodo start screen."""

import os
import time
from concurrent.futures import ThreadPoolExecutor

import httpx

from . import gateway, store


def supabase():
    """Supabase URL and public key (anon or sb_publishable_), any accepted name."""

    def first(*names):
        return next((os.environ[n] for n in names if os.getenv(n)), "")

    url = first("SUPABASE_URL", "NEXT_PUBLIC_SUPABASE_URL").rstrip("/")
    key = first(
        "SUPABASE_PUBLISHABLE_KEY",
        "SUPABASE_ANON_KEY",
        "NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY",
        "NEXT_PUBLIC_SUPABASE_ANON_KEY",
    )
    return url, key


def _check(key, label, ok, detail, where="app", required=True):
    return {
        "id": key,
        "label": label,
        "ok": bool(ok),
        "detail": detail,
        "where": where,
        "required": required,
    }


def _ping_database():
    if not os.getenv("DATABASE_URL"):
        return False, "DATABASE_URL manquante"
    try:
        with store.db() as sql:
            sql("SELECT 1")
        return True, "PostgreSQL joignable"
    except Exception as e:
        return False, "PostgreSQL injoignable · " + type(e).__name__


def _ping_redis():
    if not os.getenv("REDIS_URL"):
        return False, "REDIS_URL manquante"
    try:
        store.queue().ping()
        return True, "Redis joignable"
    except Exception as e:
        return False, "Redis injoignable · " + type(e).__name__


def _projects():
    try:
        raw = store.config("PROJECTS")
    except ValueError:
        return False, "PROJECTS n’est pas un JSON valide"
    if not raw:
        return False, "PROJECTS manquante"
    base = raw.pop("*", None)
    if base and "installation" in base:
        from . import scm

        if not scm.has_key():
            return bool(
                raw
            ), f"{len(raw)} dépôt(s) · clé GitHub App absente pour la détection"
        try:
            n = len({**scm.discover(base["installation"]), **raw})
        except Exception as e:
            r = getattr(e, "response", None)
            why = (
                f"HTTP {r.status_code} · {str(r.json().get('message', ''))[:120]}"
                if r is not None and "json" in r.headers.get("content-type", "")
                else type(e).__name__
            )
            return bool(raw), "Détection GitHub impossible · " + why
        return n > 0, f"{n} dépôt(s) via la GitHub App"
    return bool(
        raw
    ), f"{len(raw)} dépôt(s) autorisé(s)" if raw else "Aucun dépôt autorisé"


def _models():
    try:
        names = list(gateway.registry())
    except ValueError:
        return False, "MODELS n’est pas un JSON valide"
    if not names:
        return False, "MODELS manquante"
    def probe(name):
        m = {"id": "openrouter/free", "free": True} if name == "Free Auto" else gateway.registry()[name]
        if not m.get("local") and (m.get("free") is not True or not (m.get("id", "").endswith(":free") or m.get("id") == "openrouter/free")):
            return name, "non autorisé"
        try:
            url, key = gateway.endpoint(m)
            body = {"model": m["id"], "messages": [{"role": "user", "content": "Reply OK"}], "max_tokens": 16}
            if not m.get("local"):
                if url.rstrip("/") != "https://openrouter.ai/api/v1":
                    return name, "endpoint non autorisé"
                body["provider"] = {"data_collection": "deny", "max_price": {"prompt": 0, "completion": 0, "request": 0}}
            response = httpx.post(url.rstrip("/") + "/chat/completions", headers={"Authorization": "Bearer " + key}, json=body, timeout=6)
            response.raise_for_status()
            return name, "OK" if response.json().get("choices") else "réponse vide"
        except httpx.HTTPStatusError as exc:
            return name, "HTTP " + str(exc.response.status_code) + (" · quota ou saturation" if exc.response.status_code == 429 else " · modèle ou route compatible indisponible" if exc.response.status_code == 404 else "")
        except KeyError:
            return name, "configuration manquante"
        except Exception as exc:
            return name, type(exc).__name__
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(probe, ["Free Auto", *names[:6]]))
    if os.getenv("GEMINI_API_KEY"):
        try:
            response = httpx.post("https://generativelanguage.googleapis.com/v1beta/openai/chat/completions", headers={"Authorization": "Bearer " + os.environ["GEMINI_API_KEY"]}, json={"model": "gemini-2.5-flash", "messages": [{"role": "user", "content": "Reply OK"}], "max_tokens": 64}, timeout=8)
            response.raise_for_status()
            results.insert(0, ("Gemini Flash", "OK" if response.json().get("choices") else "réponse vide"))
        except httpx.HTTPStatusError as exc:
            results.insert(0, ("Gemini Flash", "HTTP " + str(exc.response.status_code)))
        except Exception as exc:
            results.insert(0, ("Gemini Flash", type(exc).__name__))
    return any(state == "OK" for _, state in results), " · ".join(name + ": " + state for name, state in results)



def report():
    demo = store.demo()
    url, anon = supabase()
    beat = store.last_beat()
    worker_ok = beat and time.time() - beat < 90
    if store.direct_mode() and not store.persistent():
        from . import scm

        worker = _check(
            "worker",
            "Analyse directe · sans GitHub Actions",
            False,
            "Lecture et brouillons · tests Docker et publication indisponibles"
            if scm.has_key()
            else "GitHub App à configurer",
            "worker",
            required=False,
        )
    elif os.getenv("KODO_RUNNER") == "github" and not demo:
        from . import scm

        absent = [
            k
            for k in ("GITHUB_APP_ID", "KODO_RUNNER_REPO", "KODO_RUNNER_INSTALLATION")
            if not os.getenv(k)
        ] + ([] if scm.has_key() else ["GITHUB_PRIVATE_KEY"])
        if absent:
            ready, detail = False, ", ".join(absent) + " manquante(s)"
        else:
            try:
                lacking = scm.missing(os.environ["KODO_RUNNER_INSTALLATION"])
            except Exception as e:
                lacking, detail = None, scm.explain(e)
            if lacking is None:
                ready = False
            elif lacking:
                ready = False
                detail = (
                    "Permissions GitHub App à accorder : "
                    + ", ".join(lacking)
                    + " (Read and write)"
                )
            else:
                ready = True
                detail = (
                    "En cours d’exécution"
                    if worker_ok
                    else "Gratuit · démarre à chaque mission"
                )
        worker = _check(
            "worker", "Worker GitHub Actions", ready, detail, "worker", required=False
        )
    else:
        worker = _check(
            "worker",
            "Worker Docker",
            worker_ok,
            "Actif" if worker_ok else "Aucun signal · lancer python -m server.worker",
            "worker",
            required=False,
        )
    if demo:
        checks = [
            _check("account", "Compte", True, "Espace local sans compte"),
            _check("database", "Base de données", True, "SQLite locale"),
            _check("queue", "File de tâches", True, "File locale"),
            _check("projects", "Dépôts", True, "local/bonjour · Git local"),
            _check("models", "Fournisseurs IA", True, "Remplacements déterministes"),
            _check(
                "github", "GitHub", True, "Git local · aucun envoi", "worker", False
            ),
            worker,
        ]
    else:
        db_ok, db_detail = _ping_database()
        q_ok, q_detail = _ping_redis()
        p_ok, p_detail = _projects()
        m_ok, m_detail = _models()
        from . import scm

        gh = bool(os.getenv("GITHUB_APP_ID"))
        gh_detail = (
            "App ID et clé présents"
            if scm.has_key()
            else "GITHUB_APP_ID présent · clé privée sur le worker"
            if gh
            else "GITHUB_APP_ID manquante"
        )
        checks = [
            _check(
                "account",
                "Compte · Supabase Auth",
                url and anon,
                "Prêt" if url and anon else "URL et clé publique Supabase manquantes",
            ),
            _check("database", "Base de données", db_ok, db_detail),
            _check("queue", "File de tâches", q_ok, q_detail),
            _check("projects", "Dépôts", p_ok, p_detail),
            _check("models", "Fournisseurs IA", m_ok, m_detail, required=False),
            _check(
                "github",
                "GitHub App",
                gh,
                gh_detail,
                "worker",
                False,
            ),
            worker,
        ]
    return {
        "service": "app",
        "demo": demo,
        "environment": os.getenv("VERCEL_ENV", "local"),
        "ready": all(c["ok"] for c in checks if c["required"]),
        # The anon key is public by design (RLS protects data); it lets the
        # browser sign in without rebuilding the frontend.
        "auth": {"url": url, "anon_key": anon} if url and anon and not demo else None,
        "checks": checks,
    }
