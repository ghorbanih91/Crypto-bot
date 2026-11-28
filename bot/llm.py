import os
import requests
from .util import log

GEMINI = os.environ.get("GEMINI_API_KEY", "")
GMODEL = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")
CLAUDE = os.environ.get("ANTHROPIC_API_KEY", "")
CMODEL = os.environ.get("ANTHROPIC_MODEL", "claude-haiku-5-5")
LAST_ERR = [""]
_model = [None]
G = "https://generativelanguage.googleapis.com/v1beta"


def _pick_model():
    """اگر نام مدل قدیمی/نامعتبر بود، از فهرست مدل‌های کلید شما یک مدل flash انتخاب می‌کند."""
    try:
        j = requests.get(f"{G}/models", headers={"x-goog-api-key": GEMINI}, params={"pageSize": 100}, timeout=30).json()
        names = [m["name"].split("/")[-1] for m in j.get("models", []) if "generateContent" in m.get("supportedGenerationMethods", [])]
        flash = [n for n in names if "flash" in n and not any(x in n for x in ("lite", "image", "tts", "live", "thinking", "exp", "audio", "embed", "vision"))]
        return sorted(flash, reverse=True)[0] if flash else (names[0] if names else None)
    except Exception as e:
        LAST_ERR[0] = f"models list: {e}"
        return None


def gemini(prompt, json_mode=False):
    cfg = {"responseMimeType": "application/json"} if json_mode else {}
    for attempt in range(2):
        model = _model[0] or GMODEL
        try:
            r = requests.post(f"{G}/models/{model}:generateContent", headers={"x-goog-api-key": GEMINI, "content-type": "application/json"},
                              json={"contents": [{"parts": [{"text": prompt}]}], "generationConfig": cfg}, timeout=60)
            j = r.json()
        except Exception as e:
            LAST_ERR[0] = f"gemini request: {e}"; return None
        try:
            parts = j["candidates"][0]["content"]["parts"]
            return "".join(p.get("text", "") for p in parts).strip()
        except Exception:
            err = (j.get("error") or {}).get("message") or str(j.get("promptFeedback") or j)[:200]
            LAST_ERR[0] = f"gemini {r.status_code} {model}: {err}"[:250]
            if r.status_code in (400, 404) and attempt == 0:
                m = _pick_model()
                if m and m != model:
                    _model[0] = m; continue
            return None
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
