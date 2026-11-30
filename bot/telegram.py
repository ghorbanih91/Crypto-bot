import html, json, os
import requests
from .util import log

TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
ADMINS = {int(x) for x in os.environ.get("ADMIN_IDS", "").replace(" ", "").split(",") if x.strip().lstrip("-").isdigit()}


def api(method, files=None, timeout=60, **params):
    for k, v in list(params.items()):
        if isinstance(v, (dict, list)):
            params[k] = json.dumps(v, ensure_ascii=False)
    r = requests.post(f"https://api.telegram.org/bot{TOKEN}/{method}", data=params, files=files, timeout=timeout)
    j = r.json()
    if not j.get("ok"):
        raise RuntimeError(f"{method}: {j.get('description')}")
    return j["result"]


esc = html.escape


import re as _re


def _plain(t):
    return html.unescape(_re.sub(r"<[^>]+>", "", t))


def send(chat, text, markup=None, reply_to=None):
    p = dict(chat_id=chat, text=text[:4000], parse_mode="HTML", disable_web_page_preview=True)
    if reply_to:
        p.update(reply_to_message_id=reply_to, allow_sending_without_reply=True)
    if markup:
        p["reply_markup"] = markup
    try:
        return api("sendMessage", **p)
    except RuntimeError as e:
        if "parse entities" not in str(e):
            raise
        p.pop("parse_mode"); p["text"] = _plain(text)[:4000]
        return api("sendMessage", **p)


def send_photo(chat, path, caption="", reply_to=None):
    rp = dict(reply_to_message_id=reply_to, allow_sending_without_reply=True) if reply_to else {}
    with open(path, "rb") as f:
        if len(caption) <= 1000:
            try:
                return api("sendPhoto", files={"photo": f}, chat_id=chat, caption=caption, parse_mode="HTML", **rp)
            except RuntimeError as e:
                if "parse entities" not in str(e):
                    raise
                f.seek(0)
                return api("sendPhoto", files={"photo": f}, chat_id=chat, caption=_plain(caption)[:1000], **rp)
        ph = api("sendPhoto", files={"photo": f}, chat_id=chat, **rp)
    send(chat, caption, reply_to=ph.get("message_id"))
    return ph


def edit(chat, mid, text, markup=None):
    p = dict(chat_id=chat, message_id=mid, text=text, parse_mode="HTML")
    if markup:
        p["reply_markup"] = markup
    try:
        api("editMessageText", **p)
    except RuntimeError as e:
        if "not modified" not in str(e):
            log.warning("edit: %s", e)


def updates(offset, timeout=25):
    r = requests.post(f"https://api.telegram.org/bot{TOKEN}/getUpdates",
                      data=dict(offset=offset, timeout=timeout,
                                allowed_updates=json.dumps(["message", "callback_query", "my_chat_member"])),
                      timeout=timeout + 15)
    return r.json().get("result", [])
