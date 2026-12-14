"""منطق مشترک مدل‌های C و D: ۵ هدف، حد ضرر ثابت (بدون انتقال به ورود)، و سود/زیان به «درصد با اهرم».

قواعد:
• هر هدف با «لمس» قیمت (های/لو کندل ۱دقیقه‌ای) محاسبه می‌شود؛ سهم بستن پوزیشن در هدف‌ها W5 است.
• بعد از لمس هدف۱ حد ضرر جابه‌جا نمی‌شود. اگر بعد از آن حد ضرر بخورد، معامله «موفق (هدف k لمس شد)» حساب می‌شود
  (وضعیت داخلی "be" فقط یک نام قدیمی است و «سر‌به‌سر» نیست) و سود/زیان واقعی درصدی هم ثبت می‌شود.
"""
W5 = (0.30, 0.25, 0.20, 0.15, 0.10)
RUN_EXPIRE_H = 168        # سقف مدت نگه‌داشتن معامله (۷ روز)؛ بعد از آن با قیمت ورود بسته می‌شود و دلیلش «زمان» ثبت می‌شود


def n_tp(s):
    return int(s.get("n_tp", 3))


def hits(s):
    st = s.get("status", "") or ""
    k = sum(1 for i in range(1, 6) if f"tp{i}_t" in s)
    if st.startswith("tp") and st[2:].isdigit():
        k = max(k, int(st[2:]))
    return k


def is_final(s):
    st = s.get("status")
    return st in ("sl", "be") or st == f"tp{n_tp(s)}"


def is_win(s):
    """موفق = حداقل یک هدف لمس شده و معامله بسته شده است (حتی اگر بعدش حد ضرر خورده باشد)."""
    return is_final(s) and s.get("status") != "sl"


def is_running(s):
    st = s.get("status", "") or ""
    return st.startswith("tp") and st[2:].isdigit() and not is_final(s)


def rpp(s):
    """ریسک به‌درصد قیمت (فاصلهٔ حد ضرر از ورود)."""
    v = s.get("rpp")
    if v:
        return float(v)
    e = float(s.get("entry") or 0)
    return abs(e - float(s.get("sl") or e)) / e * 100 if e else 0.0


def ea(s):
    """میانگین دو ورود."""
    return (float(s["entry"]) + float(s["entry2"])) / 2


def tp_ref(s):
    """مبدأ محاسبهٔ سود هدف‌ها: اگر هر دو ورود پر شده‌اند میانگین دو ورود؛ اگر فقط ورود ۱ پر شده همان ورود ۱؛ پیش از پر شدن: میانگین (برای نمایش برنامه‌ای)."""
    if s.get("e2"):
        return ea(s)
    return float(s["entry"]) if (s.get("status") or "pending") != "pending" else ea(s)


def move_pct(s, x, lev, ref=None):
    """درصد حرکت قیمت از مبدأ ref (پیش‌فرض: میانگین دو ورود) تا x × اهرم (همیشه مثبت)."""
    e = ref if ref else ea(s)
    return abs(float(x) - e) / e * 100 * lev


def tp_pct(s, k, lev):
    """سود رسیدن به هدف k (٪ مارجین) طبق ورودی‌های پرشده."""
    return move_pct(s, s[f"tp{k}"], lev, tp_ref(s))


def sl_pct(s, lev):
    """زیان حد ضرر (٪ مارجین، منفی): همیشه از میانگین دو ورود تا حد ضرر."""
    return -move_pct(s, s["sl"], lev)


def pnl_pct(s, lev):
    """نتیجهٔ نهایی معامله (٪ مارجین):
    • حداقل یک هدف لمس شده ← از ورودی(های) پرشده تا بالاترین هدفِ لمس‌شده (ورود ۱ تنها؛ یا میانگین دو ورود اگر هر دو پر شده‌اند)
    • حد ضرر بدون هیچ هدفی ← منفیِ فاصلهٔ میانگین دو ورود تا حد ضرر.
    معامله‌های بسته‌نشده None."""
    if not is_final(s) or s.get("status") in ("expired",):
        return None
    k = hits(s)
    if k >= 1 and f"tp{k}" in s:
        return tp_pct(s, k, lev)
    if s.get("status") == "sl":
        return sl_pct(s, lev)
    return None


def open_pct(s, lev):
    """معامله در حال اجرا: سود تا بالاترین هدف لمس‌شده تا الان."""
    k = hits(s)
    return tp_pct(s, k, lev) if k >= 1 and f"tp{k}" in s else 0.0


def resolve_n(sig, c):
    """معامله‌ای که پر شده است را با کندل‌های ۱دقیقه‌ای دنبال می‌کند (E2 فقط تا قبل از هدف ۱ پر می‌شود)."""
    d = sig["dir"]
    E1, E2, SL = sig["entry"], sig["entry2"], sig["sl"]
    n = n_tp(sig)
    tps = [sig[f"tp{i}"] for i in range(1, n + 1)]
    W = W5 if n == 5 else (0.4, 0.3, 0.3)
    risk1, risk2 = max(abs(E1 - SL), 1e-12), max(abs(E2 - SL), 1e-12)
    status0 = sig.setdefault("status", "open")
    sig.setdefault("rr_acc", 0.0); sig.setdefault("closed", 0.0)

    def ef():                       # میانگین قیمت ورودیِ پرشده
        return (E1 + E2) / 2 if sig.get("e2") else E1

    def ret(x, w):                  # بازدهٔ قیمتیِ بخشی از پوزیشن که در x بسته می‌شود
        return w * (x - ef()) * d / ef()

    def legs(x):
        r = 0.5 * ((x - E1) * d / risk1)
        if sig.get("e2"):
            r += 0.5 * ((x - E2) * d / risk2)
        return r

    for i in range(len(c.t)):
        if c.t[i] <= sig.get("last_t", sig["t"]):
            continue
        hi, lo = c.h[i], c.l[i]
        k = hits(sig)
        if k == 0 and not sig.get("e2") and ((d == 1 and lo <= E2) or (d == -1 and hi >= E2)):
            sig["e2"] = True
        adv = ((E1 - lo) if d == 1 else (hi - E1)) / risk1
        fav = ((hi - E1) if d == 1 else (E1 - lo)) / risk1
        sig["mae"] = float(max(sig.get("mae", 0.0), adv)); sig["mfe"] = float(max(sig.get("mfe", 0.0), fav))
        if (lo <= SL) if d == 1 else (hi >= SL):                      # حد ضرر (همیشه ثابت؛ ابتدا بررسی می‌شود = محتاطانه)
            sig["ret_sl"] = ret(SL, 1 - sig["closed"])                   # زیان بخش باقی‌ماندهٔ پوزیشن
            sig["ret"] = sig.get("ret", 0.0) + sig["ret_sl"]
            sig["rr_acc"] += (1 - sig["closed"]) * legs(SL)
            sig.update(status="sl" if k == 0 else "be", r=float(sig["rr_acc"]), end_t=float(c.t[i]), hits=k, exit="stop", exit_px=float(SL))
            sig["last_t"] = float(c.t[i]); break
        while k < n and ((hi >= tps[k]) if d == 1 else (lo <= tps[k])):
            sig["ret"] = sig.get("ret", 0.0) + ret(tps[k], W[k])
            sig["ret_tp"] = sig.get("ret_tp", 0.0) + ret(tps[k], W[k])      # سود اهدافِ لمس‌شده
            sig["rr_acc"] += W[k] * legs(tps[k]); sig["closed"] += W[k]
            k += 1
            sig["status"] = f"tp{k}"
            sig[f"tp{k}_t"] = float(c.t[i]); sig["hits"] = k
        sig["last_t"] = float(c.t[i])
        if k >= n:
            sig.update(r=float(sig["rr_acc"]), end_t=float(c.t[i])); break
        if c.t[i] - sig.get("ts", sig["t"]) > RUN_EXPIRE_H * 3600:
            if k == 0:
                sig.update(status="expired", r=0.0, hits=0)
            else:
                sig["rr_acc"] += (1 - sig["closed"]) * legs(E1)          # خروج در قیمت ورود: بازدهٔ این بخش ≈ ۰
                sig.update(status="be", r=float(sig["rr_acc"]), hits=k, exit="time")
            sig["end_t"] = float(c.t[i]); break
    sig["r_partial"] = float(sig.get("rr_acc", 0.0))
    return sig["status"] != status0
