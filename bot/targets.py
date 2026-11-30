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
