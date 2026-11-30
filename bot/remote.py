"""همگام‌سازی تنظیمات با پنل وب از طریق فایل data/settings.json در ریپو (با فیلد _rev)."""
import base64, json, os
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


def git_sync():
    """هر چند دقیقه رویدادها/تصاویر/وضعیت را به ریپو می‌فرستد تا اپ و سایت زود ببینند."""
    import subprocess
    if os.environ.get("GITHUB_ACTIONS") != "true":
        return
    run = lambda *a: subprocess.run(a, capture_output=True, text=True)
    run("git", "config", "user.name", "bot"); run("git", "config", "user.email", "bot@users.noreply.github.com")
    run("git", "add", "data/state.json", "data/events.json", "docs")
    if run("git", "diff", "--cached", "--quiet").returncode == 0:
        return
    run("git", "commit", "-m", "bot data")
    for _ in range(3):
        run("git", "pull", "--rebase", "--autostash")
        r = run("git", "push")
        if r.returncode == 0:
            return
    log.warning("git push failed: %s", r.stderr[-200:])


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
