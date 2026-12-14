import io
import os
import subprocess
from urllib.parse import urlsplit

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


def subscribe(user, subscription):
    if not os.getenv("VAPID_PRIVATE_FILE") or store.demo():
        raise HTTPException(409, "Push non configuré")
    if subscription:
        url = urlsplit(subscription.get("endpoint", ""))
        if (
            url.scheme != "https"
            or url.netloc
            not in {
                "fcm.googleapis.com",
                "updates.push.services.mozilla.com",
                "web.push.apple.com",
            }
            or not subscription.get("keys", {}).get("auth")
        ):
            raise HTTPException(422, "Service push non autorisé")
    store.save_setting(user, "push", subscription)
    return {"ok": True}


def notify(j, state):
    if not os.getenv("VAPID_PRIVATE_FILE"):
        return
    try:
        sub = store.setting(j["owner"], "push")
        if sub:
            import json

            from pywebpush import webpush

            webpush(
                subscription_info=sub,
                data=json.dumps({"id": j["id"], "state": state}),
                vapid_private_key=os.environ["VAPID_PRIVATE_FILE"],
                vapid_claims={"sub": os.environ["VAPID_SUBJECT"]},
                timeout=5,
            )
    except Exception:
        store.event(j["id"], "Notification non remise")
