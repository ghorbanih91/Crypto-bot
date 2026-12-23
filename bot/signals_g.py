"""مدل G — فقط طلا (XAU): اسمارت مانی + حمایت/مقاومت.
منطق:
 ۱) سوگیری از تایم‌فریم‌های بالا: روند ۴ساعته و روزانه (و ۱ساعته) هم‌جهت.
 ۲) ناحیهٔ مهم تایم‌فریم بالا (POI): FVG/اوردر بلاک/حمایت‌مقاومت ۱ساعته و ۴ساعته و روزانه که هم‌جهت با سوگیری است؛ قیمت در ۳ ساعت اخیر وارد آن شده است.
 ۳) صدور سیگنال روی ۵ دقیقه: بعد از ورود به POI، جارو شدن نقدینگی (اختیاری) و سپس CHoCH/BOS هم‌جهت روی ۵ دقیقه؛
    ورود لیمیت روی FVG/اوردر بلاکِ همان حرکت (یا سطح شکست‌شده).
 ۴) حد ضرر پشت کف/سقف جاروشده و لبهٔ دور POI با حاشیهٔ ضد شکار استاپ (نه تنگ)؛ اهداف روی سطوح ساختاری با فاصلهٔ متعادل (۵ هدف).
پیگیری سیگنال مثل مدل C/D است (حد معلق ← ورود ← TP1..TP5)."""
import numpy as np
from .classic import sr_levels
from .signals3 import resolve3, CFG as CFG3
from .targets import important_levels, buffered, build_tps
from . import learn

MAX_SCORE_G = 12
VALID_H = 3                      # اعتبار حد معلق (ساعت) برای ۵دقیقه
TOUCH_LOOKBACK = 72              # آخرین ۶ ساعت (۵دقیقه‌ای)
EVENT_AGE = 36                   # عمر مجاز CHoCH/BOS (کندل ۵دقیقه‌ای)


def _no(diag, why):
    if diag is not None:
        diag.update(why=why, score=0)
    return None


def htf_pois(d, an1h, an4h, an1d):
    """ناحیه‌های مهم هم‌جهت (برای d=1 تقاضا زیر قیمت، برای d=-1 عرضه بالای قیمت): [(bot, top, kind, strength)]"""
    out = []
    for an, st, tag in ((an1h, 1, "1H"), (an4h, 2, "4H"), (an1d, 3, "1D")):
        for f in an["fvg"][-25:]:
            if f["dir"] == d:
                out.append((f["bot"], f["top"], f"FVG {tag}", st))
        for z in an["ob"][-12:]:
            if z["dir"] == d:
                out.append((z["bot"], z["top"], f"OB {tag}", st))
    for an, st, tag in ((an4h, 2, "4H"), (an1d, 3, "1D"), (an1h, 1, "1H")):
        a = float(an["atr"][-1])
        for lv in sr_levels(an):
            out.append((lv - 0.25 * a, lv + 0.25 * a, f"S/R {tag}", st))
    return out


def find_signal_g(sym, an5, an15, an1h, an4h, an1d, min_rr=1.5, diag=None, price=None):
    c = an5["c"]
    n = len(c)
    if n < 80 or min(len(x["c"]) for x in (an15, an1h, an4h, an1d)) < 40:
        return _no(diag, "داده کافی نیست")
    a5, a15, a1 = float(an5["atr"][-1]), float(an15["atr"][-1]), float(an1h["atr"][-1])
    p = float(price) if price else float(c.c[-1])
    d = an4h["trend"]
    if d == 0:
        return _no(diag, "روند ۴ساعته نامشخص است")
    daily_against = an1d["trend"] == -d
    if daily_against and not (an1h["trend"] == d and an15["trend"] == d):
        return _no(diag, "روند روزانه مخالف است (و ۱ساعته/۱۵دقیقه هم‌جهت نیست)")
    if an1h["trend"] == -d and an15["trend"] == -d:
        return _no(diag, "روند ۱ساعته و ۱۵دقیقه مخالف است")
    # ── ناحیهٔ مهم تایم‌فریم بالا که قیمت اخیراً وارد آن شده ──
    lo_, hi_ = c.l[-TOUCH_LOOKBACK:], c.h[-TOUCH_LOOKBACK:]
    best = None
    for bot, top, kind, st in htf_pois(d, an1h, an4h, an1d):
        if d == 1 and top > p + 0.2 * a15:        # تقاضا باید زیر/نزدیک قیمت باشد
            continue
        if d == -1 and bot < p - 0.2 * a15:
            continue
        if (top - bot) > 3.5 * a15:               # ناحیهٔ خیلی پهن مفید نیست
            continue
        touched = np.nonzero((lo_ <= top) & (hi_ >= bot))[0]
        if not len(touched):
            continue
        near = abs(((top + bot) / 2) - p)
        key = (st, -near)
        if best is None or key > best[0]:
            best = (key, bot, top, kind, st, int(touched[0]) + (n - TOUCH_LOOKBACK))
    if best is None:
        return _no(diag, "قیمت در ناحیهٔ مهم تایم‌فریم بالا نیست")
    _, pb, pt, pkind, pst, ti = best
    same = [k for b, t, k, s in htf_pois(d, an1h, an4h, an1d) if b <= pt and t >= pb]     # هم‌پوشانی چند ناحیه
    # ── تأیید روی ۵ دقیقه ──
    evs = [e for e in an5["events"] if e["dir"] == d and e["i"] >= ti and 1 <= n - 1 - e["i"] <= EVENT_AGE]
    if not evs:
        return _no(diag, "تأیید CHoCH/BOS روی ۵دقیقه نیست")
    ev = evs[-1]
    i0, lv = ev["i"], float(ev["level"])
    rng = float(c.h[i0] - c.l[i0])
    if rng < 0.7 * a5:
        return _no(diag, "کندل شکست ۵دقیقه ضعیف است")
    seg_l, seg_h = float(c.l[ti:].min()), float(c.h[ti:].max())          # کف/سقف جاروشده بعد از ورود به POI
    ext = seg_l if d == 1 else seg_h
    # ── ناحیهٔ ورود: FVG/OB ۵دقیقه‌ای همان حرکت، وگرنه ریتست سطح شکست ──
    zb = zt = None
    ent_kind = "BOS Retest" if ev["kind"] == "BOS" else "CHoCH Retest"
    for z in list(an5["fvg"]) + list(an5["ob"]):
        zi = z.get("i", i0)
        if z["dir"] == d and ev["origin"] - 2 <= zi <= i0 + 2 and z["bot"] <= p + 1.5 * a5 and z["top"] >= p - 4 * a5:
            if z["top"] - z["bot"] < 0.2 * a5:
                continue
            zb, zt = (z["bot"], z["top"]) if zb is None else (min(zb, z["bot"]), max(zt, z["top"]))
            ent_kind = "FVG/OB 5m"
    if zb is None:
        zb, zt = (lv - 0.25 * a5, lv + 0.15 * a5) if d == 1 else (lv - 0.15 * a5, lv + 0.25 * a5)
    if zt - zb > 1.6 * a5:
        mid = (zt + zb) / 2
        zb, zt = (mid - 0.8 * a5, mid + 0.8 * a5)
    if zt - zb < 0.4 * a5:
        if d == 1:
            zb = zt - 0.4 * a5
        else:
            zt = zb + 0.4 * a5
    w = zt - zb
    if d == 1 and (c.c[i0 + 1:] < zb - 0.2 * a5).any() or d == -1 and (c.c[i0 + 1:] > zt + 0.2 * a5).any():
        return _no(diag, "ساختار بعد از تأیید ابطال شده")
    after_l, after_h = c.l[i0 + 1:n - 1], c.h[i0 + 1:n - 1]
    if len(after_l) and ((d == 1 and after_l.min() <= zt - 0.5 * w) or (d == -1 and after_h.max() >= zb + 0.5 * w)):
        return _no(diag, "ناحیهٔ ورود قبلاً تست شده")
    dist = (p - zt) if d == 1 else (zb - p)
    if dist < -0.1 * a5:
        return _no(diag, "قیمت از ناحیهٔ ورود عبور کرده")
    if dist > 3.5 * a5:
        return _no(diag, "قیمت از ناحیهٔ ورود دور است")
    E1, E2 = (zt, zb) if d == 1 else (zb, zt)
    # ── حد ضرر: پشت کف/سقف جاروشده و لبهٔ دور POI + حاشیهٔ ضد شکار استاپ ──
    buf = max(1.0 * a5, 0.4 * a15, 0.0004 * p)
    far_poi = pb if d == 1 else pt
    sl = (min(ext, far_poi, zb) - buf) if d == 1 else (max(ext, far_poi, zt) + buf)
    Ea = (E1 + E2) / 2
    floor = max(2.0 * a5, 0.0012 * p)
    if abs(Ea - sl) < floor:
        sl = Ea - d * floor
    risk = abs(Ea - sl)
    if risk / p > 0.012:
        return _no(diag, "حد ضرر خیلی دور (بیش از ۱٫۲٪)")
    # ── اهداف ──
    dist_ = lambda x: (x - Ea) * d
    levels = buffered(d, Ea, important_levels(d, E1, an15, an1h, an4h), a5, learn.TP_SCALE[0])
    levels = [l for l in levels if dist_(l[0]) > 0]
    ts = build_tps(d, Ea, risk, levels, n=5)
    tps = [t[0] for t in ts]
    kinds = [t[2] for t in ts]
    tp1, tp2, tp3, tp4, tp5 = tps
    rr1, rr2, rr3 = dist_(tp1) / risk, dist_(tp2) / risk, dist_(tp3) / risk
    rpp = (abs(E1 - sl) / E1 + abs(E2 - sl) / E2) / 2 * 100
    if rr2 < min_rr:
        return _no(diag, "ریسک به ریوارد کم")
    gap = (tp1 - p) * d
    if gap < max(0.25 * abs(tp1 - E1), 0.15 * a5):
        return _no(diag, "قیمت از قبل به هدف ۱ رسیده یا بسیار نزدیک است")
    dist_e = max(0.0, (E1 - p) * (-d))
    fill = gap / (gap + dist_e) if gap + dist_e > 0 else 1.0
    if fill < CFG3.get("min_fill", 0.5):
        return _no(diag, f"احتمال پر شدن ورود پایین است ({fill:.0%})")
    # ── امتیاز ──
    score = 3
    why = [f"محدودهٔ مهم تایم‌فریم بالا: {pkind}", "تأیید " + ev["kind"] + " روی ۵دقیقه", "ناحیهٔ ورود: " + ent_kind, "حد ضرر پشت نقدینگی جاروشده", "اهداف بر پایهٔ ساختار بازار"]
    if an1d["trend"] == d:
        score += 1; why.append("روند روزانه و ۴ساعته هم‌جهت")
    if an1h["trend"] == d:
        score += 1; why.append("روند ۱ساعته هم‌جهت")
    if len(set(k.split()[0] for k in same)) >= 2:
        score += 1; why.append("هم‌پوشانی چند ناحیه (" + "+".join(sorted(set(same))[:3]) + ")")
    if pst >= 2:
        score += 1; why.append("ناحیهٔ ۴ساعته/روزانه")
    sw = [s_ for s_ in an5["sweeps"] if s_["dir"] == d] or [s_ for s_ in an15["sweeps"] if s_["dir"] == d]
    if sw:
        score += 1; why.append("جارو شدن نقدینگی قبل از برگشت")
    if rng >= 1.2 * a5:
        score += 1; why.append("کندل تأیید قدرتمند")
    if ev["kind"] == "CHoCH":
        score += 1; why.append("تغییر ساختار (CHoCH)")
    r15 = float(an15["rsi"][-1])
    if (d == -1 and r15 > 40) or (d == 1 and r15 < 60):
        score += 1; why.append(f"RSI ۱۵دقیقه مناسب ({r15:.0f})")
    if (an1h["ema50"][-1] > an1h["ema200"][-1]) == (d == 1):
        score += 1; why.append("EMA50/200 در ۱ساعته هم‌جهت")
    if daily_against:
        score -= 1; why.append("هشدار: خلاف روند روزانه")
    score += learn.adjust(why, ("vg", sym, "5m", d))
    if diag is not None:
        diag.update(why="امتیاز کافی نیست", score=int(score))
    return dict(model="vg", sym=sym, tf="5m", dir=d, entry=float(E1), entry2=float(E2), zone=[zb, zt], zone_kind=ent_kind, sl=float(sl),
                tp1=float(tp1), tp2=float(tp2), tp3=float(tp3), tp4=float(tp4), tp5=float(tp5), n_tp=5, rpp=float(rpp), rr1=float(rr1), rr2=float(rr2), rr3=float(rr3),
                rr=float(rr2), score=int(score), why=why, t=float(c.t[-1]), tl=None, tp_kinds=kinds, be=False, e2=False, closed=0.0, rr_acc=0.0, status="pending", valid_h=VALID_H)
