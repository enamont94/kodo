"""Public, secret-free connection status shown on the Kodo start screen."""

import os
import time

import httpx

from . import gateway, hub, scm, store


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
    """Key and catalogue only: a public page must never consume the inference quota."""
    if not os.getenv("GEMINI_API_KEY"):
        return False, "GEMINI_API_KEY manquante"
    try:
        return True, gateway.models()[0] + " accessible"
    except httpx.HTTPStatusError as exc:
        return False, "Clé Gemini refusée · HTTP " + str(exc.response.status_code)
    except Exception as exc:
        return False, "Gemini · " + type(exc).__name__


def _item(ident, label, state, detail):
    return {
        "id": ident,
        "label": label,
        "state": state,
        "detail": detail,
        "checked": int(time.time()),
    }


def _github(cfgs):
    installs = {v["installation"] for v in cfgs.values() if "installation" in v}
    if not scm.has_key() or not installs:
        return _item("github", "GitHub", "DISCONNECTED", "GitHub App à configurer")
    try:
        perms = scm.granted(next(iter(installs)))
    except httpx.HTTPStatusError as e:
        code = e.response.status_code
        state = "EXPIRED" if code in (401, 404) else "ERROR"
        return _item("github", "GitHub", state, scm.explain(e))
    except Exception as e:
        return _item("github", "GitHub", "ERROR", scm.explain(e))
    lacking = [
        scm.NEEDED[k] for k in ("contents", "pull_requests") if perms.get(k) != "write"
    ]
    if lacking:
        return _item(
            "github",
            "GitHub",
            "INSUFFICIENT_PERMISSIONS",
            "À accorder en lecture et écriture : " + ", ".join(lacking),
        )
    optional = [
        name
        for k, name in (("checks", "Checks"), ("deployments", "Deployments"))
        if k not in perms
    ]
    return _item(
        "github",
        "GitHub",
        "CONNECTED",
        f"{len(cfgs)} dépôt(s)"
        + (
            " · facultatif, absent : " + ", ".join(optional) + " (lecture)"
            if optional
            else ""
        ),
    )


def integrations(user):
    """Each state comes from a live call made for this request."""
    if store.demo():
        return [_item("git", "Git local", "CONNECTED", "Aucun service externe en démo")]
    cfgs = store.projects(user)
    db_ok, db_detail = _ping_database()
    q_ok, q_detail = _ping_redis()
    m_ok, m_detail = _models()
    out = [
        _github(cfgs),
        _item("gemini", "Google Gemini", "CONNECTED" if m_ok else "ERROR" if os.getenv("GEMINI_API_KEY") else "DISCONNECTED", m_detail),
        _item("supabase", "Supabase Auth et PostgreSQL", "CONNECTED" if db_ok else "ERROR", db_detail),
        _item("redis", "Redis", "CONNECTED" if q_ok else "ERROR", q_detail),
    ]  # fmt: skip
    seen = set()
    for repo, cfg in cfgs.items():
        for c in hub.listing(user, repo) if cfg.get("connections") else []:
            if (repo, c["name"]) not in seen:
                seen.add((repo, c["name"]))
                out.append(hub.check(user, repo, c["name"], cfg))
    return out


def report():
    demo = store.demo()
    url, anon = supabase()
    beat = store.last_beat()
    worker_ok = beat and time.time() - beat < 90
    runtime = store.runtime()
    if runtime["mode"] == "docker" and not worker_ok:
        try:
            lacking = scm.missing(os.environ["KODO_RUNNER_INSTALLATION"])
            ready = not lacking
            detail = (
                "Gratuit · démarre à chaque mission"
                if ready
                else "Permissions GitHub App à accorder : "
                + ", ".join(lacking)
                + " (Read and write)"
            )
        except KeyError as e:
            ready, detail = False, e.args[0] + " manquante"
        except Exception as e:
            ready, detail = False, scm.explain(e)
        worker = _check(
            "worker", "Worker GitHub Actions", ready, detail, "worker", required=False
        )
    elif runtime["mode"] == "direct":
        worker = _check(
            "worker",
            "Exécution de commandes",
            False,
            runtime["detail"],
            "worker",
            required=False,
        )
    else:
        worker = _check(
            "worker",
            "Worker",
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
            _check("models", "Modèle IA", True, "Remplacements déterministes"),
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
            _check("models", "Gemini", m_ok, m_detail),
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
