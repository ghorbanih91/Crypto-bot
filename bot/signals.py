"""تولید سیگنال با امتیازدهی هم‌پوشانی (confluence) + ردیابی نتیجه."""
import time
import numpy as np
from .smc import range_pos
from .classic import sr_levels, trendline
from .targets import important_levels, pick_targets
from . import quality, learn

MAX_SCORE = 16
RANK = {"5m": 1, "15m": 2, "1H": 3, "4H": 4, "1D": 5}


def blocked(sigs, sym, d, tf, model="v1", shadow=False):
    """تا وقتی سیگنال قبلیِ هم‌جهت و هم‌تایم‌فریم به هدف/حد ضرر نخورده، سیگنال جدید نده (سایه‌ای‌ها فقط با سایه‌ای‌ها مقایسه می‌شوند)."""
    for s in sigs:
        if (s["sym"] == sym and s["dir"] == d and s.get("model", "v1") == model and s.get("status", "open") in ("open", "pending")
                and bool(s.get("shadow")) == bool(shadow) and abs(RANK[s["tf"]] - RANK[tf]) < 2):
            return True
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


def _no(diag, why):
    if diag is not None:
        diag.update(why=why, score=0)
    return None


def find_signal(sym, tf, an, an4, an1d, min_rr=2.0, diag=None, price=None, an1h=None):
    d = an4["trend"]
    if d == 0:
        return _no(diag, "روند ۴ساعته نامشخص")
    if tf == "15m" and an1h is not None and an1h["trend"] != d:      # مولتی‌تایم‌فریم: ۱ساعته هم باید هم‌جهت باشد
        return _no(diag, "روند ۱ساعته هم‌جهت نیست")
    c = an["c"]
    n = len(c)
    price = float(price) if price else float(c.c[-1])      # قیمت لحظه‌ای (در صورت وجود)
    a = float(an["atr"][-1])
    evs = [e for e in an["events"] if e["dir"] == d and n - 1 - e["i"] <= 60]
    if not evs:
        return _no(diag, "شکست ساختار هم‌جهت در تایم‌فریم ورود نیست")
    ev = evs[-1]

    zones = []
    for f in an["fvg"]:
        if f["dir"] == d and f["i"] >= ev["origin"] - 1:
            zones.append(dict(kind="FVG", **{k: f[k] for k in ("top", "bot", "i")}))
    for z in an["ob"]:
        if z["dir"] == d and z["ev"] == ev["i"]:
            zones.append(dict(kind="OB", **{k: z[k] for k in ("top", "bot", "i")}))
    near = [z for z in zones if z["bot"] - 0.5 * a <= price <= z["top"] + 0.5 * a]
    if not near:
        return _no(diag, "قیمت داخل ناحیهٔ FVG/OB نیست")
    z = max(near, key=lambda x: x["i"])
    poi_ok, poi_label = quality.htf_poi(d, price, an4, an1d)
    if quality.CFG["poi"] and not poi_ok:
        return _no(diag, "خارج از ناحیهٔ مهم تایم‌فریم بالا")
    if quality.CFG["confirm"] and not quality.rejection(d, c, z["bot"], z["top"], a):
        return _no(diag, "کندل تأیید نیست")
    if (d == -1 and price > float(c.h[-1]) + 0.1 * a) or (d == 1 and price < float(c.l[-1]) - 0.1 * a):
        return _no(diag, "قیمت از کندل تأیید عبور کرد (ورود دنبال‌کردن حرکت)")
    impulse = len(c) >= 4 and (float(c.c[-1]) - float(c.c[-4])) * (-d) > 1.4 * a
    overlap = any(o is not z and o["kind"] != z["kind"] and o["bot"] <= z["top"] and o["top"] >= z["bot"] for o in near)

    # حد ضرر ساختاری: پشت ناحیه و پشت آخرین جارو نقدینگی، با حداقل فاصله بر پایهٔ ATR تایم‌فریم بالاتر (کاهش لمس‌شدن)
    m = learn.STOP_MULT[0]
    if d == 1:
        sl = min(z["bot"] - 0.3 * a * m, price - 1.0 * a * m)
        sw = [e for e in an["sweeps"] if e["dir"] == 1]
        if sw:
            sl = min(sl, float(c.l[sw[-1]["i"]]) - 0.2 * a * m)
    else:
        sl = max(z["top"] + 0.3 * a * m, price + 1.0 * a * m)
        sw = [e for e in an["sweeps"] if e["dir"] == -1]
        if sw:
            sl = max(sl, float(c.h[sw[-1]["i"]]) + 0.2 * a * m)
    floor = quality.stop_floor(tf, an1h, an4, m)
    if abs(price - sl) < floor:
        sl = price - d * floor
    risk = abs(price - sl)
    if risk <= 0 or risk / price < 0.003:
        return _no(diag, "فاصلهٔ حد ضرر خیلی کم (ارز بی‌نوسان)")
    if risk / price > 0.05:
        return _no(diag, "حد ضرر خیلی دور")

    # اهداف روی سطوح مهم (سوئینگ، نقدینگی، سقف/کف دیروز، S/R، لبهٔ FVG/OB، انتهای رنج)
    levels = important_levels(d, price, an, an4, an1d)
    dist = lambda x: (x - price) * d
    ts = pick_targets(d, price, risk, levels, n=2, min1=0.8)
    if not ts:
        return _no(diag, "سطح مهمی برای هدف نیست")
    tp1, kinds = ts[0][0], [ts[0][2]]
    if len(ts) > 1:
        tp2 = ts[1][0]; kinds.append(ts[1][2])
    else:
        tp2 = price + d * max(2.0 * risk, 1.4 * dist(tp1)); kinds.append("PROJ")
    rr1, rr2 = abs(tp1 - price) / risk, abs(tp2 - price) / risk
    if rr2 < min_rr:
        return _no(diag, "ریسک به ریوارد کم")

    # امتیازدهی
    score, why = 2, ["جهت ۴ساعته هم‌راستا با معامله"]
    t1d = an1d["trend"]
    if t1d == d:
        score += 1; why.append("روند روزانه هم‌جهت")
    elif t1d == -d:
        score -= 2; why.append("⚠️ روند روزانه مخالف")
    e50, e200 = an4["ema50"][-1], an4["ema200"][-1]
    if (e50 > e200) == (d == 1):
        score += 1; why.append("EMA50/200 در ۴ساعته هم‌جهت")
    score += 2
    why.append(f"{ev['kind']} {'صعودی' if d == 1 else 'نزولی'} در {tf}")
    if any(s["dir"] == d for s in an["sweeps"] if n - 1 - s["i"] <= 25):
        score += 1; why.append("جارو شدن نقدینگی قبل از حرکت")
    if overlap:
        score += 1; why.append("هم‌پوشانی FVG و اوردر بلاک")
    pos = range_pos(an)
    if (d == 1 and pos <= 0.5) or (d == -1 and pos >= 0.5):
        score += 1; why.append("قیمت در ناحیهٔ " + ("دیسکانت" if d == 1 else "پرمیوم"))
    r = float(an["rsi"][-1])
    if (d == 1 and 25 < r < 65) or (d == -1 and 35 < r < 75):
        score += 1; why.append(f"RSI مناسب ({r:.0f})")
    vol = c.v
    if ev["i"] >= 20 and vol[ev["i"]] > 1.3 * vol[ev["i"] - 20:ev["i"]].mean():
        score += 1; why.append("حجم بالا در شکست ساختار")
    why.append(f"ناحیه ورود: {z['kind']}")
    if poi_ok:
        score += 1; why.append(f"تایم‌فریم بالا: داخل {poi_label}")

    # --- ICT / RTM / کلاسیک ---
    atr4 = float(an4["atr"][-1])
    for lv in sr_levels(an4):
        if (d == 1 and -0.2 * atr4 <= price - lv <= 0.8 * atr4) or (d == -1 and -0.8 * atr4 <= price - lv <= 0.2 * atr4):
            score += 1; why.append("کلاسیک: برخورد به " + ("حمایت" if d == 1 else "مقاومت") + " ۴ساعته"); break
    tl = trendline(an, d, price)
    tl_used = None
    if tl and abs(price - tl["y"]) <= 0.4 * a:
        score += 1; why.append("کلاسیک: واکنش به خط روند"); tl_used = tl
    hi_leg = float(c.h[ev["i"]:].max()) if d == 1 else float(c.l[ev["i"]:].min())
    lo_leg = float(c.l[ev["origin"]:ev["i"] + 1].min()) if d == 1 else float(c.h[ev["origin"]:ev["i"] + 1].max())
    if abs(hi_leg - lo_leg) > 0:
        ret = abs(hi_leg - price) / abs(hi_leg - lo_leg)
        if 0.62 <= ret <= 0.79:
            score += 1; why.append("ICT: ناحیهٔ OTE فیبوناچی (۰.۶۲–۰.۷۹)")
    hr = int(c.t[-1] // 3600) % 24
    if 7 <= hr < 10 or 12 <= hr < 16:
        score += 1; why.append("ICT: کیل‌زون لندن/نیویورک")
    o1, c1, o0, c0 = c.o[-1], c.c[-1], c.o[-2], c.c[-2]
    body, lw, uw = abs(c1 - o1), min(o1, c1) - c.l[-1], c.h[-1] - max(o1, c1)
    eng = (d == 1 and c1 > o1 and c0 < o0 and c1 >= o0 and o1 <= c0) or (d == -1 and c1 < o1 and c0 > o0 and c1 <= o0 and o1 >= c0)
    pin = (d == 1 and lw >= 2 * max(body, 1e-9) and lw > uw) or (d == -1 and uw >= 2 * max(body, 1e-9) and uw > lw)
    if eng or pin:
        score += 1; why.append("RTM: کندل واکنشی (" + ("انگلاف" if eng else "پین‌بار") + ")")

    if diag is not None:
        diag.update(why="امتیاز کافی نیست", score=int(score))
    if impulse:
        score -= 2; why.append("⚠️ حرکت قوی خلاف جهت قبل از ورود")
    score += learn.adjust(why, ("v1", sym, tf, d))
    return dict(sym=sym, tf=tf, dir=d, entry=price, sl=float(sl), tp1=float(tp1), tp2=float(tp2),
                rr1=float(rr1), rr2=float(rr2), score=int(score), model="v1", tp_kinds=kinds, be=True, why=why,
                zone=[z["bot"], z["top"]], zone_kind=z["kind"], t=float(c.t[-1]), tl=tl_used)


def resolve(sig, c):
    """به‌روزرسانی وضعیت سیگنال با کندل‌های جدید. تغییر وضعیت را برمی‌گرداند."""
    d = sig["dir"]
    sig.setdefault("status", "open")
    if sig["status"] == "open" and abs(sig["tp1"] - sig["entry"]) > abs(sig["tp2"] - sig["entry"]):   # سیگنال‌های قدیمیِ جابه‌جا
        sig["tp1"], sig["tp2"] = sig["tp2"], sig["tp1"]
        sig["rr1"], sig["rr2"] = sig["rr2"], sig["rr1"]
    status0 = sig["status"]
    stop = sig["sl"] if sig.get("status", "open") == "open" else sig["entry"]
    for i in range(len(c.t)):
        if c.t[i] <= sig.get("last_t", sig["t"]):
            continue
        hi, lo = c.h[i], c.l[i]
        st = sig.get("status", "open")
        stop = sig["sl"] if (st == "open" or not sig.get("be", True)) else sig["entry"]
        hit_stop = lo <= stop if d == 1 else hi >= stop
        hit1 = hi >= sig["tp1"] if d == 1 else lo <= sig["tp1"]
        hit2 = hi >= sig["tp2"] if d == 1 else lo <= sig["tp2"]
        if st == "open":
            if hit_stop:
                sig.update(status="sl", r=-1.0)
            elif hit1:
                sig["status"] = "tp1"; sig["tp1_t"] = float(c.t[i])
                if hit2:
                    sig.update(status="tp2", r=0.5 * sig["rr1"] + 0.5 * sig["rr2"])
        elif st == "tp1":
            if hit_stop:
                if sig.get("be", True):
                    sig.update(status="be", r=0.5 * sig["rr1"])
                else:                                           # استاپ اصلی بعد از TP1: نیمی با سود، نیمی با ضرر
                    sig.update(status="be", r=0.5 * sig["rr1"] - 0.5)
            elif hit2:
                sig.update(status="tp2", r=0.5 * sig["rr1"] + 0.5 * sig["rr2"])
        sig["last_t"] = float(c.t[i])
        if sig["status"] in ("sl", "be", "tp2"):
            sig["end_t"] = float(c.t[i])
            break
        if c.t[i] - sig.get("ts", sig["t"]) > 72 * 3600:
            if sig["status"] == "tp1":
                sig.update(status="be", r=0.5 * sig["rr1"])
            else:
                sig.update(status="expired", r=0.0)
            break
    return sig["status"] != status0


def stats(sigs):
    done = [s for s in sigs if s.get("status") in ("sl", "be", "tp2", "tp1") and s.get("status") != "expired"]
    closed = [s for s in sigs if s.get("status") in ("sl", "be", "tp2")]
    wins = [s for s in sigs if s.get("status") in ("tp1", "be", "tp2")]
    n = len([s for s in sigs if s.get("status") != "expired"])
    return dict(total=n, wins=len(wins), losses=len([s for s in sigs if s.get("status") == "sl"]),
                open=len([s for s in sigs if s.get("status") in (None, "open", "tp1")]),
                winrate=(len(wins) / max(1, len(wins) + len([s for s in sigs if s.get("status") == "sl"])) * 100),
                avg_r=float(np.mean([s["r"] for s in closed])) if closed else 0.0)


def _pct_price(x):
    """درصد سود/زیان تقریبی روی قیمت (بدون اهرم) = R × فاصلهٔ حد ضرر از ورود (٪)."""
    e, sl = float(x.get("entry") or 0), float(x.get("sl") or 0)
    return float(x.get("r", 0.0)) * (abs(e - sl) / e * 100 if e else 0.0)


def report(sigs, now=None, risk_pct=1.0):
    """آمار حرفه‌ای سیگنال‌های واقعی (سایه‌ای‌ها جدا خلاصه می‌شوند). همهٔ مقادیر R؛ درصد حساب با ریسک ثابت risk_pct٪ در هر معامله."""
    import datetime as _dt
    from zoneinfo import ZoneInfo
    teh = ZoneInfo("Asia/Tehran")
    now = now or time.time()
    shadow_all = [x for x in sigs if x.get("shadow")]
    sigs = [x for x in sigs if not x.get("shadow")]
    st = lambda x: x.get("status", "open") or "open"
    MULTI = ("v2", "v3", "v4", "spot")
    live = [x for x in sigs if st(x) not in ("expired", "missed", "pexp")]
    sl = [x for x in live if st(x) == "sl"]
    be = [x for x in live if st(x) == "be"]
    tp3 = [x for x in live if st(x) == "tp3"]
    tp2 = [x for x in live if st(x) in ("tp2", "tp3") and (x.get("model") in MULTI or st(x) == "tp2")]
    run = [x for x in live if st(x) in ("tp1",) or (x.get("model") in MULTI and st(x) == "tp2")]
    opn = [x for x in live if st(x) in ("open", "pending")]
    tp1_hits = len(run) + len(be) + len([x for x in live if st(x) in ("tp2", "tp3") and x not in run])
    done = len(sl) + tp1_hits
    closed = sl + be + [x for x in live if st(x) in ("tp3",) or (st(x) == "tp2" and x.get("model") not in MULTI)]
    rs = [x.get("r", 0.0) for x in closed]
    skipped = [x for x in sigs if st(x) in ("missed", "pexp")]

    def grp(keyf):
        g = {}
        for x in live:
            g.setdefault(keyf(x), []).append(x)
        out = []
        for k, v in g.items():
            w = len([y for y in v if st(y) in ("tp1", "be", "tp2", "tp3")]); l = len([y for y in v if st(y) == "sl"])
            cl = [y for y in v if st(y) in ("sl", "be", "tp2", "tp3") and "r" in y]
            out.append(dict(key=k, n=len(v), wins=w, losses=l, winrate=(w / (w + l) * 100 if w + l else 0.0),
                            r=float(sum(y["r"] for y in cl)), pct=float(sum(y["r"] for y in cl)) * risk_pct,
                            avg_r=(float(sum(y["r"] for y in cl)) / len(cl) if cl else 0.0)))
        return sorted(out, key=lambda z: -z["n"])

    def period(sec):
        v = [x for x in live if now - x.get("t", 0) <= sec]
        w = len([y for y in v if st(y) in ("tp1", "be", "tp2", "tp3")]); l = len([y for y in v if st(y) == "sl"])
        r_ = float(sum(y.get("r", 0.0) for y in v if st(y) in ("sl", "be", "tp2", "tp3") and "r" in y))
        return dict(n=len(v), wins=w, losses=l, r=r_, pct=r_ * risk_pct)

    # ── منحنی سرمایه، افت سرمایه، سری‌ها ──
    ct = sorted([x for x in closed if "r" in x], key=lambda z: float(z.get("end_t") or z.get("t") or 0))
    eq, cum, peak, peak_r, dd_r, dd_p = 100.0, 0.0, 100.0, 0.0, 0.0, 0.0
    curve, trades = [], []
    for x in ct:
        r = float(x["r"]); cum += r
        eq *= max(0.0, 1 + r * risk_pct / 100)
        peak, peak_r = max(peak, eq), max(peak_r, cum)
        dd_r, dd_p = max(dd_r, peak_r - cum), max(dd_p, (peak - eq) / peak * 100)
        t_ = float(x.get("end_t") or x.get("t") or 0)
        curve.append([int(t_), round(cum, 3), round(eq, 3), round((peak - eq) / peak * 100, 3)])
        trades.append(dict(t=int(t_), r=round(r, 3), pct=round(_pct_price(x), 3), sym=x["sym"].split("-")[0], tf=x["tf"], dir=x["dir"], score=x.get("score", 0),
                           model={"v2": "B", "v3": "C", "v4": "D", "spot": "S"}.get(x.get("model"), "A"), st=st(x)))
    wins_r = [r for r in rs if r > 0.05]; loss_r = [r for r in rs if r < -0.05]
    best_w = cur_w = best_l = cur_l = 0
    for r in [t_["r"] for t_ in trades]:
        if r > 0.05:
            cur_w, cur_l = cur_w + 1, 0
        elif r < -0.05:
            cur_l, cur_w = cur_l + 1, 0
        else:
            cur_w = cur_l = 0
        best_w, best_l = max(best_w, cur_w), max(best_l, cur_l)
    day = {}
    for x in ct:
        k = _dt.datetime.fromtimestamp(float(x.get("end_t") or x.get("t") or 0), teh).strftime("%Y-%m-%d")
        d_ = day.setdefault(k, dict(d=k, r=0.0, n=0, wins=0, losses=0))
        d_["r"] += float(x["r"]); d_["n"] += 1
        if x["r"] > 0.05:
            d_["wins"] += 1
        elif x["r"] < -0.05:
            d_["losses"] += 1
    hours = {}
    for x in ct:
        h4 = _dt.datetime.fromtimestamp(float(x.get("ts") or x.get("t") or 0), teh).hour // 4
        b = hours.setdefault(h4, dict(key=f"{h4 * 4:02d}-{h4 * 4 + 4:02d}", n=0, r=0.0))
        b["n"] += 1; b["r"] += float(x["r"])
    gsum, lsum = sum(wins_r), -sum(loss_r)
    sh_done = [x for x in shadow_all if st(x) in ("sl", "be", "tp2", "tp3") and "r" in x]
    shadow = dict(n=len(shadow_all), open=len([x for x in shadow_all if st(x) in ("open", "pending", "tp1")]), closed=len(sh_done),
                  wins=len([x for x in sh_done if x["r"] > 0.05]), losses=len([x for x in sh_done if x["r"] < -0.05]), r=float(sum(x["r"] for x in sh_done)))
    return dict(
        total=len(live), open=len(opn), running=len(run), closed=len(closed), skipped=len(skipped),
        sl=len(sl), tp1_hits=tp1_hits, tp2=len(tp2), tp3=len(tp3), be=len(be),
        winrate=(tp1_hits / done * 100 if done else 0.0), tp2_rate=(len(tp2) / done * 100 if done else 0.0),
        avg_r=float(sum(rs) / len(rs)) if rs else 0.0, total_r=float(sum(rs)), best=max(rs) if rs else 0.0, worst=min(rs) if rs else 0.0,
        risk_pct=risk_pct, total_pct=round((eq / 100 - 1) * 100, 2), total_pct_simple=round(sum(rs) * risk_pct, 2),
        max_dd_r=round(dd_r, 2), max_dd_pct=round(dd_p, 2), profit_factor=(round(gsum / lsum, 2) if lsum > 0 else (None if not gsum else 99.0)),
        profit_wr=(len(wins_r) / max(1, len(wins_r) + len(loss_r)) * 100), avg_win=(gsum / len(wins_r) if wins_r else 0.0), avg_loss=(-lsum / len(loss_r) if loss_r else 0.0),
        streak_win=best_w, streak_loss=best_l, equity=round(eq, 2),
        curve=curve[-400:], trades=trades[-300:], daily=sorted(day.values(), key=lambda z: z["d"])[-45:],
        by_hour=[dict(b, r=round(b["r"], 2)) for _, b in sorted(hours.items())], shadow=shadow,
        by_symbol=grp(lambda x: x["sym"].split("-")[0])[:10], by_tf=grp(lambda x: x["tf"]),
        by_dir=grp(lambda x: "LONG" if x["dir"] == 1 else "SHORT"),
        by_model=grp(lambda x: {"v2": "B", "v3": "C", "v4": "D", "spot": "S"}.get(x.get("model"), "A")),
        by_score=sorted(grp(lambda x: x.get("score", 0)), key=lambda z: z["key"]),
        recent=[dict(sym=x["sym"].split("-")[0], tf=x["tf"], dir=x["dir"], score=x.get("score", 0), model={"v2": "B", "v3": "C", "v4": "D", "spot": "S"}.get(x.get("model"), "A"),
                     status=st(x), r=x.get("r"), pct=(round(_pct_price(x), 2) if x.get("r") is not None else None), t=x.get("t", 0))
                for x in sorted(sigs, key=lambda z: z.get("t", 0))[-15:]][::-1],
        p24=period(86400), p7=period(7 * 86400), p30=period(30 * 86400), updated=now)
