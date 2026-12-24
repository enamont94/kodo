"""Credentials for the GitHub Actions worker, without any secret stored in GitHub.

The run proves its identity with a token signed by GitHub (OIDC). Only the worker
workflow, on the worker branch of the runner repository, is served. The GitHub App
key never leaves this server: the worker asks for one short-lived token at a time.
"""

import os
import time

import httpx
import jwt

ISSUER = "https://token.actions.githubusercontent.com"
AUDIENCE = "kodo-worker"
SHARED = ("DATABASE_URL", "REDIS_URL", "GEMINI_API_KEY")
OPTIONAL = (
    "PROJECTS",
    "GEMINI_MODEL",
    "KODO_DAILY_CALLS",
    "KODO_VAULT_KEY",
    "VAPID_PRIVATE_KEY",
    "VAPID_PUBLIC",
    "VAPID_SUBJECT",
)
# Everything a mission needs, nothing more: no Actions, no administration.
ALLOWED = {
    "metadata": {"read"},
    "contents": {"read", "write"},
    "pull_requests": {"read", "write"},
    "checks": {"read"},
    "deployments": {"read"},
}
_jwks = jwt.PyJWKClient(ISSUER + "/.well-known/jwks", timeout=10)


class Refused(Exception):
    pass


# ---------------- server side


def verify(authorization):
    """Claims of a genuine worker run, else Refused."""
    raw = authorization.removeprefix("Bearer ")
    try:
        # Read the claims first: a stranger must not trigger a call to GitHub.
        loose = jwt.decode(raw, options={"verify_signature": False})
        if loose.get("iss") != ISSUER or loose.get("aud") != AUDIENCE:
            raise Refused()
        claims = jwt.decode(
            raw,
            _jwks.get_signing_key_from_jwt(raw).key,
            algorithms=["RS256"],
            audience=AUDIENCE,
            issuer=ISSUER,
            options={"require": ["exp", "iat", "iss", "aud"]},
            leeway=30,
        )
    except jwt.PyJWTError:
        raise Refused() from None
    repo = os.getenv("KODO_RUNNER_REPO", "")
    ref = "refs/heads/" + os.getenv("KODO_RUNNER_REF", "main")
    expected = {
        "repository": repo,
        "ref": ref,
        "workflow_ref": f"{repo}/.github/workflows/kodo-worker.yml@{ref}",
        "runner_environment": "github-hosted",
    }
    if (
        not repo
        or any(claims.get(k) != v for k, v in expected.items())
        or claims.get("event_name") not in ("workflow_dispatch", "push")
    ):
        raise Refused()
    return claims


def session():
    return {
        **{k: os.environ[k] for k in SHARED},
        **{k: os.environ[k] for k in OPTIONAL if os.getenv(k)},
    }


def grant(inst, perms, repos):
    """One installation token, limited to what a mission may ask for."""
    from . import scm, store

    known = {
        str(v["installation"])
        for v in store.config("PROJECTS").values()
        if "installation" in v
    }
    if (
        str(inst) not in known
        or not perms
        or any(v not in ALLOWED.get(k, ()) for k, v in perms.items())
        # Without a repository, only the list of repositories may be read.
        or (len(repos or ()) != 1 and perms != {"metadata": "read"})
    ):
        raise Refused()
    return scm.token(inst, perms, repos)


# ---------------- worker side


def active():
    return bool(os.getenv("KODO_BROKER"))


def _identity():
    r = httpx.get(
        os.environ["ACTIONS_ID_TOKEN_REQUEST_URL"],
        params={"audience": AUDIENCE},
        headers={"Authorization": "Bearer " + os.environ["ACTIONS_ID_TOKEN_REQUEST_TOKEN"]},
        timeout=15,
    )  # fmt: skip
    return r.raise_for_status().json()["value"]


def ask(path, body=None):
    for attempt in range(4):
        try:
            r = httpx.post(
                os.environ["KODO_BROKER"].rstrip("/") + "/worker/" + path,
                headers={"Authorization": "Bearer " + _identity()},
                json=body or {},
                timeout=30,
            )
            if r.status_code < 500:
                return r.raise_for_status().json()
        except httpx.TransportError:
            if attempt == 3:
                raise
        time.sleep(2**attempt)
    return r.raise_for_status().json()


def login():
    """Load the shared settings in memory: never on disk, never in the logs."""
    os.environ.update(ask("session"))


def token(inst, perms, repos):
    return ask("token", {"installation": int(inst), "permissions": perms, "repositories": repos})["token"]  # fmt: skip
