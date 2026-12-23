"""یادگیری v2 — بر پایهٔ «امید ریاضی (میانگین R)» نه فقط وین‌ریت، با وزن‌دهی زمانی و انقباض آماری.

چه چیزهایی یاد گرفته می‌شود (همه محدود، پله‌ای و قابل‌توضیح؛ تغییرات به ادمین اعلام می‌شود):
 ۱) عامل‌ها (ADJ): هر دلیل سیگنال (FVG، OB، سشن، RSI …) اگر به‌طور معنادار R بهتر/بدتر از میانگین بدهد، امتیازش ±۱ یا ±۲ می‌شود.
 ۲) بخش‌ها (SEG): هر ارز و هر ترکیب «مدل | تایم‌فریم | جهت» (مثلاً مدل A یک‌ساعته شورت) اگر ضعیف باشد امتیاز منفی می‌گیرد.
 ۳) آستانهٔ امتیاز (THR): حداقل امتیاز هر مدل تا +۲ بالاتر از مقدار تنظیم‌شده می‌رود (و دوباره پایین می‌آید) اگر دادهٔ نتایج نشان دهد.
 ۴) ضریب حد ضرر (STOP_MULT): از بررسی بعد از استاپ (آیا قیمت بعداً به TP1 رسید؟) مثل قبل.
سیگنال‌های «سایه‌ای» (shadow): سیگنال‌هایی که به‌خاطر یادگیری منتشر نشدند ولی در پس‌زمینه ردیابی می‌شوند تا یادگیری بتواند
در صورت بهتر شدن، محدودیت را برداشت (بدون آن، یادگیری فقط می‌توانست سخت‌گیرتر شود).
"""
import math, re, time
from . import trade

STOP_MULT = [1.0]        # ضریب فاصلهٔ حد ضرر (۰.۹ تا ۱.۶)
TP_SCALE = [1.0]         # ضریب فاصلهٔ اهداف (۰.۶ تا ۱.۱) — از نرخ واقعی رسیدن قیمت به هدف ۱ (MFE) یاد گرفته می‌شود
ADJ = {}                 # تنظیم امتیاز هر عامل (−۲ تا +۲)
SEG = {}                 # تنظیم امتیاز هر بخش: {"sym:BTC": -1, "mtd:v1|1H|-1": -2}
THR = {}                 # افزایش آستانهٔ امتیاز هر مدل (۰ تا ۲): {"v1": 1}
LAST_ADJ = [0]           # آخرین مجموع تنظیم امتیاز که adjust() برگرداند (برای ثبت «امتیاز خام» سیگنال)
CFG = dict(thr=1, seg=1)     # خاموش/روشن کردن از پارامترها
HALF_LIFE = 30 * 86400       # نیمه‌عمر وزن نتایج (نتایج جدیدتر مهم‌ترند)
K_SHRINK = 6.0               # قدرت انقباض به میانگین کل (کم‌دیده‌ها اغراق نشوند)
MIN_NEFF = 10                # حداقل نمونهٔ مؤثر برای یک عامل / آستانه
MIN_NEFF_SEG = 15            # حداقل نمونهٔ مؤثر برای یک بخش
FINAL = ("sl", "be", "tp1", "tp2", "tp3", "tp4", "tp5")
MN = {"v1": "A", "v2": "B", "v3": "C", "v4": "D", "vg": "G"}


def tag(w):
    return re.sub(r"[0-9۰-۹().:/%]+", "", w).strip()[:42]


def seg_keys(ctx):
    """ctx = (model, sym, tf, dir) → کلید بخش‌ها."""
    if not ctx:
        return []
    model, sym, tf, d = ctx
    return [f"sym:{str(sym).split('-')[0]}", f"mtd:{model}|{tf}|{int(d)}"]


def seg_label(k):
    kind, v = k.split(":", 1)
    if kind == "sym":
        return f"ارز {v}"
    m, tf, d = v.split("|")
    return f"مدل {MN.get(m, m)} · {tf} · {'لانگ' if d == '1' else 'شورت'}"


def adjust(why, ctx=None):
    """مجموع تنظیم امتیاز: عامل‌ها (±۳) + بخش‌ها (−۲ تا +۱)."""
    f = max(-3, min(3, sum(ADJ.get(tag(w), 0) for w in why)))
    g = max(-2, min(1, sum(SEG.get(k, 0) for k in seg_keys(ctx)))) if CFG.get("seg", 1) else 0
    tot = max(-4, min(3, f + g))
    LAST_ADJ[0] = tot
    return tot


def thr_bonus(model):
    return int(THR.get(model, 0)) if CFG.get("thr", 1) else 0


def reset():
    ADJ.clear(); SEG.clear(); THR.clear(); STOP_MULT[0] = 1.0; TP_SCALE[0] = 1.0


def load_from(state):
    L = state.get("learn", {})
    ADJ.clear(); ADJ.update(L.get("adj", {}))
    SEG.clear(); SEG.update(L.get("seg", {}))
    THR.clear(); THR.update(L.get("thr", {}))
    STOP_MULT[0] = float(L.get("stop_mult", 1.0))
    TP_SCALE[0] = float(L.get("tp_scale", 1.0))


# ───────────────────────── نمونه‌ها و آمار وزن‌دار ─────────────────────────

def final_r(s):
    """R نهایی یک سیگنال بسته‌شده (یا None اگر هنوز تعیین‌تکلیف نشده / اسپات / منقضی)."""
    if s.get("model") not in ("v3", "v4") or not trade.is_final(s) or "r" not in s:
        return None
    return float(s["r"])


def decided(sigs):
    return [s for s in sigs if final_r(s) is not None]


def items(sigs, now=None):
    now = now or time.time()
    out = []
    for s in decided(sigs):
        age = max(0.0, now - float(s.get("end_t") or s.get("ts") or now))
        model = s.get("model", "v1")
        out.append(dict(w=0.5 ** (age / HALF_LIFE), r=final_r(s), tags={tag(w) for w in s.get("why", []) if tag(w)},
                        segs=seg_keys((model, s["sym"], s["tf"], s["dir"])), model=model, win=trade.is_win(s), score=int(s.get("score", 0)), shadow=bool(s.get("shadow"))))
    return out


def agg(pairs):
    """pairs=[(w, r)] → (n_eff, mean, sum_w)."""
    sw = sum(w for w, _ in pairs)
    if sw <= 0:
        return 0.0, 0.0, 0.0
    m = sum(w * r for w, r in pairs) / sw
    sw2 = sum(w * w for w, _ in pairs)
    return sw * sw / sw2, m, sw


def shrink(m, sw, base):
    return (m * sw + K_SHRINK * base) / (sw + K_SHRINK)


def _sd(its, base):
    sw = sum(i["w"] for i in its)
    if sw <= 0:
        return 1.0
    return max(0.6, math.sqrt(sum(i["w"] * (i["r"] - base) ** 2 for i in its) / sw))


def grade(z, pos_cap=2, neg_cap=-2):
    a = 2 if z >= 2.0 else 1 if z >= 1.3 else -2 if z <= -2.0 else -1 if z <= -1.3 else 0
    return max(neg_cap, min(pos_cap, a))


def grade_h(z, old, pos_cap=2, neg_cap=-2):
    """با پسماند (hysteresis): ورود به سطح ±۱ نیاز به |z|≥۱٫۳ دارد ولی ماندن در آن تا |z|≥۰٫۶ کافی است؛ جلوی رفت‌وبرگشت ۰↔۱ را می‌گیرد."""
    g = grade(z, pos_cap, neg_cap)
    if old > 0:
        keep = 2 if z >= 1.3 else 1 if z >= 0.6 else 0
        return max(g, min(old, keep, pos_cap))
    if old < 0:
        keep = -2 if z <= -1.3 else -1 if z <= -0.6 else 0
        return min(g, max(old, keep, neg_cap))
    return g


CHANGE_COOLDOWN = 24 * 3600      # هر کلید حداکثر روزی یک بار تغییر می‌کند


def _gate(L, key, old, new, now):
    """تغییر یک کلید فقط اگر ۲۴ ساعت از آخرین تغییرش گذشته باشد (جلوگیری از نوسان و پیام‌های تکراری)."""
    if new == old:
        return new
    chg = L.setdefault("chg", {})
    if now - chg.get(key, 0) < CHANGE_COOLDOWN:
        return old
    chg[key] = now
    return new


def step(old, target):
    """حداکثر یک پله در هر به‌روزرسانی (پایداری)."""
    return old + max(-1, min(1, target - old))


def group_stats(its, keyf):
    """{کلید: [(w, r), ...]}"""
    g = {}
    for i in its:
        for k in keyf(i):
            g.setdefault(k, []).append((i["w"], i["r"]))
    return g


def factor_table(sigs):
    """برای پنل/گزارش: ردیف هر عامل (تعداد، وین‌ریت «موفق»، میانگین R داخلی و امتیاز یادگیری). خروجی سه‌تایی: (ردیف‌ها, وین‌ریت کل, تعداد)."""
    its = items(sigs)
    n = len(its)
    base = (sum(i["w"] * i["r"] for i in its) / sum(i["w"] for i in its)) if its else 0.0
    by = {}
    for i in its:
        for t in i["tags"]:
            by.setdefault(t, []).append(i)
    rows = []
    for t, v in by.items():
        pr = [(i["w"], i["r"]) for i in v]
        ne, m, sw = agg(pr)
        w_ = sum(1 for i in v if i["win"])
        rows.append(dict(tag=t, n=len(v), wins=w_, losses=len(v) - w_, winrate=(w_ / len(v) * 100), avg_r=round(m, 3), shr_r=round(shrink(m, sw, base), 3), adj=ADJ.get(t, 0)))
    overall = (sum(1 for i in its if i["win"]) / n * 100) if n else 0.0
    return sorted(rows, key=lambda x: -x["n"]), overall, n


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


def update(state, bases=None):
    """همهٔ بخش‌های یادگیری را بروز می‌کند؛ لیست تغییرات (برای اعلان به ادمین) برمی‌گردد."""
    sigs = state.get("signals", [])
    its = items(sigs)
    L = state.setdefault("learn", {})
    changes = []
    n = len(its)
    now_ = time.time()
    if n >= 15:
        sw_all = sum(i["w"] for i in its)
        base = sum(i["w"] * i["r"] for i in its) / sw_all
        sd = _sd(its, base)
        # ۱) عامل‌ها
        new = {}
        for t, pr in group_stats(its, lambda i: i["tags"]).items():
            ne, m, sw = agg(pr)
            if ne < MIN_NEFF:
                continue
            z = (shrink(m, sw, base) - base) / (sd / math.sqrt(sw + K_SHRINK))
            old = ADJ.get(t, 0)
            a = _gate(L, "f:" + t, old, step(old, grade_h(z, old)), now_)
            if a:
                new[t] = a
        for t in set(new) | set(ADJ):
            if new.get(t, 0) != ADJ.get(t, 0):
                changes.append(f"عامل «{t}»: امتیاز {ADJ.get(t, 0):+d} ← {new.get(t, 0):+d}")
        ADJ.clear(); ADJ.update(new)
        L["adj"] = dict(new)
        # ۲) بخش‌ها (ارز، مدل|تایم‌فریم|جهت): منفی تا −۲، مثبت فقط تا +۱ (اعتماد کمتر به خوش‌شانسی)
        newseg = {}
        for k, pr in group_stats(its, lambda i: i["segs"]).items():
            ne, m, sw = agg(pr)
            if ne < MIN_NEFF_SEG:
                continue
            z = (shrink(m, sw, base) - base) / (sd / math.sqrt(sw + K_SHRINK))
            old = SEG.get(k, 0)
            pcap = 0 if k.startswith("sym:") else 1          # امتیاز مثبت برای تک‌ارز نمی‌دهیم (انتخاب شانسی)؛ فقط تضعیف ارز ضعیف
            a = _gate(L, "s:" + k, old, step(old, grade_h(z, old, pos_cap=pcap, neg_cap=-2)), now_)
            if a:
                newseg[k] = a
        for k in set(newseg) | set(SEG):
            if newseg.get(k, 0) != SEG.get(k, 0):
                changes.append(f"بخش «{seg_label(k)}»: امتیاز {SEG.get(k, 0):+d} ← {newseg.get(k, 0):+d}")
        SEG.clear(); SEG.update(newseg)
        L["seg"] = dict(newseg)
        # ۳) آستانهٔ امتیاز هر مدل
        for mdl, bs in (bases or {}).items():
            its_m = [i for i in its if i["model"] == mdl]
            if len(its_m) < 20:
                continue
            st = {}
            for b in range(0, 3):
                ne, m, sw = agg([(i["w"], i["r"]) for i in its_m if i["score"] >= bs + b])
                st[b] = (ne, shrink(m, sw, base))
            elig = [b for b in st if st[b][0] >= MIN_NEFF]
            cur = int(THR.get(mdl, 0))
            if not elig or cur not in elig:
                continue
            best = max(elig, key=lambda b: (st[b][1], -b))
            new_t = cur
            if best > cur and st[best][1] - st[cur][1] >= 0.12:
                new_t = cur + 1
            elif best < cur and st[best][1] - st[cur][1] >= 0.05:
                new_t = cur - 1
            if new_t != cur:
                if new_t == 0:
                    THR.pop(mdl, None)
                else:
                    THR[mdl] = new_t
                changes.append(f"آستانهٔ امتیاز مدل {MN.get(mdl, mdl)}: +{cur} ← +{new_t} (امید ریاضی بهتر در امتیازهای بالاتر)")
        L["thr"] = dict(THR)
        L["base_r"] = round(base, 3)
    # ۴) ضریب حد ضرر (بدون تغییر نسبت به قبل)
    pm = [s["pm"] for s in sigs if s.get("pm") and not s["pm"].get("na")]
    if len(pm) >= 8:
        frac = sum(1 for x in pm if x["rev"]) / len(pm)
        old = STOP_MULT[0]
        if frac >= 0.40:
            STOP_MULT[0] = min(1.6, round(old + 0.1, 2))
        elif frac <= 0.15:
            STOP_MULT[0] = max(1.0, round(old - 0.05, 2))
        if STOP_MULT[0] != old:
            changes.append(f"ضریب حد ضرر: {old} ← {STOP_MULT[0]} ({frac * 100:.0f}٪ استاپ‌ها بعداً به TP1 رسیدند)")
        L["stop_frac"] = round(frac, 2)
    L["stop_mult"] = STOP_MULT[0]
    # ۵) کالیبراسیون اهداف: چند درصد سیگنال‌های پر‌شده واقعاً به هدف ۱ رسیدند (بر اساس بیشینهٔ حرکت به نفع معامله، MFE)؟
    fl = [s for s in sigs if s.get("model") in ("v3", "v4") and "mfe" in s and (trade.is_final(s) or trade.is_running(s)) and s.get("status") not in ("pending", "missed", "pexp", "expired")]
    if len(fl) >= 20:
        def need(s):
            r1 = max(abs(s["entry"] - s["sl"]), 1e-12)
            return (s["tp1"] - s["entry"]) * s["dir"] / r1
        rate = sum(1 for s in fl if s["mfe"] >= need(s)) / len(fl)
        old_s = TP_SCALE[0]
        if rate < 0.60:
            TP_SCALE[0] = max(0.6, round(old_s - 0.05, 2))
        elif rate > 0.80:
            TP_SCALE[0] = min(1.1, round(old_s + 0.05, 2))
        if TP_SCALE[0] != old_s:
            changes.append(f"ضریب فاصلهٔ اهداف: {old_s} ← {TP_SCALE[0]} (نرخ رسیدن به هدف ۱ = {rate * 100:.0f}٪)")
        L["tp1_touch"] = round(rate, 2)
    L["tp_scale"] = TP_SCALE[0]
    allr = [i["r"] for i in its]
    L["n_decided"] = n
    L["overall_wr"] = round(sum(1 for r in allr if r > 0.05) / max(1, sum(1 for r in allr if abs(r) > 0.05)) * 100, 1) if allr else 0.0
    L["n_shadow"] = sum(1 for i in its if i["shadow"])
    if changes:
        lg = L.setdefault("log", [])
        lg += [dict(t=int(time.time()), x=c) for c in changes]
        L["log"] = lg[-40:]
    return changes


def report_text(state):
    sigs = state.get("signals", [])
    rows, overall, n = factor_table(sigs)
    L = state.get("learn", {})
    base = L.get("base_r", 0.0)
    out = ["🧪 <b>یادگیری از نتایج (نسخهٔ ۲)</b>",
           f"معامله‌های بسته‌شده: {n} (سایه‌ای: {L.get('n_shadow', 0)}) | وین‌ریت: {overall:.0f}٪",
           f"ضریب حد ضرر: ×{STOP_MULT[0]}" + (f" | استاپ‌هایی که بعداً به TP1 رسیدند: {L['stop_frac'] * 100:.0f}٪" if "stop_frac" in L else "")]
    if THR:
        out.append("آستانهٔ امتیاز: " + " ، ".join(f"مدل {MN.get(m, m)} +{v}" for m, v in THR.items()))
    if SEG:
        out += ["", "🧭 بخش‌های تحت تنظیم:"] + [f"• {seg_label(k)}: {v:+d}" for k, v in sorted(SEG.items(), key=lambda x: x[1])[:8]]
    good = sorted([r for r in rows if r["n"] >= 8], key=lambda r: -r["shr_r"])
    if good:
        fm = lambda r: f"• {r['tag']}: {r['n']} نمونه | وین‌ریت {r['winrate']:.0f}٪" + (f" [امتیاز {r['adj']:+d}]" if r["adj"] else "")
        out += ["", "✅ عامل‌های قوی‌تر:"] + [fm(r) for r in good[:5]]
        out += ["", "⚠️ عامل‌های ضعیف‌تر:"] + [fm(r) for r in good[::-1][:5]]
    if L.get("log"):
        out += ["", "📝 آخرین تغییرات:"] + [f"• {x['x']}" for x in L["log"][-4:]]
    out += ["", f"ℹ️ تغییرات فقط با دادهٔ کافی (≥{MIN_NEFF} نمونهٔ مؤثر)، پله‌ای و با وزن بیشتر برای نتایج اخیر انجام می‌شود."]
    return "\n".join(out)
