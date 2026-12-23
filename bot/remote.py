"""همگام‌سازی تنظیمات با پنل وب از طریق فایل data/settings.json در ریپو (با فیلد _rev)."""
import base64, json, os, threading, time
import requests
from .util import log

API = "https://api.github.com/repos/{}/contents/data/settings.json"


def _h(raw=False):
    h = {"Accept": "application/vnd.github.raw+json" if raw else "application/vnd.github+json"}
    if os.environ.get("GITHUB_TOKEN"):
        h["Authorization"] = f"Bearer {os.environ['GITHUB_TOKEN']}"
    return h


def enabled():
    return bool(os.environ.get("GITHUB_REPOSITORY") and os.environ.get("GITHUB_TOKEN"))


def get_settings():
    try:
        r = requests.get(API.format(os.environ["GITHUB_REPOSITORY"]), headers=_h(True), timeout=20)
        return r.json() if r.ok else None
    except Exception as e:
        log.warning("remote get: %s", e)
        return None


def put_settings(S):
    """تغییرات پنل تلگرام را به ریپو می‌فرستد تا پنل وب هم ببیند."""
    url = API.format(os.environ["GITHUB_REPOSITORY"])
    try:
        sha = None
        r = requests.get(url, headers=_h(), timeout=20)
        if r.ok:
            sha = r.json().get("sha")
        body = {"message": "settings (telegram panel)",
                "content": base64.b64encode(json.dumps(S, ensure_ascii=False, indent=1).encode()).decode()}
        if sha:
            body["sha"] = sha
        requests.put(url, headers=_h(), json=body, timeout=20)
    except Exception as e:
        log.warning("remote put: %s", e)


import hashlib
from .util import ROOT

TRACK = ("data/state.json", "data/events.json", "docs/events.json", "docs/stats.json")


def _ref():
    return os.environ.get("GITHUB_REF_NAME", "main")


def _repo():
    return os.environ["GITHUB_REPOSITORY"]


def get_file(path):
    """محتوای فایل را مستقیم از ریپو می‌خواند (بدون وابستگی به checkout که ممکن است قدیمی باشد)."""
    try:
        r = requests.get(f"https://api.github.com/repos/{_repo()}/contents/{path}", params={"ref": _ref()}, headers=_h(True), timeout=30)
        return r.content if r.status_code == 200 else None
    except Exception as e:
        log.warning("get_file %s: %s", path, e)
        return None


def pull_state():
    """آخرین وضعیت را از ریپو می‌گیرد. (ران زنجیره‌ای با SHA قدیمی checkout می‌شود؛ این مشکل را حل می‌کند.)"""
    got = []
    for rel in TRACK[:3]:
        data = get_file(rel)
        if data:
            p = ROOT / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(data)
            got.append(rel)
    return got


def _tree():
    r = requests.get(f"https://api.github.com/repos/{_repo()}/git/trees/{_ref()}", params={"recursive": 1}, headers=_h(), timeout=40)
    j = r.json()
    return {t["path"]: t["sha"] for t in j.get("tree", []) if t.get("type") == "blob"}


def _put(path, data, sha, msg="bot data"):
    body = {"message": msg, "content": base64.b64encode(data).decode(), "branch": _ref()}
    if sha:
        body["sha"] = sha
    r = requests.put(f"https://api.github.com/repos/{_repo()}/contents/{path}", headers=_h(), json=body, timeout=60)
    if r.status_code in (409, 422) and sha is not None:      # sha قدیمی: دوباره بگیر و تکرار کن
        cur = requests.get(f"https://api.github.com/repos/{_repo()}/contents/{path}", params={"ref": _ref()}, headers=_h(), timeout=30).json()
        body["sha"] = cur.get("sha")
        r = requests.put(f"https://api.github.com/repos/{_repo()}/contents/{path}", headers=_h(), json=body, timeout=60)
    return r


def sync_files():
    """وضعیت، رویدادها، آمار و تصاویر را با API به ریپو می‌فرستد (بدون git؛ بدون تداخل). خلاصهٔ نتیجه برمی‌گرداند."""
    try:
        tree = _tree()
    except Exception as e:
        return f"خطا در خواندن ریپو: {str(e)[:80]}"
    files = {}
    for rel in TRACK:
        p = ROOT / rel
        if p.exists():
            files[rel] = p.read_bytes()
    img_dir = ROOT / "docs" / "img"
    if img_dir.exists():
        for f in img_dir.glob("*.jpg"):
            files[f"docs/img/{f.name}"] = f.read_bytes()
    put = err = 0
    last_err = ""
    _SHA.clear(); _PUSHED.update(p for p in tree if p.startswith("docs/img/"))
    for rel, data in files.items():
        if tree.get(rel) == hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest():
            continue
        try:
            r = _put(rel, data, tree.get(rel))
            if r.status_code in (200, 201):
                put += 1
                if rel == "docs/events.json":
                    ping_site(r.json().get("commit", {}).get("sha", ""), time.time())
            else:
                err += 1; last_err = f"{rel}: {r.status_code} {r.text[:80]}"
        except Exception as e:
            err += 1; last_err = f"{rel}: {str(e)[:80]}"
    try:   # حذف تصاویر بی‌مصرف
        import json as _json
        ev = _json.loads((ROOT / "docs" / "events.json").read_text("utf-8")) if (ROOT / "docs" / "events.json").exists() else []
        keep = {"docs/" + e["image"] for e in ev if e.get("image")}
        for path, sha in tree.items():
            if path.startswith("docs/img/") and path not in keep and ev:
                requests.delete(f"https://api.github.com/repos/{_repo()}/contents/{path}", headers=_h(),
                                json={"message": "prune", "sha": sha, "branch": _ref()}, timeout=30)
    except Exception as e:
        log.warning("prune: %s", e)
    return f"{put} فایل ارسال شد" + (f" | خطا {err}: {last_err}" if err else " ✅")


_SHA, _PUSHED = {}, set()


def _put_fast(path, data):
    """فایل را می‌فرستد؛ در موفقیت sha «commit» ساخته‌شده را برمی‌گرداند (در غیر این صورت None)."""
    sha = _SHA.get(path)
    if sha is None and path not in _PUSHED:
        try:
            r = requests.get(f"https://api.github.com/repos/{_repo()}/contents/{path}", params={"ref": _ref()}, headers=_h(), timeout=20)
            sha = r.json().get("sha") if r.status_code == 200 else None
        except Exception:
            sha = None
    r = _put(path, data, sha, "bot event")
    if r.status_code in (200, 201):
        j = r.json()
        _SHA[path] = j.get("content", {}).get("sha"); _PUSHED.add(path)
        return j.get("commit", {}).get("sha") or True
    _SHA.pop(path, None)
    return None


_LOCK = threading.Lock()


def sync_events_fast():
    """فقط تصویر رویدادهای جدید و سپس فید رویدادها را فوراً به ریپو می‌فرستد؛ بعد از موفقیت با sha همان commit به سایت ping می‌زند."""
    from . import events
    import json as _json
    if not _LOCK.acquire(blocking=False):
        return "در حال ارسال"
    try:
        t_ev = events.DIRTY[0] or time.time()
        evp = ROOT / "docs" / "events.json"
        for _ in range(3):                                      # اگر وسط ارسال رویداد تازه‌ای آمد، دوباره
            events.DIRTY[0] = 0.0
            data = evp.read_bytes()
            ev = _json.loads(data.decode("utf-8"))
            for e in ev[-12:]:
                if e.get("image") and "docs/" + e["image"] not in _PUSHED:
                    p = ROOT / "docs" / e["image"]
                    if p.exists():
                        _put_fast("docs/" + e["image"], p.read_bytes())
            sha = _put_fast("docs/events.json", data)
            if not sha:
                return "خطا در ارسال سریع"
            if evp.read_bytes() == data:
                break
        csha = sha if isinstance(sha, str) else ""
        log.info("events: رویداد→commit %.1fs sha=%s", time.time() - t_ev, csha[:8])
        ping_site(csha, t_ev)
        return f"commit {csha[:7] or '—'} ({time.time() - t_ev:.1f}s پس از رویداد)"
    except Exception as e:
        return f"خطا: {str(e)[:60]}"
    finally:
        _LOCK.release()


def kick():
    """بلافاصله بعد از ثبت رویداد، در ترد جدا push را شروع می‌کند (بدون انتظار برای چرخهٔ اصلی)."""
    if not os.environ.get("GITHUB_TOKEN"):
        return
    threading.Thread(target=sync_events_fast, daemon=True).start()


def git_sync():
    return sync_files()


def dispatch_next():
    """اجرای بعدی را در صف می‌گذارد. کد HTTP برمی‌گرداند (۲۰۴ = موفق) یا متن خطا."""
    repo, tok = os.environ.get("GITHUB_REPOSITORY"), os.environ.get("GITHUB_TOKEN")
    if not (repo and tok):
        return "no-token"
    try:
        r = requests.post(f"https://api.github.com/repos/{repo}/actions/workflows/bot.yml/dispatches", headers=_h(),
                          json={"ref": os.environ.get("GITHUB_REF_NAME", "main")}, timeout=20)
        log.info("chain next run: %s %s", r.status_code, r.text[:120])
        return r.status_code if r.status_code == 204 else f"{r.status_code} {r.text[:100]}"
    except Exception as e:
        log.warning("dispatch: %s", e)
        return f"error {e}"


PING = {"url": "https://sodina.ir/wp-json/sodina-app/v1/bot/ai-ping"}
PING_LAST = {}


def ping_site(sha="", t_event=None):
    """بعد از هر push موفق فید، «بیدارباش» به سایت می‌زند (کلید در Secret با نام SODINA_AI_KEY) و sha کامل همان commit را می‌فرستد
    تا سایت events.json را از آدرس همان commit (بدون cache) بخواند. بات را کند یا خراب نمی‌کند."""
    key = os.environ.get("SODINA_AI_KEY", "").strip()
    if not key:
        return

    def run():
        t_push = time.time()
        for attempt in (1, 2):
            try:
                r = requests.post(os.environ.get("SODINA_PING_URL", PING["url"]), params=({"sha": sha} if sha else None), headers={"X-Sodina-Key": key}, timeout=8)
                PING_LAST.update(push_t=t_push, ping_t=time.time(), code=r.status_code, body=r.text[:60], sha=sha, ev_t=t_event or t_push)
                log.info("ping %s %s sha=%s (push→ping %.1fs)", r.status_code, r.text[:60], sha[:8], time.time() - t_push)
                if r.status_code == 403:
                    log.warning("ping: کلید اشتباه است (SODINA_AI_KEY)")
                    return
                if r.status_code == 200:
                    return
            except Exception as e:
                PING_LAST.update(push_t=t_push, ping_t=time.time(), code=0, body=str(e)[:60], sha=sha)
                log.warning("ping: %s", e)
            time.sleep(3)
    threading.Thread(target=run, daemon=True).start()


def ping_events(events):
    """خود رویدادها را مستقیم به سایت می‌فرستد (POST با بدنهٔ {"events":[...]}) تا اعلان بدون انتظار برای GitHub برسد.
    تکراری‌ها را سایت با id حذف می‌کند. بات را کند یا خراب نمی‌کند."""
    key = os.environ.get("SODINA_AI_KEY", "").strip()
    if not key or not events:
        return
    body = {"events": events}

    def run():
        t0 = time.time()
        for attempt in (1, 2):
            try:
                r = requests.post(os.environ.get("SODINA_PING_URL", PING["url"]), json=body, headers={"X-Sodina-Key": key}, timeout=6)
                PING_LAST.update(direct_t=time.time(), direct_code=r.status_code, direct_n=len(events))
                log.info("ping(events) %s n=%d (%.1fs)", r.status_code, len(events), time.time() - t0)
                if r.status_code in (200, 403):
                    return
            except Exception as e:
                PING_LAST.update(direct_t=time.time(), direct_code=0)
                log.warning("ping(events): %s", e)
            time.sleep(2)
    threading.Thread(target=run, daemon=True).start()


def _older_runs():
    """اجراهای در حال‌اجرای همین workflow که شناسه‌شان از اجرای فعلی کوچک‌تر است (مرتب: قدیمی‌ترین اول) + سن اولین آن‌ها (ثانیه)."""
    import datetime as _dt
    me = int(os.environ.get("GITHUB_RUN_ID", "0") or 0)
    wf = (os.environ.get("GITHUB_WORKFLOW_REF", "") or "").split("@")[0].split("/")[-1] or "bot.yml"
    r = requests.get(f"https://api.github.com/repos/{_repo()}/actions/workflows/{wf}/runs", params={"status": "in_progress", "per_page": 20}, headers=_h(), timeout=15)
    r.raise_for_status()
    runs = sorted((x for x in r.json().get("workflow_runs", []) if x["id"] < me), key=lambda x: x["id"])
    age = 0.0
    if runs and runs[0].get("run_started_at"):
        age = time.time() - _dt.datetime.fromisoformat(runs[0]["run_started_at"].replace("Z", "+00:00")).timestamp()
    return [x["id"] for x in runs], age


def wait_for_turn(max_wait=2400):
    """تحویل بدون وقفه بین اجراهای زنجیره‌ای: اجرای جدید زودتر (چند دقیقه قبل از پایان اجرای قبلی) شروع می‌شود، ولی تا وقتی اجرای قدیمی‌تر در حال کار است
    هیچ کاری نمی‌کند (تلگرام را poll نمی‌کند)؛ به محض پایان آن، فوراً کار را تحویل می‌گیرد. نتیجه: "go" یا "exit" (اگر قبلاً یک اجرای منتظر هست)."""
    if not os.environ.get("GITHUB_RUN_ID") or not enabled():
        return "go"
    t0, fails = time.time(), 0
    while True:
        try:
            older, age = _older_runs(); fails = 0
        except Exception as e:
            fails += 1
            log.warning("wait_for_turn: %s", e)
            if fails >= 3:
                return "go"
            time.sleep(10); continue
        if not older:
            log.info("نوبت من است (پس از %.0f ثانیه انتظار)", time.time() - t0)
            return "go"
        if len(older) >= 2:                      # یک اجرای فعال + یک اجرای منتظر از قبل هست؛ این اجرای اضافه لازم نیست
            log.info("اجرای اضافه؛ خروج (قدیمی‌تر: %s)", older)
            return "exit"
        if time.time() - t0 > max_wait:
            log.warning("انتظار طولانی شد؛ شروع می‌کنم")
            return "go"
        time.sleep(4 if age > 50 * 60 else 15)
