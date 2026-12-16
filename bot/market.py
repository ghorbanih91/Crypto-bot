"""دریافت کندل از OKX (از سرورهای گیت‌هاب بدون مشکل کار می‌کند)."""
import time
from dataclasses import dataclass
import numpy as np
import requests

BASE = "https://www.okx.com/api/v5/market"
TF_SEC = {"1W": 604800, "1m": 60, "5m": 300, "15m": 900, "1H": 3600, "4H": 14400, "1D": 86400}


@dataclass
class C:
    t: np.ndarray
    o: np.ndarray
    h: np.ndarray
    l: np.ndarray
    c: np.ndarray
    v: np.ndarray
    tf: str = "15m"

    def __len__(self):
        return len(self.t)

    def sl(self, a, b=None):
        s = slice(a, b)
        return C(self.t[s], self.o[s], self.h[s], self.l[s], self.c[s], self.v[s], self.tf)

    def closed_at(self, now):
        """فقط کندل‌هایی که تا زمان now بسته شده‌اند."""
        m = self.t + TF_SEC[self.tf] <= now
        return C(self.t[m], self.o[m], self.h[m], self.l[m], self.c[m], self.v[m], self.tf)


def _to_c(rows, tf):
    rows = sorted(rows, key=lambda r: int(r[0]))
    a = np.array([[float(x) for x in r[:6]] for r in rows])
    a[:, 0] /= 1000.0
    return C(a[:, 0], a[:, 1], a[:, 2], a[:, 3], a[:, 4], a[:, 5], tf)


BIN = "https://data-api.binance.vision/api/v3"   # دادهٔ عمومی بایننس (بدون محدودیت جغرافیایی)
BTF = {"1W": "1w", "1m": "1m", "5m": "5m", "15m": "15m", "1H": "1h", "4H": "4h", "1D": "1d"}
STABLE = {"USDC", "FDUSD", "TUSD", "USDP", "DAI", "EUR", "USD1", "AEUR", "BUSD", "USDE", "XUSD", "PAXG", "XAUT", "WBTC", "WBETH", "BFUSD"}


ALIAS = {"XAU-USDT": "PAXG-USDT", "GOLD-USDT": "PAXG-USDT"}          # طلای جهانی در بایننس
ALIAS_OKX = {"XAU-USDT": "XAUT-USDT", "GOLD-USDT": "XAUT-USDT", "PAXG-USDT": "XAUT-USDT"}


def candles_binance(sym, tf, limit=300):
    sym = ALIAS.get(sym, sym)
    j = requests.get(f"{BIN}/klines", params={"symbol": sym.replace("-", ""), "interval": BTF[tf], "limit": limit}, timeout=30).json()
    if not isinstance(j, list):
        raise RuntimeError(f"Binance {sym} {tf}: {j}")
    return _to_c([r[:6] for r in j], tf).closed_at(time.time())


def candles_live_spot(sym, tf, limit=60):
    """شامل کندل در حال تشکیل (فقط برای رسم تصویر؛ تحلیل از کندل‌های بسته استفاده می‌کند)."""
    j = requests.get(f"{BIN}/klines", params={"symbol": ALIAS.get(sym, sym).replace("-", ""), "interval": BTF[tf], "limit": limit}, timeout=30).json()
    if not isinstance(j, list) or not j:
        raise RuntimeError(f"live klines {sym}: {str(j)[:80]}")
    return _to_c([r[:6] for r in j], tf)


def candles_spot(sym, tf, limit=300):
    try:
        return candles_binance(sym, tf, limit)
    except Exception:
        return candles_okx(sym, tf, limit)


def universe_spot(top):
    """ارزهای برتر بایننس بر اساس حجم معاملات ۲۴ساعته (جفت‌ارز USDT)."""
    j = requests.get(f"{BIN}/ticker/24hr", timeout=40).json()
    rows = []
    for t in j:
        s = t["symbol"]
        if not s.endswith("USDT"):
            continue
        b = s[:-4]
        if b in STABLE or b.endswith(("UP", "DOWN", "BULL", "BEAR")) or not b.isascii():
            continue
        last, hi, lo = float(t["lastPrice"]), float(t["highPrice"]), float(t["lowPrice"])
        if 0.97 < last < 1.03 and last > 0 and (hi - lo) / last < 0.015:   # استیبل‌کوین‌های ناشناخته
            continue
        rows.append((float(t["quoteVolume"]), b + "-USDT"))
    return [x[1] for x in sorted(rows, reverse=True)[:top]]


def candles_okx(sym, tf, limit=300):
    sym = ALIAS_OKX.get(sym, sym)
    r = requests.get(f"{BASE}/candles", params={"instId": sym, "bar": tf, "limit": limit}, timeout=30)
    j = r.json()
    if j.get("code") != "0":
        raise RuntimeError(f"OKX {sym} {tf}: {j}")
    c = _to_c(j["data"], tf)
    return c.closed_at(time.time())


def history(sym, tf, days):
    """دادهٔ تاریخی برای بک‌تست."""
    need = int(days * 86400 / TF_SEC[tf]) + 400
    rows, after = [], None
    while len(rows) < need:
        p = {"instId": sym, "bar": tf, "limit": 100}
        if after:
            p["after"] = after
        j = requests.get(f"{BASE}/history-candles", params=p, timeout=30).json()
        if j.get("code") != "0" or not j["data"]:
            break
        rows += j["data"]
        after = j["data"][-1][0]
        time.sleep(0.15)
    return _to_c(rows, tf)


def last_price(sym):
    try:
        t = requests.get(f"{BIN}/ticker/24hr", params={"symbol": ALIAS.get(sym, sym).replace("-", "")}, timeout=20).json()
        return float(t["lastPrice"]), float(t["priceChangePercent"])
    except Exception:
        return last_price_okx(sym)


def last_price_okx(sym):
    sym = ALIAS_OKX.get(sym, sym)
    j = requests.get(f"{BASE}/ticker", params={"instId": sym}, timeout=30).json()
    d = j["data"][0]
    last, open24 = float(d["last"]), float(d["open24h"])
    return last, (last / open24 - 1) * 100


_live = [0.0, {}]


def live_prices(max_age=8):
    """قیمت لحظه‌ای همهٔ جفت‌ارزهای بایننس با یک درخواست: {"BTCUSDT": 61000.0}"""
    if time.time() - _live[0] < max_age and _live[1]:
        return _live[1]
    try:
        j = requests.get(f"{BIN}/ticker/price", timeout=15).json()
        _live[1] = {t["symbol"]: float(t["price"]) for t in j}
        _live[0] = time.time()
    except Exception:
        pass
    return _live[1]


def live_spot(sym):
    return live_prices().get(ALIAS.get(sym, sym).replace("-", ""))


def klines_since_spot(sym, start_sec, interval="1m"):
    """کندل‌های بستهٔ ۱ دقیقه‌ای از زمان start_sec به بعد (برای ردیابی دقیق TP/SL بعد از لحظهٔ ورود)."""
    s2 = ALIAS.get(sym, sym).replace("-", "")
    rows, start = [], int(start_sec * 1000)
    for _ in range(8):
        j = requests.get(f"{BIN}/klines", params={"symbol": s2, "interval": interval, "startTime": start, "limit": 1000}, timeout=30).json()
        if not isinstance(j, list):
            raise RuntimeError(f"klines {sym}: {j}")
        rows += [r[:6] for r in j]
        if len(j) < 1000:
            break
        start = int(j[-1][0]) + 60000
    if not rows:
        z = np.array([])
        return C(z, z, z, z, z, z, {"1h": "1H", "4h": "4H", "1d": "1D"}.get(interval, interval))
    return _to_c(rows, {"1h": "1H", "4h": "4H", "1d": "1D"}.get(interval, interval)).closed_at(time.time())


# ───────────────────────── LBank Perpetual (API نسخهٔ ۳؛ کندل‌های قیمت نشانه/mark) ─────────────────────────
LB = "https://openapi.lbank.com"
LBTF = {"1W": "1w", "1m": "1m", "5m": "5m", "15m": "15m", "1H": "1h", "4H": "4h", "1D": "1d"}
SOURCE = ["lbank"]                 # "lbank" (فیوچرز پرپچوال) یا "binance" (اسپات)؛ از پارامتر data_source تنظیم می‌شود
_lb_fail = [0, 0.0]                # (تعداد خطای پیاپی, زمان توقف تا)
STATS = {"lbank_ok": 0, "fallback": 0, "last_err": ""}
_lb_syms = [0.0, set()]


class LBApiError(Exception):
    """پاسخ API با خطای سطح نماد/درخواست (مثلاً نمادی که در LBank نیست) — به قطع‌کنندهٔ مدار شمرده نمی‌شود."""


_lb_calls = []
_lb_bad = {}                       # نمادهایی که LBank برایشان خطا داده → تا زمان مشخص از بایننس
_SRC = {}                          # آخرین منبعی که هر نماد را سرویس داده


def _throttle():
    """سقف LBank: ۱۰ درخواست در ثانیه برای هر IP → حداکثر ۸ در ثانیه."""
    now = time.time()
    _lb_calls[:] = [t for t in _lb_calls if now - t < 1.0]
    if len(_lb_calls) >= 8:
        time.sleep(max(0.0, 1.0 - (now - _lb_calls[0])))
    _lb_calls.append(time.time())


def _lb_post(path, body):
    _throttle()
    r = requests.post(LB + path, json=body, headers={"Content-Type": "application/json", "ex-timestamp": str(time.time_ns())}, timeout=20)
    if r.status_code == 429 or r.status_code >= 500:
        raise ConnectionError(f"LBank HTTP {r.status_code}")
    try:
        j = r.json()
    except Exception:
        raise ConnectionError(f"LBank پاسخ نامعتبر ({r.status_code}): {r.text[:80]}")
    if j.get("code") != 200:
        raise LBApiError(f"LBank {path} {body.get('symbol', '')}: {str(j)[:140]}")
    return j["data"]


def _lb_sym(sym):
    return sym.replace("-", "")


def _lb_rows(sym, tf, **kw):
    d = _lb_post("/api/v3/market/kline", dict(category="linear", symbol=_lb_sym(sym), interval=LBTF[tf], **kw))
    rows = [[float(x["timestamp"]), x["open"], x["high"], x["low"], x["close"], x["qty"]] for x in d["list"]]
    if not rows:
        raise RuntimeError(f"LBank {sym} {tf}: خالی")
    return rows


def lb_symbols():
    """نمادهای آنلاین فیوچرز پرپچوال LBank (کش ۱۰ دقیقه‌ای)."""
    if time.time() - _lb_syms[0] < 600 and _lb_syms[1]:
        return _lb_syms[1]
    d = _lb_post("/api/v3/market/symbols", dict(category="linear"))
    _lb_syms[1] = {x["symbol"] for x in d["list"] if x.get("status") == "online" and int(x.get("state", 1)) == 1}
    _lb_syms[0] = time.time()
    return _lb_syms[1]


def _via(fn_lb, fn_bn, sym, *a, **k):
    """منبع انتخاب‌شده برای هر نماد؛ نمادی که LBank ندارد/خطا می‌دهد فقط همان از بایننس می‌آید. فقط خطای شبکه/محدودیت (۳ بار پیاپی) کل LBank را ۵ دقیقه کنار می‌گذارد."""
    if SOURCE[0] == "lbank" and time.time() >= _lb_fail[1] and _lb_bad.get(sym, 0) < time.time():
        try:
            if _lb_syms[1] and _lb_sym(sym) not in _lb_syms[1]:
                raise LBApiError(f"{sym} در LBank Perp نیست")
            r = fn_lb(sym, *a, **k)
            _lb_fail[0] = 0; STATS["lbank_ok"] += 1; _SRC[sym] = "lbank"
            return r
        except LBApiError as e:
            _lb_bad[sym] = time.time() + 1800; STATS["last_err"] = str(e)[:140]
        except Exception as e:
            _lb_fail[0] += 1; STATS["last_err"] = str(e)[:140]
            if _lb_fail[0] >= 3:
                _lb_fail[1] = time.time() + 300; _lb_fail[0] = 0
    STATS["fallback"] += SOURCE[0] == "lbank"
    _SRC[sym] = "binance"
    return fn_bn(sym, *a, **k)


LABELS = {"lbank": "LBank Perp", "binance_perp": "Binance Perp", "okx_perp": "OKX Perp", "binance_spot": "Binance Spot", "binance": "Binance Perp"}


def src_of(sym):
    """برچسب منبعی که آخرین بار این نماد را سرویس داد (برای عنوان چارت)."""
    return LABELS.get(_SRC.get(sym), "Binance Perp")


def active_source():
    return "binance" if SOURCE[0] != "lbank" or time.time() < _lb_fail[1] else "lbank"


def source_label():
    return "LBank Perp" if active_source() == "lbank" else "Binance Perp"


def candles_lb(sym, tf, limit=300):
    return _to_c(_lb_rows(sym, tf, limit=min(limit, 1000)), tf).closed_at(time.time())


def candles_live_lb(sym, tf, limit=60):
    return _to_c(_lb_rows(sym, tf, limit=min(limit, 1000)), tf)


def klines_since_lb(sym, start_sec, interval="1m"):
    tf = {"1h": "1H", "4h": "4H", "1d": "1D"}.get(interval, interval)
    step = TF_SEC[tf] * 1000
    now_ms = int(time.time() * 1000)
    rows, start = [], int(start_sec * 1000)
    for _ in range(10):
        end = min(start + 999 * step, now_ms)
        if end <= start:
            break
        j = _lb_post("/api/v3/market/kline", dict(category="linear", symbol=_lb_sym(sym), interval=LBTF[tf], startTime=start, endTime=end, limit=1000))["list"]
        rows += [[float(x["timestamp"]), x["open"], x["high"], x["low"], x["close"], x["qty"]] for x in j if int(x["timestamp"]) >= start]
        if end >= now_ms:
            break
        start = end + step
    if not rows:
        z = np.array([])
        return C(z, z, z, z, z, z, tf)
    c = _to_c(rows, tf)
    keep = np.unique(c.t, return_index=True)[1]
    return C(c.t[keep], c.o[keep], c.h[keep], c.l[keep], c.c[keep], c.v[keep], tf).closed_at(time.time())


_lb_live = {}


def live_lb(sym):
    v = _lb_live.get(sym)
    if v and time.time() - v[0] < 10:
        return v[1]
    px = float(candles_live_lb(sym, "1m", 2).c[-1])
    _lb_live[sym] = (time.time(), px)
    return px


def universe_lb(top):
    base = universe_bn(max(top * 2, top + 20))
    online = lb_symbols()
    return [s for s in base if _lb_sym(s) in online][:top]


def candles(sym, tf, limit=300):
    return _via(candles_lb, candles_bn, sym, tf, limit)


def candles_live(sym, tf, limit=60):
    return _via(candles_live_lb, candles_live_bn, sym, tf, limit)


def klines_since(sym, start_sec, interval="1m"):
    return _via(klines_since_lb, klines_since_bn, sym, start_sec, interval)


def live(sym):
    return _via(live_lb, live_bn, sym)


def universe(top):
    try:
        if SOURCE[0] == "lbank" and time.time() >= _lb_fail[1]:
            return universe_lb(top)
    except Exception as e:
        STATS["last_err"] = str(e)[:140]
    return universe_bn(top)


# ───────────────────────── Binance USDⓈ-M Futures (پرپچوال) — منبع پیش‌فرض بایننس؛ اسپات فقط آخرین پناه ─────────────────────────
BINF = "https://fapi.binance.com/fapi/v1"
_dead = {}                          # منبعی که پاسخ «محدودیت منطقه/مسدود» داد تا زمان مشخص کنار گذاشته می‌شود


def _get_json(url, params, timeout=30):
    r = requests.get(url, params=params, timeout=timeout)
    if r.status_code in (403, 418, 429, 451):
        raise ConnectionError(f"HTTP {r.status_code} {r.text[:60]}")
    return r.json()


def _chain(sym, steps):
    """steps = [(نام منبع, تابع)]؛ اولین موفق برگردانده می‌شود و نام منبع برای عنوان چارت ثبت می‌شود."""
    last = None
    for name, fn in steps:
        if _dead.get(name, 0) > time.time():
            continue
        try:
            r = fn()
            _SRC[sym] = name
            return r
        except Exception as e:
            last = e
            if any(x in str(e) for x in ("HTTP 451", "HTTP 403", "restricted", "Service unavailable")):
                _dead[name] = time.time() + 600
            STATS["last_err"] = f"{name}: {str(e)[:110]}"
    raise last or RuntimeError("منبعی در دسترس نیست")


def _perp_sym(sym):
    return sym.replace("-", "")


def candles_perp(sym, tf, limit=300):
    j = _get_json(f"{BINF}/klines", {"symbol": _perp_sym(sym), "interval": BTF[tf], "limit": limit})
    if not isinstance(j, list) or not j:
        raise RuntimeError(f"Binance Perp {sym} {tf}: {str(j)[:80]}")
    return _to_c([r[:6] for r in j], tf)


def candles_okx_swap(sym, tf, limit=300):
    inst = sym + "-SWAP"
    j = requests.get(f"{BASE}/candles", params={"instId": inst, "bar": tf, "limit": limit}, timeout=30).json()
    if j.get("code") != "0" or not j.get("data"):
        raise RuntimeError(f"OKX Perp {sym} {tf}: {str(j)[:80]}")
    return _to_c(j["data"], tf)


def candles_bn(sym, tf, limit=300):
    t = time.time()
    return _chain(sym, [("binance_perp", lambda: candles_perp(sym, tf, limit).closed_at(t)), ("okx_perp", lambda: candles_okx_swap(sym, tf, limit).closed_at(t)),
                        ("binance_spot", lambda: candles_spot(sym, tf, limit))])


def candles_live_bn(sym, tf, limit=60):
    return _chain(sym, [("binance_perp", lambda: candles_perp(sym, tf, limit)), ("okx_perp", lambda: candles_okx_swap(sym, tf, limit)),
                        ("binance_spot", lambda: candles_live_spot(sym, tf, limit))])


def klines_since_perp(sym, start_sec, interval="1m"):
    tf = {"1h": "1H", "4h": "4H", "1d": "1D"}.get(interval, interval)
    step, rows, start = TF_SEC[tf] * 1000, [], int(start_sec * 1000)
    for _ in range(8):
        j = _get_json(f"{BINF}/klines", {"symbol": _perp_sym(sym), "interval": interval, "startTime": start, "limit": 1000})
        if not isinstance(j, list):
            raise RuntimeError(f"Binance Perp klines {sym}: {str(j)[:80]}")
        rows += [r[:6] for r in j]
        if len(j) < 1000:
            break
        start = int(j[-1][0]) + step
    if not rows:
        z = np.array([])
        return C(z, z, z, z, z, z, tf)
    return _to_c(rows, tf).closed_at(time.time())


def klines_since_bn(sym, start_sec, interval="1m"):
    return _chain(sym, [("binance_perp", lambda: klines_since_perp(sym, start_sec, interval)), ("binance_spot", lambda: klines_since_spot(sym, start_sec, interval))])


_livep = [0.0, {}]


def live_prices_perp(max_age=8):
    if time.time() - _livep[0] < max_age and _livep[1]:
        return _livep[1]
    j = _get_json(f"{BINF}/ticker/price", None, 15)
    _livep[1] = {t["symbol"]: float(t["price"]) for t in j}
    _livep[0] = time.time()
    return _livep[1]


def live_bn(sym):
    def perp():
        p = live_prices_perp().get(_perp_sym(sym))
        if p is None:
            raise RuntimeError(f"قیمت {sym} در Binance Perp نیست")
        return p
    return _chain(sym, [("binance_perp", perp), ("binance_spot", lambda: live_spot(sym))])


def universe_bn(top):
    """ارزهای برتر فیوچرز بایننس بر اساس حجم ۲۴ساعته؛ در صورت دسترسی‌ناپذیری اسپات."""
    try:
        if _dead.get("binance_perp", 0) > time.time():
            raise ConnectionError("HTTP 451 (dead)")
        j = _get_json(f"{BINF}/ticker/24hr", None, 40)
        rows = []
        for t in j:
            s = t["symbol"]
            if not s.endswith("USDT"):
                continue
            b = s[:-4]
            if b in STABLE or not b.isascii() or "_" in b:
                continue
            rows.append((float(t["quoteVolume"]), b + "-USDT"))
        if not rows:
            raise RuntimeError("فهرست خالی")
        return [x[1] for x in sorted(rows, reverse=True)[:top]]
    except Exception as e:
        STATS["last_err"] = f"universe perp: {str(e)[:100]}"
        if "451" in str(e) or "403" in str(e):
            _dead["binance_perp"] = time.time() + 600
        return universe_spot(top)
