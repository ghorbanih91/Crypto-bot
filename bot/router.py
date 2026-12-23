import time
from . import telegram as tg
from .events import add_event
from .util import log

MSGMAP = {}          # {شناسهٔ سیگنال: {chat: message_id}} برای پاسخ دادن نتیجه به همان پیام
OUTBOX = []          # صف ارسال: پیام‌ها پشت سر هم و با فاصله فرستاده می‌شوند
_last_send = [0.0]


def targets(S, feature):
    chans = list(S["channels"].keys())
    r = S["routes"].get(feature, ["all"])
    t = chans if "all" in r else [c for c in r if c in S["channels"]]
    return t or [str(a) for a in tg.ADMINS]


def decorate(S, feature, text):
    """هشتگ و امضای قابل تنظیم را به انتهای پیام اضافه می‌کند."""
    t = S.get("texts", {})
    extra = [tg.esc(x.strip()) for x in (t.get("tag_" + feature, ""), t.get("footer", "")) if x and x.strip()]
    return text + ("\n\n" + "\n".join(extra) if extra else "")


def publish(S, feature, text, image=None, etype=None, title="", symbol=None, data=None, plain="", key=None, reply_to=None, silent=False):
    """پیام را در صف می‌گذارد (و در فید اپ ثبت می‌کند). اگر ویژگی خاموش باشد کاری نمی‌کند."""
    if not S["features"].get(feature, True) or silent:
        return False
    gold = etype in ("gold_signal", "gold_update")
    if S["features"].get("app_feed", True) and etype and (not gold or int(S["params"].get("gold_app_feed", 0))):
        e = add_event(etype, title, plain or text, symbol, data, image)
        try:
            from . import remote
            remote.ping_events([e])                        # ارسال مستقیم خود رویداد به سایت (بدون انتظار برای GitHub)
            remote.kick()                                  # push فید به ریپو، هم‌زمان
        except Exception as ex:
            log.warning("kick: %s", ex)
        if etype in ("signal", "signal_update", "gold_signal", "gold_update"):                   # پوش FCM به نصب‌های اپ
            from . import push
            d_ = data or {}
            mlab = {"v3": "C", "v4": "D", "vg": "G"}.get(d_.get("model"))
            push.notify(title or "signal", (plain or text)[:200], mlab, dict(type=etype, symbol=symbol or "", status=d_.get("status") or "", id=d_.get("id") or ""),
                        topics=(["gold"] if gold else None))
        topic = str(S["params"].get("ntfy_topic", "") or "").strip()
        if topic and etype in ("signal", "signal_update"):        # پوش فوری روی گوشی (برنامهٔ رایگان ntfy)؛ مستقل از اپ و ریپو
            try:
                import requests
                requests.post("https://ntfy.sh/", json=dict(topic=topic, title=title or "signal", message=(plain or text)[:900], tags=[etype]), timeout=5)
            except Exception as ex:
                log.warning("ntfy: %s", ex)
    text = decorate(S, feature, text)
    for chat in targets(S, feature):
        OUTBOX.append(dict(chat=chat, text=text, image=image, key=key, reply_to=reply_to))
    return True


def drain(gap, flush=False, max_wait=240):
    """یک پیام از صف می‌فرستد (یا اگر flush باشد، همه را با فاصله)."""
    t0 = time.time()
    while OUTBOX:
        wait = gap - (time.time() - _last_send[0])
        if wait > 0:
            if not flush or time.time() - t0 + wait > max_wait:
                return
            time.sleep(wait)
        m = OUTBOX.pop(0)
        _last_send[0] = time.time()
        rp = MSGMAP.get(m["reply_to"], {}).get(m["chat"]) if m.get("reply_to") else None
        try:
            res = tg.send_photo(m["chat"], m["image"], m["text"], reply_to=rp) if m["image"] else tg.send(m["chat"], m["text"], reply_to=rp)
            if m.get("key") and isinstance(res, dict) and res.get("message_id"):
                MSGMAP.setdefault(m["key"], {})[m["chat"]] = res["message_id"]
        except Exception as e:
            log.warning("send to %s failed: %s", m["chat"], e)
        if not flush:
            return
