"""پیگیری سیگنال‌های قدیمیِ ۳هدفه (فقط برای سیگنال‌های مدل C که قبل از نسخهٔ ۵هدفی صادر شده‌اند)."""
W_TP = (0.4, 0.3, 0.3)       # سهم بستن پوزیشن در هر هدف


def resolve2(sig, c):
    """به‌روزرسانی مدل B: E2 فقط قبل از TP1 پر می‌شود؛ ۴۰٪ در TP1، ۳۰٪ در TP2، ۳۰٪ در TP3؛ بعد از TP1 حد ضرر روی E1."""
    d = sig["dir"]
    E1, E2, SL = sig["entry"], sig["entry2"], sig["sl"]
    tps = [sig["tp1"], sig["tp2"], sig["tp3"]]
    risk1, risk2 = max(abs(E1 - SL), 1e-12), max(abs(E2 - SL), 1e-12)
    stage_of = {"open": 0, "tp1": 1, "tp2": 2}
    status0 = sig.setdefault("status", "open")

    def legs(x):
        r = 0.5 * ((x - E1) * d / risk1)
        if sig.get("e2"):
            r += 0.5 * ((x - E2) * d / risk2)
        return r

    for i in range(len(c.t)):
        if c.t[i] <= sig.get("last_t", sig["t"]):
            continue
        hi, lo = c.h[i], c.l[i]
        st = sig["status"]
        if st == "open" and not sig.get("e2") and ((d == 1 and lo <= E2) or (d == -1 and hi >= E2)):
            sig["e2"] = True
        adv = ((E1 - lo) if d == 1 else (hi - E1)) / risk1          # بیشینهٔ حرکت خلاف جهت (MAE) و به نفع (MFE) بر حسب R
        fav = ((hi - E1) if d == 1 else (E1 - lo)) / risk1
        sig["mae"] = float(max(sig.get("mae", 0.0), adv)); sig["mfe"] = float(max(sig.get("mfe", 0.0), fav))
        stop = SL if (st == "open" or not sig.get("be", True)) else E1
        if (lo <= stop) if d == 1 else (hi >= stop):
            sig["rr_acc"] += (1 - sig["closed"]) * legs(stop)
            sig.update(status="sl" if st == "open" else "be", r=float(sig["rr_acc"]), end_t=float(c.t[i]))
            sig["last_t"] = float(c.t[i]); break
        k = stage_of.get(sig["status"], 3)
        while k < 3 and ((hi >= tps[k]) if d == 1 else (lo <= tps[k])):
            sig["rr_acc"] += W_TP[k] * legs(tps[k]); sig["closed"] += W_TP[k]
            k += 1
            sig["status"] = ("tp1", "tp2", "tp3")[k - 1]
            sig[f"tp{k}_t"] = float(c.t[i])
        sig["last_t"] = float(c.t[i])
        if sig["status"] == "tp3":
            sig.update(r=float(sig["rr_acc"]), end_t=float(c.t[i])); break
        if c.t[i] - sig.get("ts", sig["t"]) > 72 * 3600:
            if sig["status"] == "open":
                sig.update(status="expired", r=0.0)
            else:
                sig["rr_acc"] += (1 - sig["closed"]) * legs(E1)
                sig.update(status="be", r=float(sig["rr_acc"]))
            sig["end_t"] = float(c.t[i]); break
    sig["r_partial"] = float(sig.get("rr_acc", 0.0))
    return sig["status"] != status0
