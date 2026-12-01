"""ابزارهای سبک کلاسیک: حمایت/مقاومت و خط روند."""
import numpy as np


def sr_levels(an, tol=0.0015, min_touch=3):
    pts = sorted([p for _, p in an["sh"][-40:]] + [p for _, p in an["sl"][-40:]])
    out, i = [], 0
    while i < len(pts):
        grp, j = [pts[i]], i + 1
        while j < len(pts) and (pts[j] - grp[0]) / grp[0] <= tol:
            grp.append(pts[j]); j += 1
        if len(grp) >= min_touch:
            out.append(float(np.mean(grp)))
        i = j
    return out


def trendline(an, d, price=None, min_gap=10):
    """خط روند معتبر: صعودی از کف‌ها (d=1) یا نزولی از سقف‌ها (d=-1).
    شرایط: دو لنگرِ سوئینگ با فاصلهٔ کافی، هیچ شمعی بین لنگرها و امروز خط را نشکسته باشد، و بیشترین تعداد برخورد."""
    sw = (an["sl"] if d == 1 else an["sh"])[-7:]
    c = an["c"]
    n = len(c.c)
    tol = 0.12 * float(an["atr"][-1])
    best = None
    for x in range(len(sw)):
        for y in range(x + 1, len(sw)):
            (i1, p1), (i2, p2) = sw[x], sw[y]
            if i2 - i1 < min_gap or (d == 1 and p2 <= p1) or (d == -1 and p2 >= p1):
                continue
            slope = (p2 - p1) / (i2 - i1)
            line = p1 + slope * (np.arange(i1, n) - i1)
            if d == 1 and (c.l[i1:] < line - tol).any():
                continue
            if d == -1 and (c.h[i1:] > line + tol).any():
                continue
            ref = c.l[i1:] if d == 1 else c.h[i1:]
            touches = int((abs(ref - line) <= tol).sum())
            key = (touches, i2 - i1)
            y_now = float(line[-1])
            if price is not None and ((d == 1 and price < y_now - 0.15 * float(an["atr"][-1])) or (d == -1 and price > y_now + 0.15 * float(an["atr"][-1]))):
                continue                                   # با قیمت لحظه‌ای خط شکسته شده است
            if touches >= 3 and (best is None or key > best[0]):
                best = (key, dict(i1=int(i1), p1=float(p1), i2=int(i2), p2=float(p2), y=float(line[-1]), touches=touches))
    return best[1] if best else None
