import matplotlib
matplotlib.use("Agg")
import datetime as _dt
import numpy as np
import matplotlib.pyplot as plt
from matplotlib.ticker import FuncFormatter
from zoneinfo import ZoneInfo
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


def draw(an, path, title, sig=None, n=90, watermark="", banner=None, new=False):
    c = an["c"]
    N = len(c)
    s = max(0, N - n)
    idx_sig = N
    if sig and sig.get("t"):
        idx_sig = int(np.searchsorted(c.t, sig["t"], side="right"))      # تعداد کندل‌های بسته‌شده تا لحظهٔ سیگنال
        if idx_sig < N and not new:                                        # نمودار نتیجه: ادامهٔ کندل‌ها روی ابزار پوزیشن
            s = max(0, min(N - n, idx_sig - 28), N - 170)
    price = float(c.c[-1])
    lo0, hi0 = c.l[s:].min(), c.h[s:].max()
    far = (sig.get("tp3") or sig["tp2"]) if sig else None
    ys0 = [lo0, hi0] + ([sig["sl"], far] if sig else [])
    pad0 = (max(ys0) - min(ys0)) * 0.05
    ylo, yhi = min(ys0) - pad0, max(ys0) + pad0
    inside = lambda y: ylo <= y <= yhi
    W, M = N - s, ((34 if (new or idx_sig >= N) else 21) if sig else 17)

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
            ax.text(max(0, N - 40 - s) + 0.5, zt, str(sig.get("zone_kind", "ZONE")).replace("۴ساعته", "4H").replace("۱ساعته", "1H"), color="#8ab4f8", fontsize=7.5, va="bottom")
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
    tags, tag_x = [], W + 17.6
    if sig:
        if sig.get("tl"):
            t = sig["tl"]
            slope = (t["p2"] - t["p1"]) / max(1, t["i2"] - t["i1"])
            i0 = max(t["i1"], s)
            ax.plot([i0 - s, N - 1 - s], [t["p1"] + slope * (i0 - t["i1"]), t["p1"] + slope * (N - 1 - t["i1"])], color="#ffd54f", lw=1.1, alpha=0.9)
            ax.text(i0 - s + 0.5, t["p1"] + slope * (i0 - t["i1"]), "TL", color="#ffd54f", fontsize=7.5, va="bottom")
        # ابزار پوزیشن (مثل تریدینگ‌ویو): جعبهٔ سبز تا آخرین هدف و قرمز تا حد ضرر، از لحظهٔ ورود
        is_new = new or idx_sig >= N
        xa = (idx_sig - s - 0.5) if idx_sig < N else (W - 0.5)
        xmax = W + 17 if is_new else W + 3
        xb = xmax
        if sig.get("end_t"):
            xb = min(xmax, int(np.searchsorted(c.t, sig["end_t"], side="right")) - 1 - s + 0.5)
        xb = max(xb, xa + 2)
        for a, b, col in ((sig["entry"], sig["sl"], DN), (sig["entry"], far, UP)):
            ax.add_patch(Rectangle((xa, min(a, b)), xb - xa, abs(b - a), color=col, alpha=0.2, lw=0, zorder=3))
        ax.hlines(sig["entry"], 0, xmax, color="#ffffff", lw=0.7, ls=":", alpha=0.45, zorder=3)
        if sig.get("status") == "pending" and "entry2" in sig:
            zl, zh = sorted((sig["entry"], sig["entry2"]))
            ax.add_patch(Rectangle((xa, zl), xb - xa, zh - zl, color="#4c8bf5", alpha=0.28, lw=0, zorder=3))
        lv = [("entry", "#9aa5b8", "ENTRY" if "entry2" not in sig else "ENTRY 1"), ("sl", DN, "SL")]
        if "entry2" in sig:
            lv.insert(1, ("entry2", "#7f8aa3", "ENTRY 2"))
        lv += [(k, UP, k.upper()) for k in ("tp1", "tp2", "tp3") if k in sig]
        for key, col, txt in lv:
            ax.hlines(sig[key], xa, xb, color=col, lw=1.8, zorder=4, ls="--" if key == "entry2" else "-")
            if xb < xmax:
                ax.hlines(sig[key], xb, xmax, color=col, lw=0.6, ls=":", alpha=0.5, zorder=3)
            kk = {"tp1": 0, "tp2": 1, "tp3": 2}.get(key)
            kinds = sig.get("tp_kinds") or []
            extra = f" · {kinds[kk].lower() if kinds[kk] == 'PROJ' else kinds[kk]}" if kk is not None and kk < len(kinds) else ""
            tags.append((sig[key], f"{txt}  {fmt(sig[key])}{extra}", col))
        hit = {"sl": ("sl", DN), "tp1": ("tp1", UP), "tp2": ("tp2", UP), "tp3": ("tp3", UP), "be": ("entry", "#9aa5b8")}.get(sig.get("status"))
        if sig.get("end_t") and hit and hit[0] in sig:
            kk = "tp2" if (sig.get("status") == "tp2" and sig.get("model") != "v2") else hit[0]
            ax.plot([xb - 0.5], [sig[kk]], marker="o", markersize=9, color="white", markeredgecolor=hit[1], markeredgewidth=2, zorder=7)
        tag_x = xmax + 0.6
    gap = (yhi - ylo) * 0.045
    for p, (y, text, col) in _spread(labels, ylo, yhi, gap):
        ax.plot([W, W + 0.8], [y, p], color=col, lw=0.6, alpha=0.7, clip_on=False)
        ax.text(W + 1.0, p, text, color=col, fontsize=8, va="center", ha="left")
    for p, (y, text, col) in _spread(tags, ylo, yhi, gap):
        ax.text(tag_x, p, text, color="white", fontsize=9, fontweight="bold", va="center", ha="left", zorder=6,
                bbox=dict(boxstyle="round,pad=0.28", facecolor=col, edgecolor="none"))
    ax.axhline(price, color="#8aa0c0", lw=0.5, ls=":")
    ax.set_xlim(-1, W + M)
    ax.set_ylim(ylo, yhi)
    ax.set_title(title, color=FG, fontsize=12)
    ax.tick_params(colors=FG, labelsize=8)
    step = max(1, (N - s) // 6)
    pos_t = list(range(0, N - s, step))
    day = (c.t[1] - c.t[0]) >= 14400 if N > 1 else False
    tz = ZoneInfo("Asia/Tehran")
    ax.set_xticks(pos_t)
    ax.set_xticklabels([_dt.datetime.fromtimestamp(float(c.t[s + k]), tz).strftime("%m/%d" if day else "%H:%M") for k in pos_t], fontsize=7.5, color=FG)
    ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: fmt(v)))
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


def stats_image(rep, path, watermark=""):
    """تصویر آمار برای تلگرام: منحنی سرمایه (٪ حساب)، افت از اوج و سود/زیان روزانه."""
    cv, dl = rep.get("curve") or [], rep.get("daily") or []
    fig, axs = plt.subplots(3, 1, figsize=(10, 9), dpi=110, gridspec_kw=dict(height_ratios=[3, 1.3, 2]))
    fig.patch.set_facecolor(BG)
    for a in axs:
        a.set_facecolor(BG); a.tick_params(colors=FG, labelsize=9)
        for sp in a.spines.values():
            sp.set_color("#2a3345")
        a.grid(color="#222d42", lw=0.6)
    tot = rep.get("total_pct", 0.0)
    col = UP if tot >= 0 else DN
    if len(cv) >= 2:
        y = [c[2] - 100 for c in cv]
        axs[0].plot(range(len(y)), y, color=col, lw=2); axs[0].fill_between(range(len(y)), y, 0, color=col, alpha=0.2)
        axs[1].fill_between(range(len(cv)), [-c[3] for c in cv], 0, color=DN, alpha=0.5)
    axs[0].axhline(0, color="#8aa0c0", ls="--", lw=0.8)
    axs[0].set_title(f"Equity (risk {rep.get('risk_pct', 1)}%/trade): {tot:+.2f}%  |  {rep.get('total_r', 0):+.1f}R  |  PF {rep.get('profit_factor')}  |  MaxDD -{rep.get('max_dd_pct', 0):.1f}%",
                     color=FG, fontsize=11, loc="left")
    axs[0].yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:.0f}%"))
    axs[1].set_title("Drawdown", color=FG, fontsize=10, loc="left")
    axs[1].yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:.0f}%"))
    if dl:
        v = [d["r"] * rep.get("risk_pct", 1) for d in dl]
        axs[2].bar(range(len(v)), v, color=[UP if x >= 0 else DN for x in v])
        axs[2].set_xticks(range(0, len(dl), max(1, len(dl) // 8)))
        axs[2].set_xticklabels([dl[i]["d"][5:] for i in range(0, len(dl), max(1, len(dl) // 8))])
    axs[2].set_title("Daily P/L (%)", color=FG, fontsize=10, loc="left")
    axs[2].axhline(0, color="#8aa0c0", lw=0.8)
    if watermark:
        fig.text(0.97, 0.01, _shape(watermark), fontsize=10, color="white", alpha=0.45, ha="right")
    fig.tight_layout()
    fig.savefig(path, facecolor=BG)
    plt.close(fig)
    return path
