import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle
from .util import fmt

BG, FG, UP, DN = "#0f1520", "#c8d1e0", "#26a69a", "#ef5350"


def _shape(t):
    try:  # برای واترمارک فارسی (اگر کتابخانه‌ها نصب باشند)
        import arabic_reshaper
        from bidi.algorithm import get_display
        return get_display(arabic_reshaper.reshape(t))
    except Exception:
        return t


def _spread(items, ylo, yhi, gap):
    """جلوگیری از روی هم افتادن برچسب‌ها: (y, text, color) → موقعیت‌های جدید."""
    items = sorted(items, key=lambda x: x[0])
    pos = []
    for y, *_ in items:
        pos.append(y if not pos else max(y, pos[-1] + gap))
    over = pos[-1] - yhi if pos else 0
    if over > 0:
        pos = [p - over for p in pos]
        for i in range(len(pos) - 2, -1, -1):
            pos[i] = min(pos[i], pos[i + 1] - gap)
    return [(p, it) for p, it in zip(pos, items)]


def draw(an, path, title, sig=None, n=90, watermark="", banner=None):
    c = an["c"]
    N = len(c)
    s = max(0, N - n)
    price = float(c.c[-1])
    lo0, hi0 = c.l[s:].min(), c.h[s:].max()
    ys0 = [lo0, hi0] + ([sig["sl"], sig["tp2"]] if sig else [])
    pad0 = (max(ys0) - min(ys0)) * 0.05
    ylo, yhi = min(ys0) - pad0, max(ys0) + pad0
    inside = lambda y: ylo <= y <= yhi
    W, M = N - s, (34 if sig else 17)

    fig, ax = plt.subplots(figsize=(11, 6.2), dpi=110)
    fig.patch.set_facecolor(BG); ax.set_facecolor(BG)
    for i in range(s, N):
        x = i - s
        col = UP if c.c[i] >= c.o[i] else DN
        ax.vlines(x, c.l[i], c.h[i], color=col, lw=0.8)
        ax.add_patch(Rectangle((x - 0.32, min(c.o[i], c.c[i])), 0.64, max(abs(c.c[i] - c.o[i]), 1e-9), color=col))

    labels = []  # (y, text, color) → حاشیهٔ راست (فقط چارت‌های غیرسیگنال)
    near = lambda lst, f: sorted([z for z in lst if inside(z["top"]) and inside(z["bot"]) and z["i"] >= s - 30],
                                 key=lambda z: abs((z["top"] + z["bot"]) / 2 - price))[:f]
    a_fv = 0.07 if sig else 0.11
    for f in near(an["fvg"], 1 if sig else 3):
        x0 = max(0, f["i"] - s)
        col = UP if f["dir"] == 1 else DN
        ax.add_patch(Rectangle((x0, f["bot"]), W - x0, f["top"] - f["bot"], color=col, alpha=a_fv, lw=0))
        if not sig:
            labels.append(((f["top"] + f["bot"]) / 2, "FVG", col))
    for z in near(an["ob"], 1 if sig else 2):
        x0 = max(0, z["i"] - s)
        ax.add_patch(Rectangle((x0, z["bot"]), W - x0, z["top"] - z["bot"], facecolor="none", edgecolor="#f0b90b", lw=0.8, ls="--", alpha=0.55))
        if not sig:
            labels.append(((z["top"] + z["bot"]) / 2, "OB", "#f0b90b"))
    if sig and sig.get("zone"):          # ناحیهٔ ورود سیگنال (کمرنگ، با برچسب کوچک داخل چارت)
        zb, zt = sig["zone"]
        if inside(zb) or inside(zt):
            ax.add_patch(Rectangle((max(0, N - 40 - s), zb), W - max(0, N - 40 - s), zt - zb, color="#4c8bf5", alpha=0.13, lw=0))
            ax.text(max(0, N - 40 - s) + 0.5, zt, sig.get("zone_kind", "ZONE"), color="#8ab4f8", fontsize=7.5, va="bottom")
    if not sig:
        pools = [(p["level"], "EQH") for p in an["liq"]["hi"] if inside(p["level"])] + \
                [(p["level"], "EQL") for p in an["liq"]["lo"] if inside(p["level"])]
        for lvl, lab in sorted(pools, key=lambda x: abs(x[0] - price))[:2]:
            ax.hlines(lvl, 0, W, color="#b388ff", lw=0.8, ls="-.", alpha=0.7)
            labels.append((lvl, lab, "#b388ff"))
    last_x = -99
    for e in [e for e in an["events"] if e["i"] >= s][-(2 if sig else 3):]:
        x = e["i"] - s
        ax.hlines(e["level"], max(0, x - 14), x, color="#8ab4f8", lw=0.8, ls=":", alpha=0.8)
        if x - last_x >= 9 and inside(e["level"]):
            dy = (yhi - ylo) * 0.012
            ax.text(x - 7, e["level"] + (dy if e["dir"] == 1 else -dy), e["kind"], color="#8ab4f8", fontsize=8, ha="center",
                    va="bottom" if e["dir"] == 1 else "top", clip_on=True)
            last_x = x
    for e in [e for e in an["sweeps"] if e["i"] >= s][-1:]:
        y = c.h[e["i"]] if e["dir"] == -1 else c.l[e["i"]]
        ax.annotate("Sweep", (e["i"] - s, y), xytext=(0, 14 if e["dir"] == -1 else -14), textcoords="offset points",
                    color="#ffab40", fontsize=8, ha="center", arrowprops=dict(arrowstyle="-", color="#ffab40", lw=0.7))
    tags = []
    if sig:
        if sig.get("tl"):
            t = sig["tl"]
            x1 = t["i1"] - s
            slope = (t["p2"] - t["p1"]) / max(1, t["i2"] - t["i1"])
            ax.plot([x1, W - 1], [t["p1"], t["p1"] + slope * (W - 1 - x1)], color="#ffd54f", lw=1.0, alpha=0.8)
        # ابزار پوزیشن (مثل تریدینگ‌ویو): جعبهٔ سبز تا هدف و قرمز تا حد ضرر، جلوی چارت
        xa, xb = W - 0.5, W + 17
        for a, b, col in ((sig["entry"], sig["sl"], DN), (sig["entry"], sig["tp2"], UP)):
            ax.add_patch(Rectangle((xa, min(a, b)), xb - xa, abs(b - a), color=col, alpha=0.2, lw=0, zorder=3))
        ax.hlines(sig["entry"], 0, xb, color="#ffffff", lw=0.7, ls=":", alpha=0.45, zorder=3)
        for key, col, txt in (("entry", "#9aa5b8", "ENTRY"), ("sl", DN, "SL"), ("tp1", UP, "TP1"), ("tp2", UP, "TP2")):
            ax.hlines(sig[key], xa, xb, color=col, lw=1.8, zorder=4)
            tags.append((sig[key], f"{txt}  {fmt(sig[key])}", col))
    gap = (yhi - ylo) * 0.045
    for p, (y, text, col) in _spread(labels, ylo, yhi, gap):
        ax.plot([W, W + 0.8], [y, p], color=col, lw=0.6, alpha=0.7, clip_on=False)
        ax.text(W + 1.0, p, text, color=col, fontsize=8, va="center", ha="left")
    for p, (y, text, col) in _spread(tags, ylo, yhi, gap):
        ax.text(W + 17.6, p, text, color="white", fontsize=9, fontweight="bold", va="center", ha="left", zorder=6,
                bbox=dict(boxstyle="round,pad=0.28", facecolor=col, edgecolor="none"))
    ax.axhline(price, color="#8aa0c0", lw=0.5, ls=":")
    ax.set_xlim(-1, W + M)
    ax.set_ylim(ylo, yhi)
    ax.set_title(title, color=FG, fontsize=12)
    ax.tick_params(colors=FG, labelsize=8)
    ax.set_xticks([])
    for sp in ax.spines.values():
        sp.set_color("#2a3345")
    ax.grid(color="#1c2535", lw=0.5)
    if banner:
        ax.text(0.015, 0.96, banner[0], transform=ax.transAxes, fontsize=17, fontweight="bold", color=banner[1], va="top",
                bbox=dict(boxstyle="round,pad=0.4", facecolor="#0f1520", edgecolor=banner[1], alpha=0.9))
    if watermark:
        wm = _shape(watermark)
        fig.text(0.46, 0.5, wm, fontsize=46, color="white", alpha=0.07, ha="center", va="center", rotation=22)
        fig.text(0.015, 0.012, wm, fontsize=9, color="white", alpha=0.45, ha="left", va="bottom")
    fig.tight_layout()
    fig.savefig(path, facecolor=BG)
    plt.close(fig)
    return path


def card(path, heading, rows, footer="", watermark="", color="#4c8bf5"):
    """کارت اطلاعاتی (قیمت‌ها/اخبار): rows = [(label, value, color)]"""
    import textwrap
    fig = plt.figure(figsize=(9, 5), dpi=110)
    fig.patch.set_facecolor(BG)
    fig.text(0.05, 0.9, heading, fontsize=20, fontweight="bold", color=color, va="top")
    y = 0.72
    for label, value, col in rows:
        if label:
            fig.text(0.05, y, label, fontsize=13, color="#8aa0c0", va="top")
            y -= 0.075
        for line in textwrap.wrap(value, 46)[:5]:
            fig.text(0.05, y, line, fontsize=19 if label else 16, color=col or FG, va="top")
            y -= 0.085
        y -= 0.03
    if footer:
        fig.text(0.05, 0.05, footer, fontsize=10, color="#6f7f99")
    if watermark:
        wm = _shape(watermark)
        fig.text(0.5, 0.45, wm, fontsize=42, color="white", alpha=0.06, ha="center", va="center", rotation=20)
        fig.text(0.95, 0.05, wm, fontsize=10, color="white", alpha=0.45, ha="right")
    fig.savefig(path, facecolor=BG)
    plt.close(fig)
    return path
