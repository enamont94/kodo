import base64
import io
import json
import os
import subprocess
from urllib.parse import urlsplit

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import HTTPException

from . import gateway, store


def screenshot(raw):
    from PIL import Image

    if len(raw) > 3000000:
        raise HTTPException(413, "Image de 3 Mo maximum")
    try:
        with Image.open(io.BytesIO(raw), formats=["PNG", "JPEG", "WEBP"]) as img:
            if img.width * img.height > 10000000:
                raise ValueError()
            buf = io.BytesIO()
            img.convert("RGB").save(buf, format="PNG")
        text = (
            subprocess.run(
                ["tesseract", "stdin", "stdout", "-l", os.getenv("OCR_LANG", "eng")],
                input=buf.getvalue(),
                capture_output=True,
                timeout=12,
                check=True,
            )
            .stdout.decode()
            .strip()
        )
        if not text or gateway.SECRET.search(text):
            raise ValueError()
        return {"text": text[:12000]}
    except Exception:
        raise HTTPException(
            422, "Capture illisible, sensible ou OCR indisponible"
        ) from None


def vapid():
    """Web Push key pair: from the environment, else generated once and stored
    server-side (schema closed to PostgREST), so notifications need no setup."""
    if os.getenv("VAPID_PRIVATE_KEY") and os.getenv("VAPID_PUBLIC"):
        return {
            "private": os.environ["VAPID_PRIVATE_KEY"],
            "public": os.environ["VAPID_PUBLIC"],
        }
    pair = store.setting("system", "vapid")
    if not pair:
        key = ec.generate_private_key(ec.SECP256R1())
        private = key.private_numbers().private_value.to_bytes(32, "big")
        public = key.public_key().public_bytes(
            serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
        )
        pair = {
            k: base64.urlsafe_b64encode(v).decode().rstrip("=")
            for k, v in (("private", private), ("public", public))
        }
        store.add_setting("system", "vapid", pair)
        pair = store.setting("system", "vapid")  # another instance may have won
    return pair


def public_key():
    return vapid()["public"]


def subscribe(user, subscription):
    if store.demo():
        raise HTTPException(409, "Notifications indisponibles en démo")
    if subscription:
        keys = subscription.get("keys")
        try:
            url = urlsplit(str(subscription.get("endpoint", "")))
            port = url.port
        except ValueError:
            raise HTTPException(422, "Adresse push invalide") from None
        host = url.hostname or ""
        if (
            url.scheme != "https"
            or port
            or url.username
            or not (
                host
                in {
                    "fcm.googleapis.com",
                    "updates.push.services.mozilla.com",
                    "web.push.apple.com",
                }
                or host.endswith(".notify.windows.com")
            )
            or not isinstance(keys, dict)
            or not all(
                isinstance(keys.get(k), str) and keys[k] for k in ("auth", "p256dh")
            )
        ):
            raise HTTPException(422, "Service push non autorisé")
    store.save_setting(user, "push", subscription or None)
    return {"ok": True}


def notify(j, state):
    try:
        sub = store.setting(j["owner"], "push")
        if sub:
            from pywebpush import webpush

            webpush(
                subscription_info=sub,
                data=json.dumps({"id": j["id"], "state": state}),
                vapid_private_key=vapid()["private"],
                vapid_claims={
                    "sub": os.getenv(
                        "VAPID_SUBJECT", os.getenv("WEB_ORIGIN", "https://github.com")
                    )
                },
                ttl=86400,
                timeout=5,
            )
    except Exception:
        store.event(j["id"], "Notification non remise")
