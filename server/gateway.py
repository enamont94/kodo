"""Gemini access (free tier) and the secret filter applied to everything that leaves Kodo."""

import json
import os
import re
import time
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import httpx

from . import store

# --- Secret filter -----------------------------------------------------------

# Recognisable credentials. Safe to block on: ordinary source code never matches.
SECRET = re.compile(
    r"-----BEGIN [^\n]*PRIVATE KEY"
    r"|\b(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_\w{20,}|sk-[\w-]{20,}|AKIA[A-Z0-9]{16}"
    r"|AIza[\w-]{30,}|AQ\.[\w-]{30,}|xox[baprs]-[\w-]{10,}|sb_secret_[\w-]{10,}|glpat-[\w-]{15,}"
    r"|npm_[A-Za-z0-9]{30,}|(?:sk|rk)_(?:live|test)_\w{16,}"
    r"|eyJ[\w-]{10,}\.eyJ[\w-]{10,}\.[\w-]{10,})"
    r"|(?i:bearer)\s+[\w.~+/-]{24,}"
    r"|://[^/\s:@'\"{}$<>]+:[^/\s@'\"{}$<>]{4,}@"
)
# `password = "literal"` style assignments: masked before leaving, never blocking.
ASSIGNED = re.compile(
    r"(?i)([\w.-]*(?:passw(?:or)?d|passphrase|secret|api[_-]?key|token|private[_-]?key|access[_-]?key|credential)[\w.-]*"
    r"['\"]?\s*[:=]\s*)(?:(['\"])([^'\"\s]{8,})\2|([^\s'\"(){}\[\],;<>$]{8,})(?=\s*$))",
    re.MULTILINE,
)
MASK = "[SECRET MASQUÉ]"


def redact(text):
    text = re.sub(
        r"-----BEGIN [^\n]*PRIVATE KEY.*?(?:-----END [^\n]*-----|\Z)",
        MASK,
        str(text),
        flags=re.DOTALL,
    )
    text = SECRET.sub(MASK, text)

    def mask(m):
        value = m[3] or m[4]
        # `token = user.token` is code, `PASSWORD=hunter` (no spaces) is a setting.
        env_style = re.search(r"\w=$", m[1]) and "." not in value
        if (
            not m[2]
            and not env_style
            and re.fullmatch(r"[A-Za-z_][\w.]*", value)
            and not re.search(r"\d", value)
        ):
            return m[0]
        quote = m[2] or ""
        return m[1] + quote + MASK + quote

    return ASSIGNED.sub(mask, text)


def clean(s):
    if SECRET.search(s):
        raise ValueError("Contenu sensible refusé")
    return s


# --- Gemini ------------------------------------------------------------------


def base():
    return os.getenv(
        "GEMINI_BASE", "https://generativelanguage.googleapis.com/v1beta"
    ).rstrip("/")


class Quota(RuntimeError):
    """Free quota exhausted: the mission is suspended, never moved to a paid model."""

    def __init__(self, resume_at, reason="Quota gratuit Gemini épuisé"):
        super().__init__(reason)
        self.resume_at = int(resume_at)


def next_reset():
    """Gemini daily quotas reset at midnight Pacific time."""
    now = datetime.now(ZoneInfo("America/Los_Angeles"))
    day = (now + timedelta(days=1)).replace(hour=0, minute=5, second=0, microsecond=0)
    return int(day.timestamp())


_catalog: dict = {}


def models(ttl=600):
    """Stable Flash models this key can really use, newest first, Lite as fallback."""
    key = os.environ["GEMINI_API_KEY"]
    hit = _catalog.get(key)
    if hit and time.time() - hit[0] < ttl:
        return hit[1]
    names, params = set(), {"pageSize": 200}
    for _ in range(5):
        page = (
            httpx.get(
                base() + "/models",
                headers={"x-goog-api-key": key},
                params=params,
                timeout=10,
            )
            .raise_for_status()
            .json()
        )
        for m in page.get("models", []):
            name = m.get("name", "").removeprefix("models/")
            if "generateContent" in m.get(
                "supportedGenerationMethods", []
            ) and re.fullmatch(r"gemini-\d+(?:\.\d+)?-flash(?:-lite)?", name):
                names.add(name)
        if not page.get("nextPageToken"):
            break
        params["pageToken"] = page["nextPageToken"]
    wanted = os.getenv("GEMINI_MODEL", "")

    def rank(n):
        version = float(re.search(r"\d+(?:\.\d+)?", n)[0])
        return (n != wanted, n.endswith("-lite"), -version)

    found = sorted(names, key=rank)
    if not found:
        raise RuntimeError("Aucun modèle Gemini Flash stable accessible avec cette clé")
    _catalog[key] = (time.time(), found)
    return found


def daily_limit():
    return int(os.getenv("KODO_DAILY_CALLS", "250"))


def _day():
    return "kodo:gemini:" + datetime.now(ZoneInfo("America/Los_Angeles")).strftime(
        "%Y%m%d"
    )


def usage():
    return {"used": int(store.queue().get(_day()) or 0), "limit": daily_limit()}


def _count():
    q = store.queue()
    n = q.incr(_day())
    q.expire(_day(), 90000)
    if n > daily_limit():
        raise Quota(next_reset(), "Plafond quotidien d’appels Gemini de Kodo atteint")


def _delay(error):
    for d in error.get("details", []):
        m = re.fullmatch(r"([\d.]+)s", str(d.get("retryDelay", "")))
        if m:
            return float(m[1])
    return 10.0


def _daily(error):
    return any(
        "PerDay" in str(v.get("quotaId", ""))
        for d in error.get("details", [])
        for v in d.get("violations", [])
    )


def _portable(contents):
    """Thought signatures belong to one model. Use the documented neutral value for another."""
    out = json.loads(json.dumps(contents))
    for c in out:
        for p in c.get("parts", []):
            if "thoughtSignature" in p:
                if "functionCall" in p:
                    p["thoughtSignature"] = "skip_thought_signature_validator"
                else:
                    del p["thoughtSignature"]
    return out


def _stream(model, body, on_text, guard):
    parts, usage_, finish, text = [], {}, None, ""
    with httpx.stream(
        "POST",
        f"{base()}/models/{model}:streamGenerateContent",
        params={"alt": "sse"},
        headers={"x-goog-api-key": os.environ["GEMINI_API_KEY"]},
        json=body,
        timeout=httpx.Timeout(90, connect=10),
    ) as r:
        if r.status_code != 200:
            r.read()
            r.raise_for_status()
        for line in r.iter_lines():
            guard()
            if not line.startswith("data:"):
                continue
            chunk = json.loads(line[5:])
            usage_ = chunk.get("usageMetadata") or usage_
            if chunk.get("promptFeedback", {}).get("blockReason"):
                raise RuntimeError("Demande bloquée par les filtres Gemini")
            for cand in chunk.get("candidates", [])[:1]:
                finish = cand.get("finishReason") or finish
                for p in cand.get("content", {}).get("parts", []):
                    if p.get("text") and not p.get("thought"):
                        text += p["text"]
                        on_text(text)
                    last = parts[-1] if parts else None
                    if last and set(last) == {"text"} and set(p) == {"text"}:
                        last["text"] += p["text"]
                    else:
                        parts.append(p)
    return parts, usage_, finish


def generate(j, system, contents, tools, guard, on_text=lambda t: None):
    """One model turn. Returns (parts, model, tokens). Free Flash models only."""
    failures = []
    for model in models():
        out = "kodo:model:" + model + ":out"
        if store.queue().get(out):
            continue
        body = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": contents
            if j.get("provider") in (None, model)
            else _portable(contents),
            "generationConfig": {"maxOutputTokens": 16384, "temperature": 0.2},
        }
        if tools:
            body["tools"] = [{"functionDeclarations": tools}]
        for attempt in range(4):
            guard()
            _count()
            j["calls"] = j.get("calls", 0) + 1
            try:
                parts, used, finish = _stream(model, body, on_text, guard)
            except httpx.HTTPStatusError as e:
                code = e.response.status_code
                try:
                    error = e.response.json()
                    error = (error[0] if isinstance(error, list) else error)["error"]
                except (ValueError, KeyError, IndexError, TypeError):
                    error = {}
                failures.append(f"{model} · HTTP {code}")
                store.event(j["id"], f"Gemini · {model} · HTTP {code}")
                if code in (400, 401, 403):
                    raise RuntimeError(
                        "Clé Gemini refusée. Vérifiez GEMINI_API_KEY."
                        if code != 400 or "API key" in str(error.get("message"))
                        else "Requête refusée par Gemini (HTTP 400)."
                    ) from None
                if code == 429:
                    wait = _delay(error)
                    if _daily(error):
                        store.queue().set(
                            out, 1, ex=max(60, next_reset() - int(time.time()))
                        )
                        break
                    if wait > 40 or attempt >= 2:
                        store.queue().set(out, 1, ex=int(min(wait, 300)) + 5)
                        break
                    _sleep(wait + 1, guard)
                    continue
                if code == 404 or attempt >= 2:
                    break
                _sleep(2 ** (attempt + 1), guard)
                continue
            except httpx.TransportError as e:
                failures.append(f"{model} · {type(e).__name__}")
                store.event(j["id"], f"Gemini · {model} · {type(e).__name__}")
                if attempt >= 2:
                    break
                _sleep(2 ** (attempt + 1), guard)
                continue
            if not any(p.get("text") or p.get("functionCall") for p in parts):
                failures.append(f"{model} · réponse vide ({finish})")
                if attempt >= 1:
                    break
                continue
            j["provider"] = model
            tokens = int(used.get("totalTokenCount") or 0)
            j["tokens"] = j.get("tokens", 0) + tokens
            return parts, model, tokens
    ttl = [
        t
        for t in (store.queue().ttl("kodo:model:" + m + ":out") for m in models())
        if t and t > 0
    ]
    if ttl:
        raise Quota(time.time() + min(ttl))
    raise RuntimeError("Gemini indisponible · " + " ; ".join(failures[-3:]))


def _sleep(seconds, guard):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        guard()
        time.sleep(min(1, max(0, end - time.monotonic())))
