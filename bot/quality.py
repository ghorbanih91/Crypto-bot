"""فیلترهای کیفیت مشترک بین مدل A و B: ناحیهٔ مهم تایم‌فریم بالا، هم‌جهتی مولتی‌تایم‌فریم، تأیید کندل، حد ضرر ساختاری."""
from .classic import sr_levels

CFG = dict(poi=1, confirm=1, poi_b=0)
HTF_FLOOR = {"15m": 0.45, "1H": 0.40}     # حداقل فاصلهٔ حد ضرر = ضریب × ATR تایم‌فریم بالاتر


def htf_poi(d, price, an4, an1d):
    """آیا قیمت داخل/کنار یک ناحیهٔ مهم تایم‌فریم بالاست؟ → (ok, برچسب)"""
    a4, a1 = float(an4["atr"][-1]), float(an1d["atr"][-1])
    for src, a, name in ((an1d, a1, "روزانه"), (an4, a4, "۴ساعته")):
        for kind, lst in (("FVG", src["fvg"]), ("OB", src["ob"])):
            for z in lst:
                if z["dir"] == d and z["bot"] - 0.25 * a <= price <= z["top"] + 0.25 * a:
                    return True, f"{kind} {name}"
    for lv in sr_levels(an4):
        if (d == 1 and -0.25 * a4 <= price - lv <= 0.6 * a4) or (d == -1 and -0.6 * a4 <= price - lv <= 0.25 * a4):
            return True, "S/R ۴ساعته"
    if an4["sh"] and an4["sl"]:
        H, L = an4["sh"][-1][1], an4["sl"][-1][1]
        if d == 1 and abs(price - L) <= 0.6 * a4:
            return True, "کف رنج ۴ساعته"
        if d == -1 and abs(price - H) <= 0.6 * a4:
            return True, "سقف رنج ۴ساعته"
    return False, ""


def rejection(d, c, zone_bot, zone_top, a):
    """آخرین کندل بسته‌شده به ناحیه خورده و در جهت معامله برگشته (کندل تأیید)."""
    o1, c1, h1, l1 = float(c.o[-1]), float(c.c[-1]), float(c.h[-1]), float(c.l[-1])
    rng = max(h1 - l1, 1e-12)
    if d == 1:
        return c1 > o1 and l1 <= zone_top + 0.3 * a and (c1 - l1) >= 0.55 * rng
    return c1 < o1 and h1 >= zone_bot - 0.3 * a and (h1 - c1) >= 0.55 * rng


def stop_floor(tf, an1h, an4, mult=1.0):
    ref = an1h if (tf == "15m" and an1h is not None) else an4
    return HTF_FLOOR.get(tf, 0.4) * float(ref["atr"][-1]) * mult
