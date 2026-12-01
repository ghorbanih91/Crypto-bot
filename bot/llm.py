import os
import time
import requests
from .util import log

GEMINI = os.environ.get("GEMINI_API_KEY", "")
GMODEL = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")
CLAUDE = os.environ.get("ANTHROPIC_API_KEY", "")
CMODEL = os.environ.get("ANTHROPIC_MODEL", "claude-haiku-5-5")
LAST_ERR = [""]
_model = [None]
G = "https://generativelanguage.googleapis.com/v1beta"


PREF = ["gemini-2.5-flash", "gemini-2.0-flash", "gemini-flash-latest", "gemini-2.5-flash-lite", "gemini-2.0-flash-lite", "gemini-1.5-flash"]
BAD_WORDS = ("preview", "exp", "omni", "thinking", "image", "tts", "live", "audio", "vision", "embed", "robotics", "computer")
_avail = [None]
_bad = {}          # مدل → زمان آزاد شدن (بعد از 429 یا 404)


def _available():
    if _avail[0] is None:
        try:
            j = requests.get(f"{G}/models", headers={"x-goog-api-key": GEMINI}, params={"pageSize": 200}, timeout=30).json()
            _avail[0] = {m["name"].split("/")[-1] for m in j.get("models", []) if "generateContent" in m.get("supportedGenerationMethods", [])}
        except Exception as e:
            LAST_ERR[0] = f"models list: {e}"
            _avail[0] = set()
    return _avail[0]


def _candidates():
    """مدل‌های پایدار flash به ترتیب اولویت؛ مدل‌های preview/omni (که سهمیهٔ رایگان ندارند) حذف می‌شوند."""
    av = _available()
    first = [GMODEL] if os.environ.get("GEMINI_MODEL") else []
    order = first + PREF
    out = [m for m in order if (not av or m in av) and _bad.get(m, 0) < time.time()]
    out += [n for n in sorted(av, reverse=True) if "flash" in n and not any(w in n for w in BAD_WORDS) and n not in out and _bad.get(n, 0) < time.time()]
    return out


def gemini(prompt, json_mode=False):
    cfg = {"temperature": 0.2}
    if json_mode:
        cfg["responseMimeType"] = "application/json"
    errs = []
    for model in _candidates()[:4]:
        try:
            r = requests.post(f"{G}/models/{model}:generateContent", headers={"x-goog-api-key": GEMINI, "content-type": "application/json"},
                              json={"contents": [{"parts": [{"text": prompt}]}], "generationConfig": cfg}, timeout=60)
            j = r.json()
        except Exception as e:
            errs.append(f"{model}: {e}"); continue
        try:
            parts = j["candidates"][0]["content"]["parts"]
            return "".join(p.get("text", "") for p in parts).strip()
        except Exception:
            err = (j.get("error") or {}).get("message") or str(j.get("promptFeedback") or j)[:160]
            errs.append(f"{r.status_code} {model}: {err[:90]}")
            if r.status_code in (404, 400):
                _bad[model] = time.time() + 86400
            elif r.status_code == 429:
                _bad[model] = time.time() + 900          # سهمیه تمام شده: ۱۵ دقیقه سراغ مدل بعدی برو
    LAST_ERR[0] = " | ".join(errs)[:300] or "gemini: مدلی در دسترس نیست"
    return None


def claude(prompt, max_tokens=500):
    try:
        r = requests.post("https://api.anthropic.com/v1/messages",
                          headers={"x-api-key": CLAUDE, "anthropic-version": "2023-06-01", "content-type": "application/json"},
                          json={"model": CMODEL, "max_tokens": max_tokens, "messages": [{"role": "user", "content": prompt}]}, timeout=60)
        return r.json()["content"][0]["text"].strip()
    except Exception as e:
        LAST_ERR[0] = f"claude: {e}"[:250]
        return None


def ask(prompt, json_mode=False):
    """متن از Gemini (اولویت) یا Claude؛ بدون کلید یا در صورت خطا None (علت در LAST_ERR)."""
    out = None
    if GEMINI:
        out = gemini(prompt, json_mode)
    if out is None and CLAUDE:
        out = claude(prompt)
    if out is None and not (GEMINI or CLAUDE):
        LAST_ERR[0] = "کلید GEMINI_API_KEY تنظیم نشده"
    return out
