"""Per-user capabilities. Project policy pins every URL and operation."""

import hashlib
import hmac
import json
import os
import re
import time
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from cryptography.fernet import Fernet
from fastapi import HTTPException

from . import gateway, store


def vault():
    key = os.getenv("KODO_VAULT_KEY")
    return Fernet(
        key.encode()
        if key
        else Path(os.environ["KODO_VAULT_FILE"]).read_bytes().strip()
    )


def service(user, repo, name):
    cfg = store.projects(user).get(repo, {}).get("connections", {}).get(name)
    if not cfg or store.demo():
        raise HTTPException(403, "Connexion non autorisée")
    return cfg


def key(repo, name):
    return "hub/" + repo + "/" + name


def endpoint(url):
    parsed = urlsplit(url)
    if (
        parsed.scheme != "https"
        or parsed.username
        or parsed.fragment
        or not parsed.hostname
        or parsed.query
    ):
        raise ValueError("Endpoint interdit")
    return url


def request(method, url, headers, **kwargs):
    with httpx.stream(
        method,
        endpoint(url),
        headers=headers,
        timeout=10,
        follow_redirects=False,
        **kwargs,
    ) as response:
        response.raise_for_status()
        data = bytearray()
        for block in response.iter_bytes():
            data.extend(block)
            if len(data) > 2000000:
                raise ValueError("Réponse trop longue")
        if not data:
            return {}, response.headers
        if response.headers.get("content-type", "").startswith("text/event-stream"):
            data = next(
                line[5:] for line in data.splitlines() if line.startswith(b"data:")
            )
        return json.loads(bytes(data)), response.headers


def headers(cfg, token):
    if cfg.get("oauth"):
        oauth = cfg["oauth"]
        response, _ = request(
            "POST",
            oauth["token_url"],
            {},
            auth=(oauth["client_id"], token),
            data={"grant_type": "client_credentials", "scope": oauth["scope"]},
        )
        token = response["access_token"]
    if not token:
        return {}
    return {cfg.get("header", "Authorization"): cfg.get("prefix", "Bearer ") + token}


def mcp(cfg, h, method, args):
    h = {**h, "Accept": "application/json, text/event-stream"}

    def rpc(method, args, ident=None):
        body = dict(jsonrpc="2.0", method=method, params=args)
        if ident:
            body["id"] = ident
        data, r = request("POST", cfg["url"], h, json=body)
        if "mcp-session-id" in r:
            h["Mcp-Session-Id"] = r["mcp-session-id"]
        if ident:
            if "result" not in data or data.get("id") != ident:
                raise ValueError("Échec MCP")
            return data["result"]

    result = rpc(
        "initialize",
        {
            "protocolVersion": "2025-06-18",
            "capabilities": {},
            "clientInfo": {"name": "Kodo", "version": "2"},
        },
        1,
    )
    h["MCP-Protocol-Version"] = result["protocolVersion"]
    rpc("notifications/initialized", {})
    return rpc(method, args, 2)


def discover(cfg, h):
    allowed = cfg["read"]
    found = {}
    if cfg["type"] == "mcp":
        for t in mcp(cfg, h, "tools/list", {})["tools"]:
            if (
                t["name"] in allowed
                and t.get("annotations", {}).get("readOnlyHint") is True
            ):
                found[t["name"]] = t["inputSchema"]
    elif cfg["type"] == "openapi":
        doc, _ = request("GET", cfg["url"], h)
        for path, actions in doc["paths"].items():
            op = actions.get("get", {})
            name = op.get("operationId")
            if name in allowed and allowed[name]["path"] == path:
                found[name] = op.get("parameters", [])
    elif cfg["type"] == "rest":
        for name, rule in allowed.items():
            request("GET", rule["url"], h, params=rule.get("params", {}))
            found[name] = rule.get("schema", {})
    else:
        raise ValueError("Protocole non pris en charge")
    if not found:
        raise ValueError("Aucune capacité autorisée")
    return found


def connect(user, repo, name, url, token, disconnect=False):
    cfg = service(user, repo, name)
    ident = key(repo, name)
    if disconnect:
        store.save_setting(user, ident, None)
        return {}
    if url != cfg["url"]:
        raise HTTPException(403, "Endpoint non autorisé pour ce dépôt")
    try:
        sealed = vault().encrypt(token.encode()).decode()
        caps = discover(cfg, headers(cfg, token))
        # Never persist arbitrary examples/defaults from a remote schema.
        public = {
            k: {
                "fields": list(v.get("properties", {}))
                if isinstance(v, dict)
                else [x.get("name") for x in v]
            }
            for k, v in caps.items()
        }
        store.save_setting(
            user, ident, dict(sealed=sealed, policy=fingerprint(cfg), tools=public)
        )
        return public
    except Exception:
        raise HTTPException(
            422, "Vérifiez l’accès, les outils autorisés et la configuration du coffre"
        ) from None


def fingerprint(cfg):
    return hashlib.sha256(json.dumps(cfg, sort_keys=True).encode()).hexdigest()


def listing(user, repo):
    result = []
    for name, cfg in store.projects(user)[repo].get("connections", {}).items():
        saved = store.setting(user, key(repo, name)) or {}
        result.append(
            dict(
                name=name,
                url=cfg["url"],
                type=cfg["type"],
                tools=saved.get("tools", {})
                if saved.get("policy") == fingerprint(cfg)
                else {},
            )
        )
    return result


def check(user, repo, name, cfg):
    """Live state of a saved connection."""
    spec = cfg["connections"][name]
    saved = store.setting(user, key(repo, name))

    def item(state, detail):
        return {
            "id": key(repo, name),
            "label": f"{name} · {repo}",
            "state": state,
            "detail": detail,
            "checked": int(time.time()),
        }

    if not saved:
        return item("DISCONNECTED", "Aucune clé enregistrée")
    if saved["policy"] != fingerprint(spec):
        return item("EXPIRED", "Politique modifiée : reconnectez le service")
    try:
        token = vault().decrypt(saved["sealed"].encode()).decode()
        return item(
            "CONNECTED", f"{len(discover(spec, headers(spec, token)))} lecture(s)"
        )
    except httpx.HTTPStatusError as e:
        code = e.response.status_code
        state = {401: "EXPIRED", 403: "INSUFFICIENT_PERMISSIONS"}.get(code, "ERROR")
        return item(state, f"HTTP {code}")
    except Exception as e:
        return item("ERROR", type(e).__name__)


def context(j, cfg):
    facts = {}
    for service_name, spec in cfg.get("connections", {}).items():
        if service_name not in j.get("services", []):
            continue
        saved = store.setting(j["owner"], key(j["repo"], service_name))
        if not saved or saved["policy"] != fingerprint(spec):
            raise ValueError("Connexion expirée")
        for tool in saved["tools"]:
            rule = spec["read"][tool]
            if not any(
                w.lower() in j["prompt"].lower() for w in rule.get("keywords", [])
            ):
                continue
            with store.action(j["id"], "service", service_name + " · " + tool) as out:
                h = headers(spec, vault().decrypt(saved["sealed"].encode()).decode())
                if spec["type"] == "mcp":
                    r = mcp(
                        spec,
                        h,
                        "tools/call",
                        {"name": tool, "arguments": rule.get("params", {})},
                    )
                    if r.get("isError"):
                        raise ValueError("Erreur MCP")
                    raw = r["structuredContent"]
                else:
                    raw, _ = request(
                        "GET", rule["url"], h, params=rule.get("params", {})
                    )
                facts[service_name + "/" + tool] = {
                    k: raw[k]
                    for k in rule["fields"]
                    if k in raw and isinstance(raw[k], (int, float, bool, str))
                }
                gateway.clean(json.dumps(facts))
                out["proof"] = (
                    str(len(facts[service_name + "/" + tool])) + " champs autorisés"
                )
                if len(facts) >= 3:
                    return facts
    return facts


def webhook(name, stamp, signature, body):
    cfg = json.loads(os.getenv("KODO_WEBHOOKS", "{}")).get(name)
    if (
        not cfg
        or not re.fullmatch(r"\d{10}", stamp)
        or abs(time.time() - int(stamp)) > 300
    ):
        raise HTTPException(403)
    expected = hmac.new(
        Path(cfg["file"]).read_bytes().strip(),
        stamp.encode() + b"." + body,
        hashlib.sha256,
    ).hexdigest()
    if not hmac.compare_digest(expected, signature):
        raise HTTPException(403)
    if not store.queue().set("kodo:webhook:" + expected, 1, nx=True, ex=610):
        raise HTTPException(409)
    try:
        data = json.loads(body)
        data["job"], data["sha"], data["state"]
    except (ValueError, KeyError, TypeError):
        raise HTTPException(422) from None
    j = store.get(str(data["job"]))
    if (
        not j
        or j["repo"] != cfg["repo"]
        or data["sha"] not in [s for s in (j.get("sha"), j.get("merged_sha")) if s]
        or data["state"] not in ("pending", "success", "failure")
    ):
        raise HTTPException(422)
    store.trace(
        j["id"],
        "deployment",
        name,
        {"pending": "pending", "success": "completed", "failure": "failed"}[
            data["state"]
        ],
        proof=data["sha"],
    )
    return {"ok": True}
