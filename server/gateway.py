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

# Every quantifier is bounded: untrusted text of any shape is filtered in linear time.
# Recognisable credentials. Safe to block on: ordinary source code never matches.
PEM = r"-----BEGIN (?:[A-Z0-9]{1,12} ){0,3}PRIVATE KEY(?: BLOCK)?-----"
SECRET = re.compile(
    PEM
    + r"|\b(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_\w{20,}|sk-(?=[\w-]{0,200}\d)[\w-]{20,}|AKIA[A-Z0-9]{16}"
    r"|AIza[\w-]{30,}|AQ\.[\w-]{30,}|xox[baprs]-[\w-]{10,}|sb_secret_[\w-]{10,}|glpat-[\w-]{15,}"
    r"|SG\.[\w-]{16,100}\.[\w-]{16,100}|hooks\.slack\.com/services/[\w/]{20,}"
    r"|GOCSPX-[\w-]{6,}|ya29\.[\w-]{20,}"
    r"|npm_[A-Za-z0-9]{30,}|(?:sk|rk)_(?:live|test)_\w{16,}"
    r"|eyJ[\w-]{10,1000}\.eyJ[\w-]{10,4000}\.[\w-]{10,2000})"
    r"|(?i:AccountKey)=[A-Za-z0-9+/]{40,}={0,2}"
    r"|(?i:authorization)['\"]?[ \t]{0,8}[:=][ \t]{0,8}['\"]?(?i:basic)[ \t]{1,8}[A-Za-z0-9+/]{8,}={0,2}"
    r"|(?i:bearer)[ \t]{1,8}[\w.~+/-]{24,}"
    r"|://[^/\s:@'\"{}$<>]{0,256}:[^/\s@'\"{}$<>]{4,512}@"
)
# A key may sit in a string literal, indented or in a diff: its body never holds
# parentheses or brackets, so the mask cannot swallow neighbouring code.
KEY_BLOCK = re.compile(
    PEM + r"(?:[A-Za-z0-9+/=\s\\\"',:-]{0,5000}?-----END [A-Z0-9 ]{0,40}-----"
    r"|(?:[\s\"'+\\nr]{0,12}[A-Za-z0-9+/=]{20,100})*)"
)
# `password = "literal"` style assignments: masked before leaving, never blocking.
# Covers type annotations, Go `:=` and PHP `=>`.
ASSIGNED = re.compile(
    r"(?i)((?:passw(?:or)?d|passphrase|secret|api[_-]?key|token|private[_-]?key|access[_-]?key|credential"
    r"|(?<![a-z])(?:pass|pwd)(?![a-z]))[\w.-]{0,40}"
    r"['\"]?(?:[ \t]{0,4}:[ \t]{0,4}[\w.\[\]|?]{1,40}(?=[ \t]{0,4}=))?[ \t]{0,16}(?::=|=>|[:=])[ \t]{0,16})"
    r"(?:(['\"])([^'\"\s]{8,200})\2|(?!\$)([^\s'\"(){}\[\],;<>]{8,200})(?=[ \t\r]{0,32}(?:#.*|;[ \t\r]{0,8})?$))",
    re.MULTILINE,
)
# PHP define('DB_PASSWORD', '…'), XML <password>…</password>, a passphrase with spaces.
OTHERS = [
    re.compile(r"(?i)(define\([ \t]{0,8}['\"]\w{0,40}(?:PASS|SECRET|KEY|TOKEN|SALT)\w{0,40}['\"][ \t]{0,8},[ \t]{0,8}['\"])([^'\"\n]{6,200})(?=['\"])"),
    re.compile(r"(?i)(<[\w:.-]{0,40}(?:password|passwd|secret|token|api_?key)[\w:.-]{0,20}>)([^<\s]{6,200})(?=</)"),
    re.compile(r"(?im)^([ \t]{0,16}(?:ENV|ARG)[ \t]{1,8}\w{0,40}(?:PASS|PASSWORD|SECRET|TOKEN|API_KEY)[ \t]{1,8})([^\s$]{6,200})"),
    re.compile(r"(?i)(--(?:password|token|secret|api-key)[ =]['\"]?)([^\s$'\"<{\[-][^\s'\"]{5,200})"),
    re.compile(r"(?i)((?:identified by|password)[ \t]{1,8}')([^'\n]{6,200})(?=')"),
    re.compile(r"(?i)(passphrase['\"]?[ \t]{0,8}[:=][ \t]{0,8}['\"])([^'\"\n]{8,200})(?=['\"])"),
]  # fmt: skip
# generate_token2, tokens.next1
IDENTIFIER = re.compile(r"[A-Za-z]+(?:[_.][A-Za-z]+)+\d{0,2}")
MASK = "[SECRET MASQUÉ]"
KEPT = "[SECRET INCHANGÉ]"
# Default credentials of local databases, not secrets.
DEV_URL = re.compile(
    r"://(\w{0,40}):(?:\1|postgres|password|secret|root|admin|user|test|example|changeme|guest)@"
    r"(?:127\.0\.0\.1|[\w-]{1,60})(?![\w.-])"
)


def _filter(text, found):
    """Mask credentials; each masked value goes through `found`."""

    def block(m):
        for row in re.findall(r"[A-Za-z0-9+/=]{20,}", m[0]):
            found(row)
        return MASK + "\n" * m[0].count("\n")

    def known(m):
        if DEV_URL.match(m.string, m.start()):
            return m[0]
        found(m[0])
        return MASK

    def assigned(m):
        value = m[3] or m[4]
        # `token = user.token` is code, `PASSWORD=hunter` (no spaces) is a setting.
        env_style = re.search(r"\w=$", m[1]) and "." not in value
        if (
            (
                not m[2]
                and not env_style
                and re.fullmatch(r"[A-Za-z_][\w.]*", value)
                and not re.search(r"\d", value)
            )
            or (not m[2] and not env_style and IDENTIFIER.fullmatch(value))
            or (value.isdigit() and re.match(r"(?i)tokens?\W", m[1]))
        ):
            return m[0]
        if MASK not in value:
            found(value)
        quote = m[2] or ""
        return m[1] + quote + MASK + quote

    def other(m):
        found(m[2])
        return m[1] + MASK

    text = SECRET.sub(known, KEY_BLOCK.sub(block, str(text)))
    for pattern in OTHERS:
        text = pattern.sub(other, text)
    return ASSIGNED.sub(assigned, text)


def redact(text):
    """Mask credentials. The number of lines never changes."""
    return _filter(text, lambda value: None)


def secrets(text):
    """The values `redact` masks in this text, longest first."""
    values = set()
    _filter(text or "", values.add)
    return sorted(values, key=len, reverse=True)


def clean(s, known=""):
    """Refuse a credential, except one that `known` (the original file) already holds."""
    known, keys = known or "", []

    def key(m):
        # The header alone, as code that recognises keys has it, or the key itself.
        keys.extend(re.findall(r"[A-Za-z0-9+/=]{40,}", m[0]) or [m[0].split("\n")[0]])
        return ""

    rest = KEY_BLOCK.sub(key, s)
    others = [m[0] for m in SECRET.finditer(rest) if not DEV_URL.match(rest, m.start())]
    if any(value not in known for value in keys + others):
        raise ValueError("Contenu sensible refusé")
    return s


KEY_ROW = re.compile(
    r"[\"'+ ]{0,8}(?:[A-Za-z0-9+/=]+|-----END [A-Z0-9 ]*-----|(?:Proc-Type|DEK-Info): .*)(?:\\[nr])*[\"'+,; ]{0,8}"
)


def stream_filter(emit):
    """Command output arrives in pieces: a key must stay masked across them."""
    inside = 0

    def show(text):
        nonlocal inside
        rows = []
        for row in text.split("\n"):
            if inside and row.strip():
                # Anything that does not look like the body of a key ends it.
                body = KEY_ROW.fullmatch(row.strip()) is not None
                inside = inside - 1 if body and "-----END" not in row else 0
                row = MASK if body else row
            elif not inside and re.search(PEM, row) and "-----END" not in row:
                inside, row = 200, MASK
            rows.append(row)
        emit("\n".join(rows))

    return show


def scrub(o):
    """Text that PostgreSQL and UTF-8 accept: no NUL, no lone surrogate."""
    if isinstance(o, str):
        o = o.replace("\0", "")
        try:
            o.encode()
            return o
        except UnicodeEncodeError:
            return o.encode("utf-16", "surrogatepass").decode("utf-16", "replace")
    if isinstance(o, dict):
        return {scrub(k): scrub(v) for k, v in o.items()}
    return [scrub(v) for v in o] if isinstance(o, list) else o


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
            "generationConfig": {"maxOutputTokens": 32768, "temperature": 0.2},
        }
        if j.get("ask") and float(re.search(r"\d+(?:\.\d+)?", model)[0]) >= 3:
            # Reading and explaining needs little reasoning: answer sooner.
            body["generationConfig"]["thinkingConfig"] = {"thinkingLevel": "LOW"}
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
                if code == 400 and body["generationConfig"].pop("thinkingConfig", None):
                    continue  # a model without this setting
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
            if finish != "STOP" or not any(
                p.get("text") or p.get("functionCall") for p in parts
            ):
                # Never deliver a truncated or filtered answer as a finished one.
                failures.append(f"{model} · réponse incomplète ({finish or 'coupée'})")
                store.event(j["id"], "Gemini · " + failures[-1])
                body["generationConfig"]["maxOutputTokens"] = 65536
                if attempt >= 1:
                    break
                continue
            parts = scrub(parts)
            for p in parts:
                if "functionCall" in p:
                    call = p["functionCall"] or {}
                    args = call.get("args")
                    p["functionCall"] = {
                        **call,
                        "name": str(call.get("name") or "inconnu"),
                        "args": args if isinstance(args, dict) else {},
                    }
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
