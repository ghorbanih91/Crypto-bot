"""سیگنال اسپات: فقط در محدوده‌های مهم حمایتی تایم‌فریم بالا (کف هفتگی + کف/ناحیهٔ روزانه) در جهت روند صعودی هفتگی،
با تأیید تایم‌فریم پایین‌تر (۴ساعته). حد ضرر = ابطال حمایت (بسته شدن ۴ساعته زیر آن)، اهداف روی مقاومت‌های مهم روزانه/هفتگی."""
from . import learn
from .classic import sr_levels
from .targets import important_levels, pick_targets

MAX_SPOT = 10
W_TP = (0.34, 0.33, 0.33)


def _no(diag, why):
    if diag is not None:
        diag.update(why=why, score=0)
    return None


def _zones(an, atr, long_only=True):
    z = []
    for _, q in an["sl"][-8:]:
        z.append((q - 0.3 * atr, q + 0.5 * atr, "کف"))
    for lst in (an["fvg"], an["ob"]):
        for f in lst:
            if f["dir"] == 1:
                z.append((f["bot"], f["top"], "FVG/OB"))
    for lv in sr_levels(an):
        z.append((lv - 0.4 * atr, lv + 0.4 * atr, "S/R"))
    return z


def find_spot(sym, aw, ad, a4, price=None, diag=None):
    if len(aw["c"]) < 40 or len(ad["c"]) < 60 or len(a4["c"]) < 40:
        return _no(diag, "داده کافی نیست")
    p = float(price) if price else float(ad["c"].c[-1])
    atr_d, atr_w = float(ad["atr"][-1]), float(aw["atr"][-1])
    if aw["trend"] != 1:
        return _no(diag, "روند هفتگی صعودی نیست")
    wz = [(b, t, f"{k} هفتگی") for b, t, k in _zones(aw, atr_w) if b - 0.2 * atr_d <= p <= t + 0.3 * atr_d]
    if not wz:
        return _no(diag, "قیمت در محدودهٔ حمایت هفتگی نیست")
    dz = [(b, t, f"{k} روزانه") for b, t, k in _zones(ad, atr_d) if b <= p <= t + 0.3 * atr_d]
    if not dz:
        return _no(diag, "قیمت در محدودهٔ حمایت روزانه نیست")
    n4 = len(a4["c"])
    ev = [e for e in a4["events"] if e["dir"] == 1 and n4 - 1 - e["i"] <= 18]
    if not ev:
        return _no(diag, "تأیید ۴ساعته (ساختار صعودی تازه) نیست")
    c4 = a4["c"]
    if not (c4.c[-1] > c4.o[-1]):
        return _no(diag, "کندل ۴ساعتهٔ تأیید نیست")
    sup_bot = min(b for b, _, _ in wz)
    sl = sup_bot - 0.5 * atr_d * learn.STOP_MULT[0]
    risk = p - sl
    if risk <= 0 or risk / p > 0.30:
        return _no(diag, "حد ضرر خیلی دور")
    if risk / p < 0.02:
        return _no(diag, "حد ضرر خیلی نزدیک")
    levels = important_levels(1, p, ad, aw, aw)
    ts = pick_targets(1, p, risk, levels, n=3, min1=1.5, cap=12.0)
    if len(ts) < 2:
        return _no(diag, "سطح مهمی برای هدف نیست")
    tps = [t[0] for t in ts]
    kinds = [t[2] for t in ts]
    if len(tps) < 3:
        tps.append(p + max(1.4 * (tps[-1] - p), (tps[-1] - p) + risk)); kinds.append("PROJ")
    tp1, tp2, tp3 = tps
    score = 5
    why = ["روند هفتگی صعودی", "قیمت در حمایت هفتگی: " + wz[0][2], "قیمت در حمایت روزانه: " + dz[0][2], "تأیید ۴ساعته: ساختار صعودی تازه", "اهداف روی مقاومت‌های مهم"]
    if ad["trend"] == 1:
        score += 1; why.append("روند روزانه هم صعودی")
    if any(w[0] <= d[1] and w[1] >= d[0] for w in wz for d in dz):
        score += 1; why.append("هم‌پوشانی حمایت هفتگی و روزانه")
    if any(p - q <= 0.6 * atr_d for _, q in aw["sl"][-4:] if p >= q):
        score += 1; why.append("نزدیک کف سوئینگ هفتگی")
    if float(ad["rsi"][-1]) < 55:
        score += 1; why.append(f"RSI روزانه مناسب ({float(ad['rsi'][-1]):.0f})")
    if float(ad["ema50"][-1]) > float(ad["ema50"][-10]):
        score += 1; why.append("EMA50 روزانه صعودی")
    score += learn.adjust(why)
    if diag is not None:
        diag.update(why="امتیاز کافی نیست", score=int(score))
    zlo, zhi = max(sup_bot, p - 1.5 * atr_d), p + 0.2 * atr_d
    return dict(model="spot", sym=sym, tf="1D", dir=1, entry=p, zone=[float(zlo), float(zhi)], sl=float(sl), tp1=float(tp1), tp2=float(tp2), tp3=float(tp3),
                rr1=(tp1 - p) / risk, rr2=(tp2 - p) / risk, rr3=(tp3 - p) / risk, rr=(tp2 - p) / risk, score=int(score), why=why, tp_kinds=kinds, be=True,
                tl=None, closed=0.0, rr_acc=0.0, status="open", t=float(ad["c"].t[-1]))


def resolve_spot(sig, c4):
    """کندل‌های بستهٔ ۴ساعته: TP با high؛ حد ضرر با «بسته شدن» ۴ساعته زیر سطح؛ بعد از TP1 حد ضرر روی ورود (BE)."""
    E, SL = sig["entry"], sig["sl"]
    tps = [sig["tp1"], sig["tp2"], sig["tp3"]]
    risk = max(E - SL, 1e-12)
    stage = {"open": 0, "tp1": 1, "tp2": 2}
    status0 = sig.setdefault("status", "open")
    for i in range(len(c4.t)):
        t = float(c4.t[i])
        if t <= sig.get("last_t", sig["t"]):
            continue
        hi, cl = float(c4.h[i]), float(c4.c[i])
        st = sig["status"]
        stop = SL if (st == "open" or not sig.get("be", True)) else E
        if cl <= stop:
            sig["rr_acc"] += (1 - sig["closed"]) * (stop - E) / risk
            sig.update(status="sl" if st == "open" else "be", r=float(sig["rr_acc"]), end_t=t, last_t=t); break
        k = stage.get(sig["status"], 3)
        while k < 3 and hi >= tps[k]:
            sig["rr_acc"] += W_TP[k] * (tps[k] - E) / risk; sig["closed"] += W_TP[k]
            k += 1
            sig["status"] = ("tp1", "tp2", "tp3")[k - 1]; sig[f"tp{k}_t"] = t
        sig["last_t"] = t
        if sig["status"] == "tp3":
            sig.update(r=float(sig["rr_acc"]), end_t=t); break
        if t - sig.get("ts", sig["t"]) > 120 * 86400:
            sig.update(status="be" if sig["status"] != "open" else "expired", r=float(sig["rr_acc"]), end_t=t); break
    sig["r_partial"] = float(sig.get("rr_acc", 0.0))
    return sig["status"] != status0
