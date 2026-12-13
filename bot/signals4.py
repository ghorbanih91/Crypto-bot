"""مدل D: «شکست ساختار (BOS) و ریتست» — در جهت روند ۴ساعته/روزانه، بعد از یک BOS با کندل قدرتمند، ورود لیمیت روی ریتست سطح شکست‌شده
(با هم‌پوشانی FVG/OB همان حرکت). حد ضرر پشت سوئینگ/نقدینگی ساختاری، اهداف کمی قبل از سطوح مهم (تا با اطمینان بیشتر لمس شوند).
پیگیری سیگنال مثل مدل C است (حد معلق → ورود → TP1/TP2/TP3، لغو اگر قیمت بدون ورود به هدف برسد)."""
import numpy as np
from . import learn
from .classic import sr_levels
from .signals3 import resolve3, CFG as CFG3
from .targets import important_levels, structural_sl, buffered, build_tps

MAX_SCORE_V4 = 12
VALID_H = {"1H": 12, "15m": 6}
MAX_AGE = {"1H": 36, "15m": 48}          # حداکثر عمر BOS (کندل)


def _no(diag, why):
    if diag is not None:
        diag.update(why=why, score=0)
    return None


def find_signal_v4(sym, tf, an, an4, an1d, min_rr=1.5, diag=None, price=None, an1h=None):
    if tf not in ("1H", "15m"):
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
    if tf == "15m" and (an1h is None or an1h["trend"] != d):
        return _no(diag, "روند ۱ساعته هم‌جهت نیست")
    evs = [e for e in an["events"] if e["kind"] == "BOS" and e["dir"] == d and 2 <= n - 1 - e["i"] <= MAX_AGE[tf]]
    if not evs:
        return _no(diag, "BOS هم‌جهت اخیر نیست")
    ev = evs[-1]
    i0, lv = ev["i"], float(ev["level"])
    rng = float(c.h[i0] - c.l[i0]); body = float(abs(c.c[i0] - c.o[i0]))
    if rng < 0.8 * a:
        return _no(diag, "کندل شکست ضعیف است")
    # ناحیهٔ ریتست: باند اطراف سطح شکست‌شده + هم‌پوشانی FVG/OB همان حرکت
    if d == 1:
        zb, zt = lv - 0.35 * a, lv + 0.15 * a
    else:
        zb, zt = lv - 0.15 * a, lv + 0.35 * a
    conf = False
    for kind, lst in (("FVG", an["fvg"]), ("OB", an["ob"])):
        for z in lst:
            if z["dir"] != d or not (ev["origin"] - 1 <= z.get("i", i0) <= i0 + 2):
                continue
            if z["top"] >= lv - 0.8 * a and z["bot"] <= lv + 0.8 * a:
                zb, zt = min(zb, max(z["bot"], lv - 0.8 * a)), max(zt, min(z["top"], lv + 0.8 * a))
                conf = True
    if zt - zb > 1.3 * a:                                   # ناحیه خیلی پهن نشود
        mid = lv
        zb, zt = max(zb, mid - 0.8 * a), min(zt, mid + 0.8 * a)
    if zt - zb < 0.5 * a:
        if d == 1:
            zb = zt - 0.5 * a
        else:
            zt = zb + 0.5 * a
    w = zt - zb
    after_c, after_l, after_h = c.c[i0 + 1:], c.l[i0 + 1:n - 1], c.h[i0 + 1:n - 1]
    if len(after_c) and ((d == 1 and after_c.min() < zb) or (d == -1 and after_c.max() > zt)):
        return _no(diag, "ساختار بعد از شکست ابطال شده")
    if len(after_l) and ((d == 1 and after_l.min() <= zt - 0.5 * w) or (d == -1 and after_h.max() >= zb + 0.5 * w)):
        return _no(diag, "ناحیه قبلاً تست شده")
    dist = (p - zt) if d == 1 else (zb - p)                 # فاصلهٔ قیمت تا ناحیه (باید مثبت یا ~۰)
    if dist < -0.1 * a:
        return _no(diag, "قیمت از ناحیه عبور کرده")
    if dist > 1.5 * a:
        return _no(diag, "قیمت هنوز از ناحیهٔ ریتست دور است")
    E1, E2 = (zt, zb) if d == 1 else (zb, zt)
    m = learn.STOP_MULT[0]
    sl, swing = structural_sl(d, zb, zt, a, a4, m, an, an4, min_w=0.7)
    Ea = (E1 + E2) / 2
    floor = (0.4 * a4 if tf == "1H" else 0.9 * a) * m
    if abs(Ea - sl) < floor:
        sl = Ea - d * floor
    risk = abs(Ea - sl)
    if risk / p < 0.003:
        return _no(diag, "فاصلهٔ حد ضرر خیلی کم")
    if risk / p > (0.06 if tf == "1H" else 0.035):
        return _no(diag, "حد ضرر خیلی دور")
    dist_ = lambda x: (x - Ea) * d
    levels = buffered(d, Ea, important_levels(d, E1, an, an4, an1d), a, learn.TP_SCALE[0])
    levels = [l for l in levels if dist_(l[0]) > 0]
    ts = build_tps(d, Ea, risk, levels, n=5)                 # ۵ هدف با فاصلهٔ متعادل (هدف میانی اگر فاصله زیاد بود)
    tps = [t[0] for t in ts]
    kinds = [t[2] for t in ts]
    tp1, tp2, tp3, tp4, tp5 = tps
    rr1, rr2, rr3 = dist_(tp1) / risk, dist_(tp2) / risk, dist_(tp3) / risk
    rpp = (abs(E1 - sl) / E1 + abs(E2 - sl) / E2) / 2 * 100       # ریسک به درصد قیمت (برای محاسبهٔ سود/زیان با اهرم)
    if rr2 < min_rr:
        return _no(diag, "ریسک به ریوارد کم")
    gap = (tp1 - p) * d
    if gap < max(0.25 * abs(tp1 - E1), 0.15 * a):
        return _no(diag, "قیمت از قبل به هدف ۱ رسیده یا بسیار نزدیک است")
    dist_e = max(0.0, (E1 - p) * (-d))
    fill = gap / (gap + dist_e) if gap + dist_e > 0 else 1.0
    if fill < CFG3.get("min_fill", 0.5):
        return _no(diag, f"احتمال پر شدن ورود پایین است ({fill:.0%})")

    score = 4
    why = ["BOS هم‌جهت با روند ۴ساعته و روزانه", "ناحیهٔ ورود: ریتست سطح شکست‌شده", "حد ضرر پشت ساختار", "اهداف بر پایهٔ ساختار بازار"]
    if body >= 0.8 * a:
        score += 1; why.append("کندل شکست قدرتمند")
    if conf:
        score += 1; why.append("هم‌پوشانی FVG/اوردر بلاک با سطح شکست")
    if (an4["ema50"][-1] > an4["ema200"][-1]) == (d == 1):
        score += 1; why.append("EMA50/200 در ۴ساعته هم‌جهت")
    if not len(after_l) or ((d == 1 and after_l.min() > zt) or (d == -1 and after_h.max() < zb)):
        score += 1; why.append("اولین ریتست (ناحیه دست‌نخورده)")
    vol = c.v[max(0, i0 - 20):i0]
    if len(vol) >= 10 and float(vol.mean()) > 0 and c.v[i0] >= 1.3 * float(vol.mean()):      # (کندل‌های mark ممکن است حجم نداشته باشند)
        score += 1; why.append("حجم بالا در شکست ساختار")
    for lv2 in sr_levels(an4):
        if zb - 0.5 * a4 <= lv2 <= zt + 0.5 * a4:
            score += 1; why.append("کلاسیک: " + ("حمایت" if d == 1 else "مقاومت") + " ۴ساعته در ناحیه"); break
    r4 = float(an4["rsi"][-1])
    if (d == -1 and r4 > 40) or (d == 1 and r4 < 60):
        score += 1; why.append(f"RSI ۴ساعته مناسب ({r4:.0f})")
    ext = float(c.h[i0:].max() - lv) if d == 1 else float(lv - c.l[i0:].min())
    if ext >= 1.5 * a:
        score += 1; why.append("حرکت قوی بعد از شکست")
    score += learn.adjust(why, ("v4", sym, tf, d))
    if diag is not None:
        diag.update(why="امتیاز کافی نیست", score=int(score))
    return dict(model="v4", sym=sym, tf=tf, dir=d, entry=float(E1), entry2=float(E2), zone=[zb, zt], zone_kind="BOS Retest", sl=float(sl),
                tp1=float(tp1), tp2=float(tp2), tp3=float(tp3), tp4=float(tp4), tp5=float(tp5), n_tp=5, rpp=float(rpp), rr1=float(rr1), rr2=float(rr2), rr3=float(rr3), rr=float(rr2), score=int(score), why=why,
                t=float(c.t[-1]), tl=None, tp_kinds=kinds, be=False, e2=False, closed=0.0, rr_acc=0.0, status="pending", valid_h=VALID_H[tf])
