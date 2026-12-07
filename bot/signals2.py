"""مدل B: ICT / RTM / کلاسیک / پرایس‌اکشن — جارو شدن نقدینگی → تغییر ساختار (MSS) → ناحیهٔ FVG/OB → کندل تأیید.
دو نقطهٔ ورود (E1 بازار پس از تأیید، E2 لیمیت عمیق‌تر)، یک حد ضرر ساختاری و سه هدف ساختاری."""
import numpy as np
from . import smc
from .classic import sr_levels, trendline
from .targets import important_levels, pick_targets
from . import quality, learn

MAX_SCORE_V2 = 16
W_TP = (0.4, 0.3, 0.3)       # سهم بستن پوزیشن در هر هدف


def _no(diag, why):
    if diag is not None:
        diag.update(why=why, score=0)
    return None


def find_signal_v2(sym, tf, an, an4, an1d, min_rr=2.0, diag=None, price=None, an1h=None):
    c = an["c"]
    n = len(c)
    if n < 60 or len(an4["c"]) < 30 or len(an1d["c"]) < 20:
        return _no(diag, "داده کافی نیست")
    a = float(an["atr"][-1])
    p = float(price) if price else float(c.c[-1])
    d = an4["trend"]
    if d == 0 or an1d["trend"] != d:
        return _no(diag, "روند ۴ساعته و روزانه هم‌جهت نیست")
    if tf == "15m" and an1h is not None and an1h["trend"] != d:
        return _no(diag, "روند ۱ساعته هم‌جهت نیست")
    if not an4["sh"] or not an4["sl"] or an4["sh"][-1][1] <= an4["sl"][-1][1]:
        return _no(diag, "رنج ۴ساعته نامشخص")
    H, L = an4["sh"][-1][1], an4["sl"][-1][1]
    pos = (p - L) / (H - L)
    if (d == 1 and pos > 0.62) or (d == -1 and pos < 0.38):
        return _no(diag, "قیمت در ناحیهٔ نامناسب (پرمیوم/دیسکانت)")
    sw = [e for e in smc.sweeps(c, an["sh"], an["sl"], lookback=40) if e["dir"] == d]
    if not sw:
        return _no(diag, "جارو شدن نقدینگی نیست")
    si = sw[-1]["i"]
    ext = float(c.l[si:].min()) if d == 1 else float(c.h[si:].max())          # کف/سقف شکار استاپ
    end = float(c.h[si:].max()) if d == 1 else float(c.l[si:].min())          # انتهای حرکت (leg)
    size = abs(end - ext)
    mss = [e for e in an["events"] if e["dir"] == d and e["i"] > si and n - 1 - e["i"] <= 60]
    if not mss or size <= 0:
        return _no(diag, "شکست ساختار (MSS) پس از جارو نیست")
    ev = mss[0]
    fv = [f for f in an["fvg"] if f["dir"] == d and si - 1 <= f["i"] <= ev["i"] + 2]
    ob = [z for z in an["ob"] if z["dir"] == d and z["ev"] == ev["i"]]
    if not fv and not ob:
        return _no(diag, "ناحیهٔ FVG/OB پس از MSS نیست")
    z = max(fv, key=lambda x: x["i"]) if fv else ob[-1]
    zk = "FVG" if fv else "OB"
    zb, zt = z["bot"], z["top"]
    if not (zb - 0.3 * a <= p <= zt + 0.3 * a):
        return _no(diag, "قیمت داخل ناحیهٔ ورود نیست")
    c1, o1, h1, l1 = c.c[-1], c.o[-1], c.h[-1], c.l[-1]
    rng = max(h1 - l1, 1e-12)
    touched = (l1 <= zt + 0.3 * a) if d == 1 else (h1 >= zb - 0.3 * a)
    rej = touched and ((c1 > o1 and (c1 - l1) >= 0.6 * rng) if d == 1 else (c1 < o1 and (h1 - c1) >= 0.6 * rng))
    if not rej:
        return _no(diag, "کندل تأیید (رد قیمت از ناحیه) نیست")
    if (d == -1 and p > h1 + 0.1 * a) or (d == 1 and p < l1 - 0.1 * a):
        return _no(diag, "قیمت از کندل تأیید عبور کرد (ورود دنبال‌کردن حرکت)")
    impulse = n >= 4 and (float(c.c[-1]) - float(c.c[-4])) * (-d) > 1.4 * a

    mlt = learn.STOP_MULT[0]
    poi_ok, poi_label = quality.htf_poi(d, p, an4, an1d)
    if quality.CFG.get("poi_b", 0) and not poi_ok:           # برای مدل B پیش‌فرض نرم (فقط امتیاز)
        return _no(diag, "خارج از ناحیهٔ مهم تایم‌فریم بالا")
    sl = ext - d * 0.25 * a * mlt
    floor = quality.stop_floor(tf, an1h, an4, mlt)
    E1 = p
    if abs(E1 - sl) < floor:
        sl = E1 - d * floor
    mid = (zt + zb) / 2
    ote = end - d * 0.705 * size
    ok = [x for x in (mid, ote) if (E1 - x) * d >= 0.25 * a and (x - sl) * d >= 0.4 * a]
    E2 = max(ok, key=lambda x: x * d) if ok else E1 - d * min(0.5 * a, 0.5 * abs(E1 - sl))
    Ea = (E1 + E2) / 2
    risk = abs(Ea - sl)
    if risk <= 0 or risk / p < 0.003:
        return _no(diag, "فاصلهٔ حد ضرر خیلی کم")
    if abs(E1 - sl) / p > 0.05:
        return _no(diag, "حد ضرر خیلی دور")
    dist = lambda x: (x - Ea) * d

    # --- اهداف روی سطوح مهم + پروجکشن فیبوناچی حرکت (فقط وقتی سطحی نباشد) ---
    proj = [(ext + d * k * size, 1, "PROJ") for k in (1.272, 1.618)]
    levels = important_levels(d, E1, an, an4, an1d, extra=proj)
    ts = pick_targets(d, Ea, risk, levels, n=3, min1=1.0)
    if not ts:
        return _no(diag, "سطح مهمی برای هدف نیست")
    struct = [t[2] != "PROJ" for t in ts]
    kinds = [t[2] for t in ts]
    tps = [t[0] for t in ts]
    while len(tps) < 3:                         # هدف‌های کم‌شده: ادامهٔ حرکت (پروجکشن)
        prev = dist(tps[-1])
        tps.append(Ea + d * max(prev * 1.4, prev + 1.0 * risk)); kinds.append("PROJ"); struct.append(False)
    tp1, tp2, tp3 = tps
    rr1, rr2, rr3 = dist(tp1) / risk, dist(tp2) / risk, dist(tp3) / risk
    if rr2 < min_rr:
        return _no(diag, "ریسک به ریوارد کم")

    # --- امتیازدهی: پایه ۵ (شرط‌های اجباری) + حداکثر ۱۱ همپوشانی ---
    score = 5
    why = ["روند روزانه و ۴ساعته هم‌جهت", "جارو شدن نقدینگی (Stop Hunt) قبل از ورود", "تغییر ساختار (MSS) پس از جارو",
           f"ناحیهٔ ورود {zk} پس از جابه‌جایی", "کندل تأیید (رد قیمت از ناحیه)"]
    if fv and ob and any(o["bot"] <= zt and o["top"] >= zb for o in ob):
        score += 1; why.append("هم‌پوشانی FVG و اوردر بلاک")
    for q in list(an4["fvg"]) + list(an4["ob"]):
        if q["dir"] == d and q["bot"] <= p <= q["top"]:
            score += 1; why.append("ICT: قیمت داخل ناحیهٔ ۴ساعتهٔ هم‌جهت (POI)"); break
    atr4 = float(an4["atr"][-1])
    for lvl in sr_levels(an4):
        if (d == 1 and -0.2 * atr4 <= p - lvl <= 0.8 * atr4) or (d == -1 and -0.8 * atr4 <= p - lvl <= 0.2 * atr4):
            score += 1; why.append("کلاسیک: برخورد به " + ("حمایت" if d == 1 else "مقاومت") + " ۴ساعته"); break
    tl = trendline(an, d, p)
    tl_used = None
    if tl and abs(p - tl["y"]) <= 0.4 * a:
        score += 1; why.append("کلاسیک: واکنش به خط روند"); tl_used = tl
    if 0.62 <= abs(end - E1) / size <= 0.79:
        score += 1; why.append("ICT: ناحیهٔ OTE فیبوناچی (۰.۶۲–۰.۷۹)")
    hr = int(c.t[-1] // 3600) % 24
    if 7 <= hr < 10 or 12 <= hr < 16:
        score += 1; why.append("ICT: کیل‌زون لندن/نیویورک")
    v = c.v
    if ev["i"] >= 20 and v[ev["i"]] > 1.3 * v[ev["i"] - 20:ev["i"]].mean():
        score += 1; why.append("حجم بالا در شکست ساختار")
    if (an4["ema50"][-1] > an4["ema200"][-1]) == (d == 1):
        score += 1; why.append("EMA50/200 در ۴ساعته هم‌جهت")
    r = float(an["rsi"][-1])
    if (d == 1 and 25 < r < 65) or (d == -1 and 35 < r < 75):
        score += 1; why.append(f"RSI مناسب ({r:.0f})")
    if all(struct[:2]):
        score += 1; why.append("اهداف بر پایهٔ ساختار بازار")
    if (d == 1 and pos <= 0.4) or (d == -1 and pos >= 0.6):
        score += 1; why.append("قیمت در ناحیهٔ " + ("دیسکانت" if d == 1 else "پرمیوم"))
    if poi_ok:
        score += 1; why.append(f"تایم‌فریم بالا: داخل {poi_label}")
    if impulse:
        score -= 2; why.append("⚠️ حرکت قوی خلاف جهت قبل از ورود")
    score += learn.adjust(why, ("v2", sym, tf, d))
    if diag is not None:
        diag.update(why="امتیاز کافی نیست", score=int(score))
    return dict(model="v2", sym=sym, tf=tf, dir=d, entry=float(E1), entry2=float(E2), sl=float(sl), tp1=float(tp1), tp2=float(tp2), tp3=float(tp3),
                rr1=float(rr1), rr2=float(rr2), rr3=float(rr3), rr=float(rr2), score=int(score), why=why, zone=[float(zb), float(zt)],
                zone_kind=zk, t=float(c.t[-1]), tl=tl_used, tp_kinds=kinds, be=True, e2=False, closed=0.0, rr_acc=0.0, status="open")


def resolve2(sig, c):
    """به‌روزرسانی مدل B: E2 فقط قبل از TP1 پر می‌شود؛ ۴۰٪ در TP1، ۳۰٪ در TP2، ۳۰٪ در TP3؛ بعد از TP1 حد ضرر روی E1."""
    d = sig["dir"]
    E1, E2, SL = sig["entry"], sig["entry2"], sig["sl"]
    tps = [sig["tp1"], sig["tp2"], sig["tp3"]]
    risk1, risk2 = max(abs(E1 - SL), 1e-12), max(abs(E2 - SL), 1e-12)
    stage_of = {"open": 0, "tp1": 1, "tp2": 2}
    status0 = sig.setdefault("status", "open")

    def legs(x):
        r = 0.5 * ((x - E1) * d / risk1)
        if sig.get("e2"):
            r += 0.5 * ((x - E2) * d / risk2)
        return r

    for i in range(len(c.t)):
        if c.t[i] <= sig.get("last_t", sig["t"]):
            continue
        hi, lo = c.h[i], c.l[i]
        st = sig["status"]
        if st == "open" and not sig.get("e2") and ((d == 1 and lo <= E2) or (d == -1 and hi >= E2)):
            sig["e2"] = True
        adv = ((E1 - lo) if d == 1 else (hi - E1)) / risk1          # بیشینهٔ حرکت خلاف جهت (MAE) و به نفع (MFE) بر حسب R
        fav = ((hi - E1) if d == 1 else (E1 - lo)) / risk1
        sig["mae"] = float(max(sig.get("mae", 0.0), adv)); sig["mfe"] = float(max(sig.get("mfe", 0.0), fav))
        stop = SL if (st == "open" or not sig.get("be", True)) else E1
        if (lo <= stop) if d == 1 else (hi >= stop):
            sig["rr_acc"] += (1 - sig["closed"]) * legs(stop)
            sig.update(status="sl" if st == "open" else "be", r=float(sig["rr_acc"]), end_t=float(c.t[i]))
            sig["last_t"] = float(c.t[i]); break
        k = stage_of.get(sig["status"], 3)
        while k < 3 and ((hi >= tps[k]) if d == 1 else (lo <= tps[k])):
            sig["rr_acc"] += W_TP[k] * legs(tps[k]); sig["closed"] += W_TP[k]
            k += 1
            sig["status"] = ("tp1", "tp2", "tp3")[k - 1]
            sig[f"tp{k}_t"] = float(c.t[i])
        sig["last_t"] = float(c.t[i])
        if sig["status"] == "tp3":
            sig.update(r=float(sig["rr_acc"]), end_t=float(c.t[i])); break
        if c.t[i] - sig.get("ts", sig["t"]) > 72 * 3600:
            if sig["status"] == "open":
                sig.update(status="expired", r=0.0)
            else:
                sig["rr_acc"] += (1 - sig["closed"]) * legs(E1)
                sig.update(status="be", r=float(sig["rr_acc"]))
            sig["end_t"] = float(c.t[i]); break
    sig["r_partial"] = float(sig.get("rr_acc", 0.0))
    return sig["status"] != status0
