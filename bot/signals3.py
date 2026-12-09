"""مدل C: «محدودهٔ ورود لیمیت» مطابق سیگنال نمونه — ورود در ناحیهٔ عرضه/تقاضای مهم (FVG/OB ۴ساعته یا ۱ساعته) به صورت دو سفارش لیمیت
(لبهٔ نزدیک و لبهٔ دور ناحیه)، حد ضرر پشت ناحیه با حاشیهٔ بزرگ، سه هدف روی سطوح مهم با هدف ۱ نزدیک. سیگنال قبل از رسیدن قیمت به ناحیه صادر می‌شود."""
import numpy as np
from . import quality, learn
from .classic import sr_levels
from .market import C
from .signals2 import resolve2
from .trade import resolve_n
from .targets import important_levels, structural_sl, buffered, build_tps

MAX_SCORE_V3 = 9
VALID_H = 24
CFG = dict(min_fill=0.5)     # حداقل «احتمال پر شدن» تقریبی ورود پیش از رسیدن قیمت به هدف ۱ (۰ = خاموش)


def _no(diag, why):
    if diag is not None:
        diag.update(why=why, score=0)
    return None


def find_signal_v3(sym, tf, an, an4, an1d, min_rr=1.5, diag=None, price=None, an1h=None):
    if tf != "1H":
        return None
    c = an["c"]
    n = len(c)
    if n < 60 or len(an4["c"]) < 40 or len(an1d["c"]) < 30:
        return _no(diag, "داده کافی نیست")
    a, a4 = float(an["atr"][-1]), float(an4["atr"][-1])
    p = float(price) if price else float(c.c[-1])
    d = an4["trend"]
    if d == 0 or an1d["trend"] != d:
        return _no(diag, "روند ۴ساعته و روزانه هم‌جهت نیست")
    if not an4["sh"] or not an4["sl"] or an4["sh"][-1][1] <= an4["sl"][-1][1]:
        return _no(diag, "رنج ۴ساعته نامشخص")
    H, L = an4["sh"][-1][1], an4["sl"][-1][1]
    cands = []
    for src, wt, name in ((an4, 2, "۴ساعته"), (an, 1, "۱ساعته")):
        for kind, lst in (("FVG", src["fvg"]), ("OB", src["ob"])):
            for z in lst:
                if z["dir"] != d:
                    continue
                if d == -1:     # عرضه بالای قیمت
                    dist, ok = z["bot"] - p, p <= z["top"] + 0.1 * a
                else:           # تقاضا زیر قیمت
                    dist, ok = p - z["top"], p >= z["bot"] - 0.1 * a
                if ok and dist <= 1.2 * a:
                    cands.append((max(0.0, dist), -wt, z, kind, name, wt))
    if not cands:
        return _no(diag, "ناحیهٔ مناسب نزدیک قیمت نیست")
    _, _, z, zk, zname, wt = min(cands, key=lambda t: (round(t[0] / a, 1), t[1]))
    zb, zt = float(z["bot"]), float(z["top"])
    if zt - zb < 0.5 * a:
        if d == -1:
            zt = zb + 0.5 * a
        else:
            zb = zt - 0.5 * a
    w = zt - zb
    mid_pos = ((zb + zt) / 2 - L) / (H - L)
    if (d == -1 and mid_pos < 0.5) or (d == 1 and mid_pos > 0.5):
        return _no(diag, "ناحیه در پرمیوم/دیسکانت درست نیست")
    E1, E2 = (zb, zt) if d == -1 else (zt, zb)
    m = learn.STOP_MULT[0]
    sl, _swing = structural_sl(d, zb, zt, a, a4, m, an, an4)      # پشت ناحیه و پشت سوئینگ/نقدینگیِ نزدیک (جایی که استاپ‌ها جمع می‌شوند)
    Ea = (E1 + E2) / 2
    if abs(Ea - sl) < 0.5 * a4 * m:
        sl = Ea - d * 0.5 * a4 * m
    risk = abs(Ea - sl)
    if risk / p < 0.003:
        return _no(diag, "فاصلهٔ حد ضرر خیلی کم")
    if risk / p > 0.06:
        return _no(diag, "حد ضرر خیلی دور")
    dist_ = lambda x: (x - Ea) * d
    levels = buffered(d, Ea, important_levels(d, E1, an, an4, an1d), a, learn.TP_SCALE[0])      # هدف‌ها کمی قبل از سطح (لمس مطمئن‌تر)
    levels = [l for l in levels if dist_(l[0]) > 0]
    ts = build_tps(d, Ea, risk, levels, n=5)                 # ۵ هدف با فاصلهٔ متعادل (هدف میانی اگر فاصله زیاد بود)
    tps = [t[0] for t in ts]
    kinds = [t[2] for t in ts]
    tp1, tp2, tp3, tp4, tp5 = tps
    rr1, rr2, rr3 = dist_(tp1) / risk, dist_(tp2) / risk, dist_(tp3) / risk
    rpp = (abs(E1 - sl) / E1 + abs(E2 - sl) / E2) / 2 * 100       # ریسک به درصد قیمت (برای محاسبهٔ سود/زیان با اهرم)
    if rr2 < min_rr:
        return _no(diag, "ریسک به ریوارد کم")
    # ریشهٔ باگ «از دست رفت»: اگر قیمت لحظه‌ای از قبل به هدف ۱ رسیده/خیلی نزدیک باشد، اولین کندل بعد از انتشار فوراً «missed» می‌شد.
    gap = (tp1 - p) * d                                   # فاصلهٔ قیمت تا هدف ۱ در جهت معامله (باید مثبت و کافی باشد)
    if gap < max(0.25 * abs(tp1 - E1), 0.15 * a):
        return _no(diag, "قیمت از قبل به هدف ۱ رسیده یا بسیار نزدیک است")
    dist_e = max(0.0, (E1 - p) * (-d))                    # فاصلهٔ قیمت تا لبهٔ ورود ۱ (برگشت لازم برای پر شدن)
    fill = gap / (gap + dist_e) if gap + dist_e > 0 else 1.0
    if fill < CFG.get("min_fill", 0.5):                   # تقریب گام تصادفی: احتمال رسیدن به ورود قبل از هدف ۱
        return _no(diag, f"احتمال پر شدن ورود پایین است ({fill:.0%})")

    score = 4
    why = ["روند روزانه و ۴ساعته هم‌جهت", f"ناحیهٔ ورود: {zk} {zname}", "ناحیه در " + ("پرمیوم" if d == -1 else "دیسکانت"), "اهداف بر پایهٔ ساختار بازار"]
    if wt == 2:
        score += 1; why.append("ناحیهٔ ۴ساعته (تایم‌فریم بالا)")
    other = list(an4["ob"] if zk == "FVG" else an4["fvg"]) + list(an["ob"] if zk == "FVG" else an["fvg"])
    if any(o["dir"] == d and o["bot"] <= zt and o["top"] >= zb for o in other):
        score += 1; why.append("هم‌پوشانی FVG و اوردر بلاک")
    for lv in sr_levels(an4):
        if zb - 0.5 * a4 <= lv <= zt + 0.5 * a4:
            score += 1; why.append("کلاسیک: " + ("مقاومت" if d == -1 else "حمایت") + " ۴ساعته در ناحیه"); break
    pools = an["liq"]["hi" if d == -1 else "lo"] + an4["liq"]["hi" if d == -1 else "lo"]
    if any((zt <= q["level"] <= sl) if d == -1 else (sl <= q["level"] <= zb) for q in pools):
        score += 1; why.append("نقدینگی پشت ناحیه (هدف جارو شدن)")
    if (an4["ema50"][-1] > an4["ema200"][-1]) == (d == 1):
        score += 1; why.append("EMA50/200 در ۴ساعته هم‌جهت")
    r4 = float(an4["rsi"][-1])
    if (d == -1 and r4 > 40) or (d == 1 and r4 < 60):
        score += 1; why.append(f"RSI ۴ساعته مناسب ({r4:.0f})")
    score += learn.adjust(why, ("v3", sym, tf, d))
    if diag is not None:
        diag.update(why="امتیاز کافی نیست", score=int(score))
    return dict(model="v3", sym=sym, tf="1H", dir=d, entry=float(E1), entry2=float(E2), zone=[zb, zt], zone_kind=f"{zk} {zname}", sl=float(sl),
                tp1=float(tp1), tp2=float(tp2), tp3=float(tp3), tp4=float(tp4), tp5=float(tp5), n_tp=5, rpp=float(rpp), rr1=float(rr1), rr2=float(rr2), rr3=float(rr3), rr=float(rr2), score=int(score), why=why,
                t=float(c.t[-1]), tl=None, tp_kinds=kinds, be=False, e2=False, closed=0.0, rr_acc=0.0, status="pending", valid_h=VALID_H)


def resolve3(sig, c):
    """حد معلق: تا لمس ورود ۱ «pending»؛ اگر قیمت بدون لمس ناحیه به هدف ۱ برسد «missed»؛ ۲۴ ساعت بعد «pexp». بعد از پر شدن مثل مدل B."""
    st = sig.setdefault("status", "pending")
    rs = resolve_n if int(sig.get("n_tp", 3)) > 3 else resolve2          # سیگنال‌های جدید ۵ هدف دارند؛ قدیمی‌ها ۳ هدف
    if st != "pending":
        return rs(sig, c)
    d, E1 = sig["dir"], sig["entry"]
    TP1 = sig["tp2"] if int(sig.get("cancel_tp", 1)) == 2 else sig["tp1"]     # سطحی که اگر بدون پر شدن لمس شود حد معلق لغو می‌شود
    for i in range(len(c.t)):
        t = float(c.t[i])
        if t <= sig.get("last_t", sig["t"]):
            continue
        hi, lo = float(c.h[i]), float(c.l[i])
        sig["last_t"] = t
        if (d == -1 and hi >= E1) or (d == 1 and lo <= E1):               # ورود ۱ فعال شد
            sig.update(status="open", fill_t=t, ts=t)
            one = C(np.array([t]), np.array([E1]), np.array([hi if d == -1 else E1]), np.array([E1 if d == -1 else lo]),
                    np.array([E1]), np.array([0.0]), "1m")
            sig["last_t"] = t - 60                                         # فقط سمت نامطلوبِ همین کندل (بعد از پر شدن) بررسی شود
            rs(sig, one)
            if sig["status"] in ("open", "tp1", "tp2", "tp3", "tp4"):
                rs(sig, c)
            return True
        if (d == -1 and lo <= TP1) or (d == 1 and hi >= TP1):
            sig.update(status="missed", end_t=t, miss_px=float(TP1), miss_lv=int(sig.get("cancel_tp", 1)))
            return True
        if t - sig.get("ts", sig["t"]) > sig.get("valid_h", VALID_H) * 3600:
            sig.update(status="pexp", end_t=t)
            return True
    return False
