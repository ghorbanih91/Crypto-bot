"""پوش فوری به همهٔ نصب‌های اپ با Firebase Cloud Messaging (اختیاری؛ فقط وقتی متغیر محیطی FCM_SERVICE_ACCOUNT تنظیم باشد).
هر سیگنال/نتیجه به موضوع‌های `signals` و `model_C` / `model_D` ارسال می‌شود؛ اپ باید در همین موضوع‌ها Subscribe کند."""
import json, os, threading
import requests
from .util import log

_creds = [None]


def _token():
    from google.oauth2 import service_account
    from google.auth.transport.requests import Request
    info = json.loads(os.environ["FCM_SERVICE_ACCOUNT"])
    c = _creds[0]
    if c is None:
        c = _creds[0] = service_account.Credentials.from_service_account_info(info, scopes=["https://www.googleapis.com/auth/firebase.messaging"])
    if not c.valid:
        c.refresh(Request())
    return c.token, info["project_id"]


def _send(title, body, topics, data):
    try:
        tok, pid = _token()
        for t in topics:
            msg = {"message": {"topic": t, "notification": {"title": title[:80], "body": body[:240]}, "data": {k: str(v) for k, v in data.items()},
                               "android": {"priority": "HIGH", "notification": {"channel_id": "signals", "sound": "default"}}, "apns": {"headers": {"apns-priority": "10"}}}}
            r = requests.post(f"https://fcm.googleapis.com/v1/projects/{pid}/messages:send", headers={"Authorization": "Bearer " + tok}, json=msg, timeout=10)
            if r.status_code != 200:
                log.warning("fcm %s: %s %s", t, r.status_code, r.text[:120])
    except Exception as e:
        log.warning("fcm: %s", e)


def notify(title, body, model=None, data=None, topics=None):
    """بدون مسدود کردن بات (ترد جداگانه)."""
    if not os.environ.get("FCM_SERVICE_ACCOUNT"):
        return
    topics = topics or (["signals"] + ([f"model_{model}"] if model else []))
    threading.Thread(target=_send, args=(title, body, topics, data or {}), daemon=True).start()
