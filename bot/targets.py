"""هدف‌ها روی سطوح مهم تحلیلی (نه بر اساس عدد ریسک به ریوارد):
سوئینگ‌های تایم‌فریم‌ها، نقدینگی (EQH/EQL)، سقف/کف دیروز، حمایت/مقاومت کلاسیک، لبهٔ FVG/OB مخالف ۴ساعته، تعادل و انتهای رنج ۴ساعته."""
from .classic import sr_levels


def important_levels(d, price, an, an4, an1d, extra=()):
    L = []

    def add(x, st, kind):
        x = float(x)
        if (x - price) * d > 0:
            L.append([x, st, kind])
    for src, st in ((an, 1), (an4, 2), (an1d, 3)):
        for _, q in (src["sh"] if d == 1 else src["sl"])[-14:]:
            add(q, st, "SWING")
    key = "hi" if d == 1 else "lo"
    for src in (an, an4):
        for pl in src["liq"][key]:
            add(pl["level"], 3, "EQH" if d == 1 else "EQL")
    add(an1d["c"].h[-1] if d == 1 else an1d["c"].l[-1], 3, "PDH" if d == 1 else "PDL")
    for lv in sr_levels(an4):
        add(lv, 2, "S/R")
    for src, st in ((an4, 2), (an, 1)):
        for f in src["fvg"]:
            if f["dir"] == -d:
                add(f["bot"] if d == 1 else f["top"], st, "FVG")
        for z in src["ob"]:
            if z["dir"] == -d:
                add(z["bot"] if d == 1 else z["top"], st, "OB")
    if an4["sh"] and an4["sl"]:
        H, Lw = an4["sh"][-1][1], an4["sl"][-1][1]
        add((H + Lw) / 2, 2, "EQ")
        add(H if d == 1 else Lw, 3, "RANGE")
    for x, st, k in extra:
        add(x, st, k)
    L.sort(key=lambda t: (t[0] - price) * d)
    merged = []
    for x, st, k in L:
        if merged and abs(x - merged[-1][0]) / price < 0.001:
            if st > merged[-1][1]:
                merged[-1][1:] = [st, k]
            continue
        merged.append([x, st, k])
    return merged


def pick_targets(d, ref, risk, levels, n=2, min1=0.8, cap=8.0):
    """نزدیک‌ترین سطح مهم؛ برای هدف‌های بعدی سطح قوی‌تر اگر خیلی دورتر نباشد."""
    dist = lambda x: (x - ref) * d
    out = []
    for k in range(n):
        lo = min1 * risk if not out else max(min1 * risk, 1.25 * dist(out[-1][0]))
        c = [t for t in levels if lo <= dist(t[0]) <= cap * risk]
        if not c:
            break
        pick, need = c[0], (1, 2, 3)[k]
        if pick[1] < need:
            strong = [t for t in c if t[1] >= need and dist(t[0]) <= 1.6 * dist(pick[0])]
            if strong:
                pick = strong[0]
        out.append(pick)
    return out


def swing_beyond(d, edge, an, an4, limit, min_gap):
    """نزدیک‌ترین سوئینگ/استخر نقدینگی «پشت» لبهٔ دور ناحیه (سمت ضرر) که حداقل min_gap از لبه فاصله دارد و از limit دورتر نیست.
    حد ضرر باید پشت همین سطح (جایی که استاپ‌ها جمع شده‌اند) قرار بگیرد، نه وسط آن."""
    cands = []
    for src in (an, an4):
        for _, q in (src["sl"] if d == 1 else src["sh"])[-14:]:
            cands.append(float(q))
        for pl in src["liq"]["lo" if d == 1 else "hi"]:
            cands.append(float(pl["level"]))
    ok = sorted(q for q in cands if min_gap <= (edge - q) * d <= limit)
    if not ok:
        return None
    return ok[-1] if d == 1 else ok[0]          # نزدیک‌ترین به ناحیه


def structural_sl(d, zb, zt, a, a4, m, an, an4, min_w=0.8):
    """حد ضرر ساختاری: پشت لبهٔ دور ناحیه + حاشیه، و اگر سوئینگ/نقدینگی مهمی پشت ناحیه هست، پشت آن + حاشیهٔ شکار استاپ."""
    far = zb if d == 1 else zt
    w = zt - zb
    base = far - d * max(min_w * w, 0.8 * a) * m
    sw = swing_beyond(d, far, an, an4, 2.5 * a4, 0.3 * a)
    if sw is None:
        return base, None
    cand = sw - d * max(1.0 * a, 0.003 * abs(sw)) * m          # حاشیهٔ بزرگ‌تر: استاپ‌ها دقیقاً روی سقف/کف کندل نباشند (جایی که قیمت اغلب فتیله می‌زند)
    return (min(base, cand) if d == 1 else max(base, cand)), sw


def buffered(d, ref, levels, a, scale=1.0, buf_atr=0.3):
    """هدف‌ها را کمی «قبل از» سطح می‌گذارد (قیمت اغلب دقیقاً به سطح نمی‌رسد) و با ضریب یادگیری مقیاس می‌کند."""
    out = []
    for x, st, k in levels:
        buf = max(buf_atr * a, 0.0015 * x)
        dist = max(0.0, (x - ref) * d - buf) * scale
        out.append([ref + d * dist, st, k])
    return out


def build_tps(d, Ea, risk, levels, n=5, first_min=0.5, first_max=1.2, min_gap=0.4, max_gap=1.2, step=0.9, cap=8.0):
    """n هدف مرتب و متعادل (فاصله‌ها بر حسب ریسک R):
    • هدف ۱: اولین سطح مهم بعد از first_min و نه دورتر از first_max؛ اگر چنین سطحی نبود، هدف ۱ در حدود ۰٫۸R (نوع MID).
    • هدف‌های بعدی: سطح مهم بعدی؛ سطحی که کمتر از min_gap از هدف قبلی فاصله دارد ادغام می‌شود؛ اگر فاصله بیش از max_gap بود هدف‌های میانی (حداکثر ~step) اضافه می‌شود.
    خروجی: [(قیمت, R, نوع)]"""
    import math
    pts = sorted(((x - Ea) * d / risk, x, k) for x, _st, k in levels if (x - Ea) * d / risk >= 0.2)
    out, cur = [], 0.0
    for r, x, k in pts:
        if r > cap or len(out) >= n:
            break
        if not out:
            if r < first_min:
                continue
            if r > first_max:                                         # اولین سطح مهم خیلی دور است ← هدف ۱ نزدیک‌تر
                r1 = 0.8
                out.append((Ea + d * r1 * risk, r1, "MID")); cur = r1
            else:
                out.append((x, r, k)); cur = r
                continue
        if r - cur < min_gap:
            continue
        gap = r - cur
        if gap > max_gap:
            m = int(math.ceil(gap / step))
            for j in range(1, m):
                if len(out) < n:
                    rj = cur + gap * j / m
                    out.append((Ea + d * rj * risk, rj, "MID"))
        if len(out) < n:
            out.append((x, r, k)); cur = r
    if not out:
        out.append((Ea + d * 0.8 * risk, 0.8, "PROJ"))
    while len(out) < n:
        cur = out[-1][1] + step
        if cur > cap + 3:
            break
        out.append((Ea + d * cur * risk, cur, "PROJ"))
    return out[:n]
