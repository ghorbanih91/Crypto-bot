import argparse, time, traceback
from . import telegram as tg, jobs, panel, remote, router, learn
from .util import load, save, load_settings, merge_defaults, log


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--minutes", type=float, default=55)
    ap.add_argument("--chain", action="store_true", help="در پایان، اجرای بعدی را فوراً در صف بگذار")
    args = ap.parse_args()
    if not tg.TOKEN:
        raise SystemExit("TELEGRAM_BOT_TOKEN تنظیم نشده است.")
    on_gh = remote.enabled()
    if on_gh:
        try:
            log.info("pulled from repo: %s", remote.pull_state())
        except Exception as e:
            log.warning("pull_state: %s", e)
    S, state = load_settings(), load("state.json", {})
    learn.load_from(state)
    router.MSGMAP = state.setdefault("msgmap", {})

    def save_s():  # تغییر از پنل تلگرام: به ریپو می‌رود تا پنل وب هم ببیند
        S["_rev"] = time.time()
        if on_gh:
            remote.put_settings(S)
        else:
            save("settings.json", S)

    raw = load("settings.json", {})
    if raw and (raw.get("score_max") != 16 or raw.get("schema") != 5):   # مهاجرت تنظیمات
        S["params"]["min_score"], S["score_max"] = max(10, int(S["params"].get("min_score", 10))), 16
        S["params"]["news_min_importance"], S["schema"] = 5, 5
        if float(S["params"].get("min_rr", 1.5)) >= 2.0:
            S["params"]["min_rr"] = 1.5                       # هدف‌ها حالا روی سطوح مهم است، نه عدد ثابت R
        S["params"].setdefault("move_be", 1)
        S["params"]["scan_every_sec"] = 30
        S["params"].setdefault("min_score_v2", 10)
        save_s()
    now0 = time.time()
    down = now0 - float(state.get("alive", 0)) if state.get("alive") else 0
    chain_prev = state.get("diag", {}).get("chain", "")
    if on_gh and down > 600:
        msg = (f"⚠️ بات حدود {int(down / 60)} دقیقه خاموش بود (وقفه بین اجراهای GitHub Actions).\n"
               f"وضعیت آخرین صف‌کردن اجرای بعدی: {chain_prev or 'نامشخص'}\n"
               "اگر مقدار آن ۲۰۴ نبود، فایل workflow را طبق README به‌روز کنید (دسترسی actions: write و --chain).")
        for a in tg.ADMINS:
            try:
                tg.send(a, msg)
            except Exception:
                pass
    state.setdefault("diag", {})["downtime_min"] = int(down / 60)
    end = time.time() + args.minutes * 60
    last = state.setdefault("last", {})
    log.info("bot started; admins=%s channels=%d", tg.ADMINS, len(S["channels"]))
    last_remote = last_sync = 0
    chained, last_chain = False, 0
    while time.time() < end:
        now = time.time()
        if on_gh and now - last_remote > 90:   # تغییرات پنل وب
            last_remote = now
            R = remote.get_settings()
            if R and R.get("_rev", 0) > S.get("_rev", 0):
                S.clear(); S.update(merge_defaults(R))
                log.info("settings reloaded from repo")
        if on_gh and now - last_sync > 360:    # وضعیت/رویدادها/تصاویر را به ریپو بفرست
            last_sync = now
            state.setdefault("diag", {})["sync"] = f"{remote.sync_files()} ({time.strftime('%H:%M:%S')} UTC)"
        state["alive"] = now
        if args.chain and not chained and end - now < 240 and now - last_chain > 30:
            last_chain = now
            code = remote.dispatch_next()
            state.setdefault("diag", {})["chain"] = f"{code} ({time.strftime('%H:%M:%S')})"
            chained = (code == 204)
            if chained:
                state["diag"]["sync"] = f"{remote.sync_files()} ({time.strftime('%H:%M:%S')} UTC)"
        try:
            for u in tg.updates(state.get("offset", 0), timeout=(2 if router.OUTBOX else 5) if end - time.time() > 40 else 1):
                state["offset"] = u["update_id"] + 1
                try:
                    panel.handle(u, S, state, save_s)
                except Exception:
                    log.warning("panel: %s", traceback.format_exc())
        except Exception as e:
            log.warning("poll: %s", e); time.sleep(5)
        force = state.pop("force", [])
        P = S["params"]
        tasks = [
            ("scan", P.get("scan_every_sec", 120), lambda: jobs.job_scan(S, state), bool({"events", "signals"} & set(force))),
            ("news", 1200, lambda: jobs.job_news(S, state), "news" in force),
            ("prices", 600, lambda: jobs.job_prices(S, state, "prices" in force), "prices" in force),
            ("daily", 120, lambda: jobs.job_daily(S, state, "daily_analysis" in force), "daily_analysis" in force),
            ("spot", 900, lambda: jobs.job_spot(S, state), "spot" in force),
        ]
        for name, every, fn, forced in tasks:
            if forced or time.time() - last.get(name, 0) >= every:
                last[name] = time.time()
                try:
                    fn()
                except Exception:
                    log.warning("%s: %s", name, traceback.format_exc())
                    state.setdefault("diag", {}).setdefault("errors", []).append(f"{name}: {traceback.format_exc()[-160:]}")
                    state["diag"]["errors"] = state["diag"]["errors"][-4:]
        router.drain(P.get("send_gap_sec", 8))
        state["msgmap"] = dict(list(router.MSGMAP.items())[-300:])
        save("state.json", state)
        if not on_gh:
            save("settings.json", S)
    router.drain(S["params"].get("send_gap_sec", 8), flush=True)
    if args.chain and not chained:
        state.setdefault("diag", {})["chain"] = f"{remote.dispatch_next()} (پایان اجرا)"
    save("state.json", state)
    if on_gh:
        state.setdefault("diag", {})["sync"] = f"{remote.sync_files()} ({time.strftime('%H:%M:%S')} UTC, پایان اجرا)"
        save("state.json", state)
        remote.sync_files()
    log.info("done")


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception:
        traceback.print_exc()
        if "--chain" in __import__("sys").argv:          # حتی اگر بات خطا داد، اجرای بعدی راه بیفتد
            remote.dispatch_next()
