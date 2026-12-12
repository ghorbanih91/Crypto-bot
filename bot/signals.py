"""ابزارهای مشترک سیگنال‌ها (جلوگیری از تکرار، وقفه بعد از شکست) و آمار درصدی. (مدل‌های قدیمی A/B و اسپات حذف شده‌اند.)"""
import time
from . import trade

RANK = {"5m": 1, "15m": 2, "1H": 3, "4H": 4, "1D": 5}
ACTIVE_MODELS = ("v3", "v4")


def blocked(sigs, sym, d, tf, model="v1", shadow=False):
    """تا وقتی روی همان ارز سیگنال فعال (معلق/باز/در حال اجرا) هست، سیگنال جدید نده (سایه‌ای‌ها فقط با سایه‌ای‌ها مقایسه می‌شوند)."""
    for s in sigs:
        if (s["sym"] == sym and bool(s.get("shadow")) == bool(shadow) and s.get("status", "open") in ("pending", "open", "tp1", "tp2", "tp3", "tp4")
                and not trade.is_final(s)):
            return True                       # روی هر ارز فقط یک سیگنال فعال (هر مدل/جهت/تایم‌فریم)؛ سیگنال جدید بعد از بسته شدن قبلی
    return False


def cooling(sigs, sym, d, model, miss_h=4.0, sl_h=3.0, now=None):
    """وقفهٔ بعد از شکست: پس از «از دست رفت/منقضی» (مدل C) یا حد ضرر روی همان ارز و جهت، چند ساعت سیگنال جدید نده.
    علت: بدون این وقفه همان ستاپ ناموفق بلافاصله دوباره صادر می‌شد (مثلاً SOL دو بار پشت‌سرهم «از دست رفت»)."""
    now = now or time.time()
    for s in sigs:
        if s["sym"] != sym or s["dir"] != d or s.get("shadow"):
            continue
        st, end = s.get("status"), float(s.get("end_t") or 0)
        if not end:
            continue
        if miss_h > 0 and st in ("missed", "pexp") and s.get("model", "v1") == model and now - end < miss_h * 3600:
            return "وقفه بعد از لغو حد معلق"
        if sl_h > 0 and st == "sl" and now - end < sl_h * 3600:
            return "وقفه بعد از حد ضرر"
    return ""


def _mname(x):
    return {"v3": "C", "v4": "D"}.get(x.get("model"), "؟")


def report(sigs, now=None, leverage=10.0):
    """آمار فقط بر اساس «درصد سود و زیان» (مارجین با اهرم leverage؛ هر معامله با مارجین برابر). هیچ مقداری بر حسب R نمایش داده نمی‌شود.
    سود/زیان هر معامله = R × ریسک٪قیمت × اهرم؛ موفق = حداقل یک هدف لمس شده (حتی اگر بعدش حد ضرر خورد)."""
    import datetime as _dt
    from zoneinfo import ZoneInfo
    teh = ZoneInfo("Asia/Tehran")
    now = now or time.time()
    L = float(leverage or 1.0)
    shadow_all = [x for x in sigs if x.get("shadow") and x.get("model") in ACTIVE_MODELS]
    sigs = [x for x in sigs if not x.get("shadow") and x.get("model") in ACTIVE_MODELS]
    st = lambda x: x.get("status", "open") or "open"
    skipped = [x for x in sigs if st(x) in ("missed", "pexp")]
    live = [x for x in sigs if st(x) not in ("expired", "missed", "pexp")]
    closed = [x for x in live if trade.is_final(x) and "r" in x]
    run = [x for x in live if trade.is_running(x)]
    opn = [x for x in live if st(x) in ("open", "pending")]
    pc = lambda x: trade.pnl_pct(x, L)
    win = [x for x in closed if trade.is_win(x)]
    loss = [x for x in closed if st(x) == "sl"]
    pn = [pc(x) for x in closed]
    gp, gl = sum(p for p in pn if p > 0), -sum(p for p in pn if p < 0)
    wl = [pc(x) for x in win if pc(x) > 0]; ll = [pc(x) for x in closed if pc(x) < 0]
    ct = sorted(closed, key=lambda z: float(z.get("end_t") or z.get("t") or 0))
    cum = peak = dd = 0.0
    curve, trades = [], []
    for x in ct:
        p = pc(x); cum += p; peak = max(peak, cum); dd = max(dd, peak - cum)
        t_ = int(float(x.get("end_t") or x.get("t") or 0))
        curve.append([t_, round(cum, 2), round(peak - cum, 2)])
        trades.append(dict(t=t_, pct=round(p, 2), sym=x["sym"].split("-")[0], tf=x["tf"], dir=x["dir"], score=x.get("score", 0), model=_mname(x), st=st(x),
                           hits=trade.hits(x), win=trade.is_win(x)))
    bw = cw = bl = cl = 0
    for x in ct:
        if trade.is_win(x):
            cw, cl = cw + 1, 0
        else:
            cl, cw = cl + 1, 0
        bw, bl = max(bw, cw), max(bl, cl)
    day, hours = {}, {}
    for x in ct:
        t_ = float(x.get("end_t") or x.get("t") or 0)
        k = _dt.datetime.fromtimestamp(t_, teh).strftime("%Y-%m-%d")
        d_ = day.setdefault(k, dict(d=k, pct=0.0, n=0, wins=0, losses=0))
        d_["pct"] += pc(x); d_["n"] += 1
        d_["wins" if trade.is_win(x) else "losses"] += 1
        h4 = _dt.datetime.fromtimestamp(float(x.get("ts") or x.get("t") or 0), teh).hour // 4
        b = hours.setdefault(h4, dict(key=f"{h4 * 4:02d}-{h4 * 4 + 4:02d}", n=0, pct=0.0, wins=0, losses=0))
        b["n"] += 1; b["pct"] += pc(x); b["wins" if trade.is_win(x) else "losses"] += 1

    def grp(keyf, rows=None):
        g = {}
        for x in (rows if rows is not None else live):
            g.setdefault(keyf(x), []).append(x)
        out = []
        for k, v in g.items():
            cl_ = [y for y in v if trade.is_final(y) and "r" in y]
            w = len([y for y in cl_ if trade.is_win(y)]); l = len([y for y in cl_ if st(y) == "sl"])
            out.append(dict(key=k, n=len(v), closed=len(cl_), wins=w, losses=l, winrate=(w / (w + l) * 100 if w + l else 0.0), pct=float(sum(pc(y) for y in cl_)),
                            avg_pct=(float(sum(pc(y) for y in cl_)) / len(cl_) if cl_ else 0.0)))
        return sorted(out, key=lambda z: -z["n"])

    def period(sec):
        v = [x for x in closed if now - float(x.get("end_t") or x.get("t") or 0) <= sec]
        w = len([y for y in v if trade.is_win(y)]); l = len(v) - w
        return dict(n=len(v), wins=w, losses=l, pct=float(sum(pc(y) for y in v)))

    gain = sum(float(x.get("ret_tp", 0.0)) for x in closed) * 100 * L
    lossv = sum(float(x.get("ret_sl", 0.0)) for x in closed) * 100 * L
    tp_hits = [len([x for x in live if trade.hits(x) >= k]) for k in range(1, 6)]
    sh_done = [x for x in shadow_all if trade.is_final(x) and "r" in x]
    shadow = dict(n=len(shadow_all), open=len([x for x in shadow_all if not trade.is_final(x) and st(x) not in ("missed", "pexp", "expired")]), closed=len(sh_done),
                  wins=len([x for x in sh_done if trade.is_win(x)]), losses=len([x for x in sh_done if st(x) == "sl"]), pct=float(sum(pc(x) for x in sh_done)))
    return dict(
        leverage=L, gain_pct=round(gain, 2), stop_pct=round(lossv, 2), total=len(live), open=len(opn), running=len(run), closed=len(closed), skipped=len(skipped),
        wins=len(win), losses=len(loss), tp_hits=tp_hits, winrate=(len(win) / max(1, len(win) + len(loss)) * 100),
        total_pct=round(sum(pn), 2), avg_pct=round(sum(pn) / len(pn), 2) if pn else 0.0, best_pct=round(max(pn), 2) if pn else 0.0, worst_pct=round(min(pn), 2) if pn else 0.0,
        max_dd_pct=round(dd, 2), profit_factor=(round(gp / gl, 2) if gl > 0 else (None if not gp else 99.0)),
        avg_win_pct=round(sum(wl) / len(wl), 2) if wl else 0.0, avg_loss_pct=round(sum(ll) / len(ll), 2) if ll else 0.0, streak_win=bw, streak_loss=bl,
        curve=curve[-400:], trades=trades[-300:], daily=[dict(d_, pct=round(d_["pct"], 2)) for d_ in sorted(day.values(), key=lambda z: z["d"])[-45:]],
        by_hour=[dict(b, pct=round(b["pct"], 2), winrate=(b["wins"] / max(1, b["n"]) * 100)) for _, b in sorted(hours.items())], shadow=shadow,
        by_symbol=grp(lambda x: x["sym"].split("-")[0])[:10], by_tf=grp(lambda x: x["tf"]), by_dir=grp(lambda x: "LONG" if x["dir"] == 1 else "SHORT"),
        by_model=grp(_mname), by_score=sorted(grp(lambda x: x.get("score", 0)), key=lambda z: z["key"]),
        recent=[dict(sym=x["sym"].split("-")[0], tf=x["tf"], dir=x["dir"], score=x.get("score", 0), model=_mname(x), status=st(x), hits=trade.hits(x),
                     pct=(round(pc(x), 2) if trade.is_final(x) and "r" in x else (round(trade.open_pct(x, L), 2) if trade.is_running(x) else None)), t=x.get("t", 0))
                for x in sorted(sigs, key=lambda z: z.get("t", 0))[-15:]][::-1],
        p24=period(86400), p7=period(7 * 86400), p30=period(30 * 86400), updated=now)
