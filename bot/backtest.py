"""بک‌تست: python -m bot.backtest BTC-USDT 60 [model] [min_score]
model: v1 (مدل A) | v2 (مدل B) | both  — نتیجه روی گذشته است و تضمینی برای آینده نیست."""
import sys
from . import market, smc, signals as sg, signals2 as s2
from .market import TF_SEC


def load(sym, days):
    return {tf: market.history(sym, tf, days if tf in ("15m", "1H") else days + 120) for tf in ("15m", "1H", "4H", "1D")}


def run(sym, days, min_score=10, min_rr=2.0, data=None, model="v1"):
    D = data or load(sym, days)
    res, last_key, busy = [], {}, {}
    active = ("open", "tp1", "tp2") if model == "v2" else ("open", "tp1")
    for tf in ("15m", "1H"):
        c = D[tf]
        start = max(300, len(c) - int(days * 86400 / TF_SEC[tf]))
        cache = {}
        for i in range(start, len(c)):
            now = c.t[i] + TF_SEC[tf]
            ltf = c.sl(max(0, i - 299), i + 1)

            def htf(name):
                h = D[name].closed_at(now)
                k = (name, len(h))
                if k not in cache:
                    cache[k] = smc.analyze(h.sl(-300))
                return cache[k]
            a4, a1 = htf("4H"), htf("1D")
            if len(a4["c"]) < 60 or len(a1["c"]) < 30:
                continue
            an = smc.analyze(ltf)
            a1h = htf("1H") if tf == "15m" else None
            s = (s2.find_signal_v2 if model == "v2" else sg.find_signal)(sym, tf, an, a4, a1, min_rr, an1h=a1h)
            if not s or s["score"] < min_score:
                continue
            key = (s["dir"], round(s["entry"] / (a4["atr"][-1])))
            if now - last_key.get(key, 0) < 6 * 3600 or now < busy.get(s["dir"], 0):
                continue
            last_key[key] = now
            (s2.resolve2 if model == "v2" else sg.resolve)(s, c.sl(i + 1))
            busy[s["dir"]] = s.get("end_t", s.get("last_t", now))
            if s.get("status", "open") in active and s.get("status") != "tp2" and model != "v2":
                continue
            s["tf"] = tf
            res.append(s)
    return res


def report(res, title=""):
    r = sg.report(res)
    print(f"── {title}: سیگنال {r['total']} | TP1+ {r['tp1_hits']} | TP2 {r['tp2']} | TP3 {r['tp3']} | SL {r['sl']} | وین‌ریت {r['winrate']:.1f}% | میانگین R {r['avg_r']:+.2f} | مجموع R {r['total_r']:+.1f}")
    for x in r["by_score"]:
        print(f"   امتیاز {x['key']}: {x['n']} سیگنال، وین‌ریت {x['winrate']:.0f}%، R {x['r']:+.1f}")


if __name__ == "__main__":
    sym = sys.argv[1] if len(sys.argv) > 1 else "BTC-USDT"
    days = int(sys.argv[2]) if len(sys.argv) > 2 else 30
    model = sys.argv[3] if len(sys.argv) > 3 else "both"
    ms = int(sys.argv[4]) if len(sys.argv) > 4 else None
    D = load(sym, days)
    for m in (["v1", "v2"] if model == "both" else [model]):
        report(run(sym, days, ms if ms is not None else 10, data=D, model=m), f"{sym} مدل {'A' if m == 'v1' else 'B'}")
