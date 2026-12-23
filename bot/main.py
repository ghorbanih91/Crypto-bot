import argparse, time, traceback
from . import events, telegram as tg, jobs, panel, remote, router, learn
from .util import load, save, load_settings, merge_defaults, log


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--minutes", type=float, default=55)
    ap.add_argument("--chain", action="store_true", help="در پایان، اجرای بعدی را فوراً در صف بگذار")
    ap.add_argument("--lead", type=float, default=0, help="اجرای بعدی را این‌قدر دقیقه قبل از پایان شروع کن (هم‌پوشانی برای تحویل بدون وقفه)")
    args = ap.parse_args()
    if not tg.TOKEN:
        raise SystemExit("TELEGRAM_BOT_TOKEN تنظیم نشده است.")
    on_gh = remote.enabled()
    if on_gh and args.chain and remote.wait_for_turn() == "exit":
        log.info("اجرای اضافه — پایان")
        return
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
    DEPRECATED = ("min_score", "min_score_v2", "spot_min_score", "spot_universe_top", "publish_spot", "model_v1", "model_v2", "publish_v1", "publish_v2",
                  "b_poi_hard", "v1_confirm", "move_be", "stats_active_only", "risk_pct")
    if raw and (raw.get("schema") != 8 or any(k in S["params"] for k in DEPRECATED)):       # مهاجرت: حذف تنظیمات مدل‌های قدیمی (A/B/اسپات)
        for k in DEPRECATED:
            S["params"].pop(k, None)
        S["features"].pop("spot", None); S.get("routes", {}).pop("spot", None); S.get("texts", {}).pop("tag_spot", None)
        for key in ("lang", "templates", "words"):
            if isinstance(S.get(key), dict):
                for kind in ("signal", "signal2", "spot"):
                    S[key].pop(kind, None)
        S["schema"] = 8
        S["params"]["scan_every_sec"] = min(60, int(S["params"].get("scan_every_sec", 30)))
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
    last_remote = last_sync = last_fast = 0
    chained, last_chain = False, 0
    while time.time() < end:
        now = time.time()
        if on_gh and now - last_remote > 90:   # تغییرات پنل وب
            last_remote = now
            R = remote.get_settings()
            if R and R.get("_rev", 0) > S.get("_rev", 0):
                S.clear(); S.update(merge_defaults(R))
                log.info("settings reloaded from repo")
        if on_gh and events.DIRTY[0] and now - last_fast > 3:       # رویداد تازه (سیگنال/نتیجه/خبر) → همین الان به ریپو برود
            last_fast = now; events.DIRTY[0] = 0.0
            state.setdefault("diag", {})["fast"] = f"{remote.sync_events_fast()} ({time.strftime('%H:%M:%S')} UTC)"
        if on_gh and now - last_sync > 360:    # وضعیت/رویدادها/تصاویر را به ریپو بفرست
            last_sync = now
            state.setdefault("diag", {})["sync"] = f"{remote.sync_files()} ({time.strftime('%H:%M:%S')} UTC)"
        state["alive"] = now
        if args.chain and not chained and end - now < max(240, args.lead * 60) and now - last_chain > 30:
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
            ("gold", 30, lambda: jobs.job_gold(S, state), "gold" in force),
            ("news", 1200, lambda: jobs.job_news(S, state), "news" in force),
            ("prices", 600, lambda: jobs.job_prices(S, state, "prices" in force), "prices" in force),
            ("daily", 120, lambda: jobs.job_daily(S, state, "daily_analysis" in force), "daily_analysis" in force),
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
