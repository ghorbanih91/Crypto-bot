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


def candles_live(sym, tf, limit=60):
    """شامل کندل در حال تشکیل (فقط برای رسم تصویر؛ تحلیل از کندل‌های بسته استفاده می‌کند)."""
    j = requests.get(f"{BIN}/klines", params={"symbol": ALIAS.get(sym, sym).replace("-", ""), "interval": BTF[tf], "limit": limit}, timeout=30).json()
    if not isinstance(j, list) or not j:
        raise RuntimeError(f"live klines {sym}: {str(j)[:80]}")
    return _to_c([r[:6] for r in j], tf)


def candles(sym, tf, limit=300):
    try:
        return candles_binance(sym, tf, limit)
    except Exception:
        return candles_okx(sym, tf, limit)


def universe(top):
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


def live(sym):
    return live_prices().get(ALIAS.get(sym, sym).replace("-", ""))


def klines_since(sym, start_sec, interval="1m"):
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
