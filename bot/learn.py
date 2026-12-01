"""یادگیری از نتیجهٔ سیگنال‌ها: بررسی بعد از هر استاپ، آمار هر عامل، تنظیم محدود امتیاز و ضریب حد ضرر."""
import math, re

STOP_MULT = [1.0]        # ضریب فاصلهٔ حد ضرر (۰.۹ تا ۱.۶)
ADJ = {}                 # تنظیم امتیاز هر عامل (−۲ تا +۲)
WIN = ("tp1", "tp2", "tp3", "be")


def tag(w):
    return re.sub(r"[0-9۰-۹().:/%]+", "", w).strip()[:42]


def adjust(why):
    return max(-3, min(3, sum(ADJ.get(tag(w), 0) for w in why)))


def load_from(state):
    L = state.get("learn", {})
    ADJ.clear(); ADJ.update(L.get("adj", {}))
    STOP_MULT[0] = float(L.get("stop_mult", 1.0))


def decided(sigs):
    return [s for s in sigs if s.get("status") in WIN or s.get("status") == "sl"]


def factor_table(sigs):
    ds = decided(sigs)
    tot_w = sum(1 for s in ds if s["status"] in WIN)
    rows = {}
    for s in ds:
        win = s["status"] in WIN
        for t in {tag(w) for w in s.get("why", []) if tag(w)}:
            r = rows.setdefault(t, [0, 0])
            r[0 if win else 1] += 1
    out = []
    for t, (w, l) in rows.items():
        n = w + l
        out.append(dict(tag=t, n=n, wins=w, losses=l, winrate=w / n * 100, adj=ADJ.get(t, 0)))
    return sorted(out, key=lambda x: -x["n"]), (tot_w / len(ds) * 100 if ds else 0.0), len(ds)


def postmortem(s, c1):
    """بعد از استاپ: آیا قیمت ظرف ۶ ساعت به TP1 رسید (شکار استاپ) یا ادامهٔ خلاف جهت داد؟"""
    d = s["dir"]
    risk = max(abs(s["entry"] - s["sl"]), 1e-12)
    t0 = s.get("end_t", s.get("last_t", 0))
    m = (c1.t > t0) & (c1.t <= t0 + 6 * 3600)
    if m.sum() < 10:
        return None
    h, l = c1.h[m], c1.l[m]
    rev = bool(h.max() >= s["tp1"]) if d == 1 else bool(l.min() <= s["tp1"])
    extra = float((s["sl"] - l.min()) / risk) if d == 1 else float((h.max() - s["sl"]) / risk)
    return dict(rev=rev, extra=round(max(extra, 0.0), 2))


def update(state):
    """آمار عامل‌ها را بروز می‌کند؛ تغییرات (برای اعلان) برمی‌گرداند. تغییرات کم و محدودند."""
    sigs = state.get("signals", [])
    rows, overall, n = factor_table(sigs)
    L = state.setdefault("learn", {})
    changes = []
    if n >= 15:
        p = max(0.05, min(0.95, overall / 100))
        new = {}
        for r in rows:
            if r["n"] < 12:
                continue
            se = math.sqrt(p * (1 - p) / r["n"])
            z = (r["winrate"] / 100 - p) / se
            a = 2 if z >= 2.5 else 1 if z >= 1.5 else -2 if z <= -2.5 else -1 if z <= -1.5 else 0
            if a:
                new[r["tag"]] = a
        for t in set(new) | set(ADJ):
            if new.get(t, 0) != ADJ.get(t, 0):
                changes.append(f"عامل «{t}»: امتیاز {ADJ.get(t, 0):+d} ← {new.get(t, 0):+d}")
        ADJ.clear(); ADJ.update(new)
        L["adj"] = dict(new)
    pm = [s["pm"] for s in sigs if s.get("pm")]
    if len(pm) >= 8:
        frac = sum(1 for x in pm if x["rev"]) / len(pm)
        old = STOP_MULT[0]
        if frac >= 0.40:
            STOP_MULT[0] = min(1.6, round(old + 0.1, 2))
        elif frac <= 0.15:
            STOP_MULT[0] = max(0.9, round(old - 0.05, 2))
        if STOP_MULT[0] != old:
            changes.append(f"ضریب حد ضرر: {old} ← {STOP_MULT[0]} ({frac * 100:.0f}٪ استاپ‌ها بعداً به TP1 رسیدند)")
        L["stop_frac"] = round(frac, 2)
    L["stop_mult"] = STOP_MULT[0]
    L["n_decided"], L["overall_wr"] = n, round(overall, 1)
    return changes


def report_text(state):
    rows, overall, n = factor_table(state.get("signals", []))
    L = state.get("learn", {})
    out = ["🧪 <b>یادگیری از نتایج</b>", f"سیگنال‌های تعیین‌تکلیف‌شده: {n} | وین‌ریت کل: {overall:.0f}٪",
           f"ضریب حد ضرر: ×{STOP_MULT[0]}" + (f" | استاپ‌هایی که بعداً به TP1 رسیدند: {L['stop_frac'] * 100:.0f}٪" if "stop_frac" in L else "")]
    good = sorted([r for r in rows if r["n"] >= 5], key=lambda r: -r["winrate"])
    if good:
        out += ["", "✅ عامل‌های قوی‌تر:"] + [f"• {r['tag']}: {r['wins']}/{r['n']} ({r['winrate']:.0f}٪){f' [امتیاز {r['adj']:+d}]' if r['adj'] else ''}" for r in good[:5]]
        out += ["", "⚠️ عامل‌های ضعیف‌تر:"] + [f"• {r['tag']}: {r['wins']}/{r['n']} ({r['winrate']:.0f}٪){f' [امتیاز {r['adj']:+d}]' if r['adj'] else ''}" for r in good[::-1][:5]]
    out += ["", "ℹ️ تغییرات خودکار فقط وقتی داده کافی باشد (≥۱۲ نمونه برای هر عامل، ≥۸ استاپ بررسی‌شده) و محدود انجام می‌شود."]
    return "\n".join(out)
