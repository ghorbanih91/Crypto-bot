import datetime as dt, itertools, time
from collections import Counter
from zoneinfo import ZoneInfo
import json
from . import market, smc, signals as sg, signals2 as s2, chart, news, prices, llm, tpl, quality, learn
from . import router
from .router import publish
from .telegram import esc
from . import telegram as tg
from .util import DATA, ROOT, fmt, rnd, log

TEH = ZoneInfo("Asia/Tehran")
IMG = DATA / "img"
IMG.mkdir(exist_ok=True)
TFS = ("15m", "1H", "4H", "1D")
TF_FA = {"15m": "۱۵ دقیقه", "1H": "۱ ساعته", "4H": "۴ ساعته", "1D": "روزانه"}
NAME = {"BTC": "بیت‌کوین", "ETH": "اتریوم", "BNB": "بایننس‌کوین", "SOL": "سولانا", "XRP": "ریپل", "XAU": "طلای جهانی"}
TW = {1: "صعودی", -1: "نزولی", 0: "خنثی"}
RLM = "\u200f"
SEP = "┄┄┄┄┄┄┄┄┄┄┄┄"
_n = itertools.count()
_cache, _uni = {}, [0.0, []]


def coin(sym):
    return sym.split("-")[0]


def rtl(lines):
    return "\n".join((RLM + l) if l else "" for l in lines)


def img(kind, sym, tf):
    return str(IMG / f"{kind}_{sym}_{tf}_{next(_n)}.png")


def wm(S):
    return S.get("texts", {}).get("watermark", "")


def get_an(sym, tf):
    """تحلیل با کش: فقط وقتی کندل جدیدی بسته شده باشد دوباره دریافت و تحلیل می‌شود."""
    ent = _cache.get((sym, tf))
    if ent and time.time() < ent[0]:
        return ent[1]
    c = market.candles(sym, tf, 300)
    an = smc.analyze(c)
    _cache[(sym, tf)] = (float(c.t[-1]) + 2 * market.TF_SEC[tf] + 5, an)
    return an


EN_WHY = [("روند روزانه و ۴ساعته هم‌جهت", "Daily + 4H trend aligned"), ("جارو شدن نقدینگی (Stop Hunt) قبل از ورود", "Liquidity sweep (stop hunt) before entry"),
          ("تغییر ساختار (MSS) پس از جارو", "Market structure shift (MSS) after the sweep"), ("ناحیهٔ ورود FVG پس از جابه‌جایی", "Entry from FVG left by displacement"),
          ("ناحیهٔ ورود OB پس از جابه‌جایی", "Entry from order block left by displacement"), ("کندل تأیید (رد قیمت از ناحیه)", "Rejection candle confirms the zone"),
          ("ICT: قیمت داخل ناحیهٔ ۴ساعتهٔ هم‌جهت (POI)", "ICT: price inside aligned 4H POI"), ("اهداف بر پایهٔ ساختار بازار", "Targets at market-structure levels"),
          ("قیمت در ناحیهٔ دیسکانت", "Price in discount zone"), ("قیمت در ناحیهٔ پرمیوم", "Price in premium zone"),
("جهت ۴ساعته هم‌راستا با معامله", "4H trend aligned"), ("⚠️ روند روزانه مخالف", "⚠️ Daily trend opposite"),
          ("روند روزانه هم‌جهت", "Daily trend aligned"), ("EMA50/200 در ۴ساعته هم‌جهت", "4H EMA50/200 aligned"),
          ("جارو شدن نقدینگی قبل از حرکت", "Liquidity sweep before the move"), ("هم‌پوشانی FVG و اوردر بلاک", "FVG + order block confluence"),
          ("دیسکانت", "Price in discount zone"), ("پرمیوم", "Price in premium zone"), ("حجم بالا در شکست ساختار", "High volume on structure break"),
          ("کلاسیک: برخورد به حمایت ۴ساعته", "Classic: 4H support"), ("کلاسیک: برخورد به مقاومت ۴ساعته", "Classic: 4H resistance"),
          ("کلاسیک: واکنش به خط روند", "Classic: trendline reaction"), ("ICT: ناحیهٔ OTE", "ICT: OTE fib zone (0.62-0.79)"),
          ("ICT: کیل‌زون", "ICT: London/NY killzone"), ("RTM: کندل واکنشی (انگلاف)", "RTM: engulfing reaction"), ("RTM: کندل واکنشی (پین‌بار)", "RTM: pin bar reaction")]


def why_en(w):
    import re as _re
    m = _re.match(r"^(BOS|CHoCH) (صعودی|نزولی) در (.+)$", w)
    if m:
        return f"{m.group(1)} {'bullish' if m.group(2) == 'صعودی' else 'bearish'} on {m.group(3)}"
    for fa, en in EN_WHY:
        if fa in w:
            return en
    return w


def now_str():
    return dt.datetime.now(TEH).strftime("%Y-%m-%d %H:%M") + " (Tehran)"


def pair_of(sym):
    return sym.replace("-", "")


def sig_text(s, S):
    v2 = s.get("model") == "v2"
    kind = "signal2" if v2 else "signal"
    lg = tpl.lang(S, kind)
    long_ = s["dir"] == 1
    reasons = ""
    if int(S["params"].get("show_reasons", 1)):
        TAGS = ("کلاسیک:", "ICT:", "RTM:")
        tagged = [w for w in s["why"] if w.startswith(TAGS)]
        other = [w for w in s["why"] if not w.startswith(TAGS) and not w.startswith("RSI") and not w.startswith("ناحیه")]
        parts = (other[:4] + tagged[:3]) if v2 else (other[:3] + tagged[:3])
        reasons = " • ".join(why_en(w) if lg == "en" else w for w in parts)
    d = (S.get("texts", {}).get("disclaimer" if lg == "fa" else "disclaimer_en", "") or "").strip()
    v = dict(emoji="🟢" if long_ else "🔴", dir=tpl.word(S, "buy" if long_ else "sell", lg), pair=pair_of(s["sym"]), coin=coin(s["sym"]),
             tf=tpl.TF_EN[s["tf"]], tf_fa=tpl.TF_FA[s["tf"]], score=s["score"], max=(s2.MAX_SCORE_V2 if v2 else sg.MAX_SCORE), entry=fmt(s["entry"]), sl=fmt(s["sl"]),
             tp1=fmt(s["tp1"]), tp2=fmt(s["tp2"]), rr=f"{s['rr2']:.1f}", rr1=f"{s['rr1']:.1f}", reasons=esc(reasons), disclaimer=esc(d), time=now_str(),
             model=tpl.word(S, "model_b" if v2 else "model_a", lg))
    if v2:
        v.update(entry1=fmt(s["entry"]), entry2=fmt(s["entry2"]), tp3=fmt(s["tp3"]))
    return tpl.render(S, kind, v)


def result_text(s, S):
    lg = tpl.lang(S, "result")
    st, v2 = s["status"], s.get("model") == "v2"
    price = {"sl": s["sl"], "tp1": s["tp1"], "tp2": s["tp2"], "tp3": s.get("tp3")}.get(st) or s["entry"]
    u = tpl.word(S, "r_unit", lg)
    if "r" in s and st in ("sl", "be", "tp2", "tp3") and not (v2 and st == "tp2"):
        r = f"{s['r']:+.2f}{u}"
    elif v2 and st in ("tp1", "tp2"):
        r = f"{s.get('r_partial', 0):+.2f}{u}"
    else:
        r = ""
    v = dict(result=tpl.word(S, "res_tp2b" if v2 and st == "tp2" else "res_" + st, lg), pair=pair_of(s["sym"]), coin=coin(s["sym"]), tf=tpl.TF_EN[s["tf"]],
             tf_fa=tpl.TF_FA[s["tf"]], dir=tpl.word(S, "buy" if s["dir"] == 1 else "sell", lg), entry=fmt(s["entry"]), price=fmt(price), r=r,
             time=now_str(), model=tpl.word(S, "model_b" if v2 else "model_a", lg))
    return tpl.render(S, "result", v)


def event_line(S, e, lg):
    up = e["dir"] == 1
    W = lambda k: tpl.word(S, k, lg)
    v = dict(emoji="🟢" if up else "🔴", dir=W("up" if up else "down"), pos=W("above" if up else "below"),
             level=f"<code>{rnd(e['level'])}</code>", side=W("lows" if up else "highs"), move=W("up_move" if up else "down_move"))
    return tpl.fill(W({"Sweep": "ev_sweep", "CHoCH": "ev_choch", "BOS": "ev_bos"}[e["kind"]]), v)


def event_heavy(an, tf, e):
    """فقط رویدادهای مهم: جارو شدن نقدینگی برابر (EQH/EQL) یا سقف/کف ۶۰ کندل اخیر؛ CHoCH فقط روزانه."""
    if e["kind"] == "CHoCH":
        return tf == "1D"
    if e["kind"] != "Sweep":
        return False
    c, lvl = an["c"], e["level"]
    tol = 0.0015 * lvl
    sw = an["sh"] if e["dir"] == -1 else an["sl"]
    n_eq = sum(1 for _, q in sw[-40:] if abs(q - lvl) <= tol)
    look = (c.h if e["dir"] == -1 else c.l)[max(0, e["i"] - 60):e["i"]]
    ext = len(look) > 0 and ((lvl >= look.max() - tol) if e["dir"] == -1 else (lvl <= look.min() + tol))
    return n_eq >= 2 or bool(ext)


def _recent_events(an, bars=2):
    n = len(an["c"])
    return [e for e in an["events"] if e["i"] >= n - bars] + [e for e in an["sweeps"] if e["i"] >= n - bars]


BANNER = {"sl": ("STOP LOSS", "#ef5350"), "tp1": ("TP1 HIT", "#26a69a"), "tp2": ("TP2 HIT", "#26a69a"), "tp3": ("TP3 HIT", "#26a69a"),
          "be": ("BREAKEVEN", "#8aa0c0"), "expired": ("EXPIRED", "#8aa0c0")}


def announce_signal(S, s, an_tf):
    """چارت + پیام سیگنال را در صف ارسال می‌گذارد."""
    sym, tf, model = s["sym"], s["tf"], s.get("model", "v1")
    txt = sig_text(s, S)
    try:
        im = chart.draw(an_tf, img("sig", sym, tf), f"{sym.replace('-', '/')} {tf} | {now_str()}", sig=s, watermark=wm(S))
    except Exception as e:                       # اگر چارت خراب شد، پیام بدون تصویر ارسال شود
        log.warning("chart %s: %s", sym, e)
        im = None
    publish(S, "signals", txt, image=im, etype="signal", title=f"{coin(sym)} {tf} {'LONG' if s['dir'] == 1 else 'SHORT'} ({'B' if model == 'v2' else 'A'})",
            symbol=sym, data=s, plain=txt, key=s["id"])


def track_signals(S, state, errs):
    """ردیابی دقیق TP/SL با کندل ۱دقیقه‌ای بعد از لحظهٔ ورود (نه کندل ناقص تایم‌فریم)؛ نتیجه به همان پیام ریپلای می‌شود."""
    p = S["params"]
    sigs = state.setdefault("signals", [])
    for s_ in sigs:
        v2_ = s_.get("model") == "v2"
        if s_.get("status", "open") not in (("open", "tp1", "tp2") if v2_ else ("open", "tp1")):
            continue
        s_["last_t"] = max(float(s_.get("last_t", 0)), float(int(s_.get("ts", s_["t"])) // 60 * 60))
        try:
            c1 = market.klines_since(s_["sym"], s_["last_t"] + 60)
        except Exception as e:
            errs.append(f"track {s_['sym']}: {str(e)[:70]}"); continue
        if len(c1) == 0:
            continue
        s_.setdefault("be", bool(int(p.get("move_be", 1))))
        if not (s2.resolve2 if v2_ else sg.resolve)(s_, c1):
            continue
        if int(p.get("publish_v2" if v2_ else "publish_v1", 1)):
            try:
                an = get_an(s_["sym"], s_["tf"])
                im = chart.draw(an, img("upd", s_["sym"], s_["tf"]), f"{s_['sym'].replace('-', '/')} {s_['tf']} | {now_str()}", sig=s_, watermark=wm(S), banner=BANNER[s_["status"]])
            except Exception as e:
                log.warning("result chart: %s", e); im = None
            msg = result_text(s_, S)
            publish(S, "signals", msg, image=im, etype="signal_update", title=f"{coin(s_['sym'])} {s_['status']}", symbol=s_["sym"], data=s_, plain=msg, reply_to=s_.get("id"))


def pm_text(s_):
    pm = s_["pm"]
    why = [w for w in s_.get("why", []) if not w.startswith("RSI")][:6]
    rev = pm["rev"]
    L = [f"📋 <b>بررسی استاپ</b> | #{pair_of(s_['sym'])} · {tpl.TF_EN[s_['tf']]} · {'مدل B' if s_.get('model') == 'v2' else 'مدل A'} · امتیاز {s_.get('score')}",
         ("✅ بعد از استاپ، قیمت ظرف ۶ ساعت به TP1 رسید ← احتمالاً شکار استاپ؛ حد ضرر تنگ بوده."
          if rev else "❌ بعد از استاپ حرکت خلاف جهت ادامه یافت ← ستاپ نامعتبر شد (نه فقط تنگی استاپ)."),
         f"• ادامهٔ حرکت خلاف جهت بعد از استاپ: {pm['extra']} برابر ریسک", "• عوامل ستاپ: " + esc(" | ".join(why))]
    return "\n".join(L)


def learn_step(S, state, errs):
    p = S["params"]
    if not int(p.get("auto_learn", 1)):
        return
    sigs = state.get("signals", [])
    for s_ in sigs:
        if s_.get("status") == "sl" and "pm" not in s_ and s_.get("end_t") and time.time() - s_["end_t"] >= 6 * 3600 + 120:
            try:
                c1 = market.klines_since(s_["sym"], s_["end_t"] + 60)
            except Exception as e:
                errs.append(f"postmortem {s_['sym']}: {str(e)[:60]}"); continue
            pm = learn.postmortem(s_, c1)
            s_["pm"] = pm or dict(rev=False, extra=0.0, na=True)
            if pm:
                for a in tg.ADMINS:
                    try:
                        tg.send(a, pm_text(s_))
                    except Exception:
                        pass
    if time.time() - state.get("learn_t", 0) > 600:
        state["learn_t"] = time.time()
        for ch in learn.update(state)[:6]:
            for a in tg.ADMINS:
                try:
                    tg.send(a, "🧪 تغییر خودکار یادگیری: " + esc(ch))
                except Exception:
                    pass


def retry_unsent(S, state):
    """اگر سیگنالی ثبت شده ولی هیچ‌وقت به کانال نرسیده (خطا/قطع اجرا)، حداکثر ۳ بار دوباره ارسال می‌شود."""
    p = S["params"]
    queued = {m.get("key") for m in router.OUTBOX}
    for s_ in state.get("signals", []):
        if s_.get("announced") or not int(p.get("publish_" + s_.get("model", "v1"), 1)):
            continue
        if s_["id"] in router.MSGMAP:
            s_["announced"] = True; continue
        age = time.time() - s_.get("ts", 0)
        if s_["id"] in queued or age < 150 or age > 3600 or s_.get("retries", 0) >= 3 or s_.get("status", "open") != "open":
            continue
        s_["retries"] = s_.get("retries", 0) + 1
        try:
            announce_signal(S, s_, get_an(s_["sym"], s_["tf"]))
            log.info("re-announce %s", s_["id"])
        except Exception as e:
            log.warning("retry: %s", e)


def job_scan(S, state):
    p = S["params"]
    first = "sent_events" not in state          # اولین اجرا: فقط وضعیت فعلی را ثبت کن
    sent = state.setdefault("sent_events", [])
    last_ev = state.setdefault("event_last", {})
    sigs = state.setdefault("signals", [])
    keys = state.setdefault("sig_keys", {})
    dg = state.setdefault("diag", {})
    errs, reasons, best, reg_diag = [], Counter(), (0, "", ""), {}
    reg = list(S["symbols"])
    uni = []
    if S["features"].get("signals", True) and p.get("signal_universe_top", 0):
        if time.time() - _uni[0] > 1800:
            try:
                _uni[1] = market.universe(int(p["signal_universe_top"])); _uni[0] = time.time()
            except Exception as e:
                errs.append(f"universe: {e}")
        uni = [x for x in _uni[1] if x not in reg]
    openers = [s["sym"] for s in sigs if s.get("status", "open") in ("open", "tp1", "tp2")]
    syms = reg + uni + [x for x in dict.fromkeys(openers) if x not in reg + uni]
    msgs = 0
    quality.CFG.update(poi=int(p.get("require_htf_poi", 1)), confirm=int(p.get("v1_confirm", 1)))
    if not int(p.get("auto_learn", 1)):
        learn.ADJ.clear(); learn.STOP_MULT[0] = 1.0
    track_signals(S, state, errs)
    learn_step(S, state, errs)
    retry_unsent(S, state)
    for sym in syms:
        is_reg = sym in reg
        try:
            A = {"4H": get_an(sym, "4H"), "1D": get_an(sym, "1D")}
            if is_reg or sym in openers or A["4H"]["trend"] != 0:
                A["15m"], A["1H"] = get_an(sym, "15m"), get_an(sym, "1H")
        except Exception as e:
            errs.append(f"{sym}: {str(e)[:80]}"); continue
        # رویدادهای چارت (فقط ارزهای ثبت‌شده)
        for tf in ((("4H", "1D") + (("1H",) if int(p.get("event_1h", 0)) else ())) if is_reg and S["features"].get("events", True) and "1H" in A else ()):
            an, items = A[tf], []
            for e in _recent_events(an):
                if int(p.get("event_only_heavy", 1)) and not event_heavy(an, tf, e):
                    continue
                key = f"{sym}|{tf}|{e['kind']}|{e['dir']}|{int(an['c'].t[e['i']])}"
                if key in sent:
                    continue
                sent.append(key)
                if not first:
                    items.append(e)
            seen_l, uniq = set(), []
            for e in items:
                kk = (e["kind"], e["dir"], round(e["level"], 1))
                if kk not in seen_l:
                    seen_l.add(kk); uniq.append(e)
            items = uniq
            state["sent_events"] = sent = sent[-500:]
            k = f"{sym}|{tf}"
            if not items or msgs >= 4 or time.time() - last_ev.get(k, 0) < market.TF_SEC[tf]:
                continue
            last_ev[k] = time.time(); msgs += 1
            lg = tpl.lang(S, "event")
            msg = tpl.render(S, "event", dict(pair=pair_of(sym), coin=coin(sym), tf=tpl.TF_EN[tf], tf_fa=tpl.TF_FA[tf],
                                              lines="\n".join(event_line(S, e, lg) for e in items)))
            im = chart.draw(an, img("ev", sym, tf), f"{sym.replace('-', '/')} {tf}", watermark=wm(S))
            publish(S, "events", msg, image=im, etype="chart_event", title=f"{coin(sym)} {tf} " + "/".join(e["kind"] for e in items),
                    symbol=sym, data=dict(tf=tf, events=[dict(kind=e["kind"], dir=e["dir"], level=e["level"]) for e in items]), plain=msg)
        # سیگنال جدید (همهٔ ارزها، هر دو مدل، با قیمت لحظه‌ای)
        livep = market.live(sym)
        models = [m for m in ("v1", "v2") if int(p.get("model_" + m, 1))]
        for tf in (("15m", "1H") if S["features"].get("signals", True) and "1H" in A else ()):
            for model in models:
                d = {}
                if model == "v1":
                    s = sg.find_signal(sym, tf, A[tf], A["4H"], A["1D"], p["min_rr"], diag=d, price=livep, an1h=A["1H"]); need = p["min_score"]
                else:
                    s = s2.find_signal_v2(sym, tf, A[tf], A["4H"], A["1D"], p["min_rr"], diag=d, price=livep, an1h=A["1H"]); need = p.get("min_score_v2", 10)
                why = d.get("why", "")
                reasons[f"[{model}] {why}"] += 1
                if is_reg:
                    reg_diag[f"{coin(sym)} {tf} {model}"] = f"{why} ({d.get('score', 0)})" if d.get("score") else why
                if d.get("score", 0) > best[0]:
                    best = (d["score"], coin(sym) + f" {model}", tf)
                if not s or s["score"] < need:
                    continue
                if sg.blocked(sigs, sym, s["dir"], tf, model):
                    reasons["سیگنال قبلی هنوز باز است"] += 1; continue
                key = f"{model}|{sym}|{s['dir']}|{round(s['entry'] / (A[tf]['atr'][-1] * 3))}"
                if time.time() - keys.get(key, 0) < 6 * 3600:
                    continue
                keys[key] = time.time()
                s["id"] = f"{int(time.time())}{coin(sym)}{tf}{model}"
                s["ts"] = time.time()
                s["last_t"] = float(int(s["ts"]) // 60 * 60)          # ردیابی فقط از دقیقهٔ بعد از ورود
                s["be"] = bool(int(p.get("move_be", 1)))
                sigs.append(s)
                state["signals"] = sigs = sigs[-400:]
                if int(p.get("publish_" + model, 1)):
                    try:
                        announce_signal(S, s, A[tf])
                    except Exception as e:
                        errs.append(f"announce {sym}: {str(e)[:80]}"); log.warning("announce: %s", e)
    state["sig_keys"] = {k: v for k, v in keys.items() if time.time() - v < 86400}
    write_stats(state)
    dg.update(scan_t=time.time(), n_syms=len(syms), reasons=dict(reasons.most_common(6)), best=list(best), reg=reg_diag, errors=errs[-4:])


def _near(levels, price, above=True, k=2):
    out = []
    for x in sorted({round(x, 6) for x in levels if (x > price) == above}, key=lambda x: abs(x - price)):
        if all(abs(x - y) / price >= 0.004 for y in out):       # سطوح کمتر از ۰.۴٪ از هم یکی حساب می‌شوند
            out.append(x)
        if len(out) >= k:
            break
    return out


def narrative(sym, price, chg, A):
    a1, a4 = A["1D"], A["4H"]
    nm = NAME.get(coin(sym), coin(sym))
    res = _near([p for _, p in a4["sh"][-10:]] + [x["level"] for x in a4["liq"]["hi"]], price, True)
    sup = _near([p for _, p in a4["sl"][-10:]] + [x["level"] for x in a4["liq"]["lo"]], price, False)
    p1 = f"قیمت {nm} در حدود {rnd(price)} دلار است ({chg:+.1f}٪ در ۲۴ ساعت). روند روزانه {TW[a1['trend']]} و روند ۴ساعته {TW[a4['trend']]} است"
    if a4["events"]:
        e = a4["events"][-1]
        p1 += f"؛ آخرین رویداد ساختاری ۴ساعته، {'تغییر ساختار' if e['kind'] == 'CHoCH' else 'شکست ساختار'} {TW[e['dir']]} در {rnd(e['level'])} بوده است"
    p1 += f". RSI ۴ساعته {a4['rsi'][-1]:.0f} است."
    p2 = []
    if res:
        p2.append(f"در سمت صعودی، نخستین مقاومت {rnd(res[0])}" + (f" و سپس {rnd(res[1])}" if len(res) > 1 else "") + " است؛ تثبیت بالای آن حرکت صعودی را تقویت می‌کند.")
    if sup:
        p2.append(f"در سمت نزولی، حمایت مهم {rnd(sup[0])}" + (f" و پس از آن {rnd(sup[1])}" if len(sup) > 1 else "") + " است؛ از دست رفتن آن احتمال ریزش را بالا می‌برد.")
    eqh, eql = a4["liq"]["hi"][-1:], a4["liq"]["lo"][-1:]
    if eqh or eql:
        p2.append("نقدینگی " + " و ".join(([f"بالای {rnd(eqh[0]['level'])}"] if eqh else []) + ([f"زیر {rnd(eql[0]['level'])}"] if eql else [])) + " می‌تواند هدف حرکت‌های بعدی باشد.")
    if a1["trend"] == a4["trend"] == 1 and sup:
        p2.append(f"تا وقتی قیمت بالای {rnd(sup[0])} بماند، سناریوی صعودی ارجح است.")
    elif a1["trend"] == a4["trend"] == -1 and res:
        p2.append(f"تا وقتی قیمت زیر {rnd(res[0])} بماند، سناریوی نزولی ارجح است.")
    else:
        p2.append("ساختار روزانه و ۴ساعته هم‌جهت نیست؛ صبر برای تأیید بهتر است.")
    text = p1 + "\n\n" + " ".join(p2)
    pol = llm.ask("متن تحلیل زیر را به یک تحلیل روان، محتاطانه و حرفه‌ای فارسی در دو پاراگراف کوتاه (حداکثر ۱۱۰ کلمه) بازنویسی کن. "
                  "فقط از همین اعداد استفاده کن، عدد جدید نساز، توصیهٔ مالی نکن و فقط متن نهایی را بنویس.\n\n" + text)
    return (pol if pol and len(pol) > 80 else text), res, sup


ENAME = {"BTC": "Bitcoin", "ETH": "Ethereum", "BNB": "BNB", "SOL": "Solana", "XRP": "XRP", "XAU": "Gold"}
ETW = {1: "bullish", -1: "bearish", 0: "neutral"}


def narrative_en(sym, price, chg, A):
    a1, a4 = A["1D"], A["4H"]
    nm = ENAME.get(coin(sym), coin(sym))
    res = _near([p for _, p in a4["sh"][-10:]] + [x["level"] for x in a4["liq"]["hi"]], price, True)
    sup = _near([p for _, p in a4["sl"][-10:]] + [x["level"] for x in a4["liq"]["lo"]], price, False)
    p1 = f"{nm} is trading around ${rnd(price)} ({chg:+.1f}% in 24h). The daily trend is {ETW[a1['trend']]} and the 4H trend is {ETW[a4['trend']]}"
    if a4["events"]:
        e = a4["events"][-1]
        p1 += f"; the latest 4H structure event was a {e['kind']} {ETW[e['dir']]} at {rnd(e['level'])}"
    p1 += f". 4H RSI is {a4['rsi'][-1]:.0f}."
    p2 = []
    if res:
        p2.append(f"On the upside, the first resistance is {rnd(res[0])}" + (f", then {rnd(res[1])}" if len(res) > 1 else "") + "; holding above it would strengthen the bullish move.")
    if sup:
        p2.append(f"On the downside, key support sits at {rnd(sup[0])}" + (f", then {rnd(sup[1])}" if len(sup) > 1 else "") + "; losing it raises the odds of further decline.")
    eqh, eql = a4["liq"]["hi"][-1:], a4["liq"]["lo"][-1:]
    if eqh or eql:
        p2.append("Liquidity " + " and ".join(([f"above {rnd(eqh[0]['level'])}"] if eqh else []) + ([f"below {rnd(eql[0]['level'])}"] if eql else [])) + " may be targeted next.")
    if a1["trend"] == a4["trend"] == 1 and sup:
        p2.append(f"While price stays above {rnd(sup[0])}, the bullish scenario is preferred.")
    elif a1["trend"] == a4["trend"] == -1 and res:
        p2.append(f"While price stays below {rnd(res[0])}, the bearish scenario is preferred.")
    else:
        p2.append("Daily and 4H structure are not aligned; waiting for confirmation is wiser.")
    text = p1 + "\n\n" + " ".join(p2)
    pol = llm.ask("Rewrite the analysis below as a fluent, cautious, professional market note in two short paragraphs (max 110 words). "
                  "Use only these numbers, invent none, give no financial advice, output only the final text.\n\n" + text)
    return (pol if pol and len(pol) > 80 else text), res, sup


def job_daily(S, state, force=False):
    now = dt.datetime.now(TEH)
    today = now.strftime("%Y-%m-%d")
    dg = state.setdefault("diag", {})
    if not force and (now.hour < S["params"]["daily_hour"] or state.get("daily_date") == today):
        return
    if not force:
        state["daily_date"] = today          # اجرای دستی تاریخ روز را «مصرف» نمی‌کند
    dg["daily"] = f"{today} {now.strftime('%H:%M')} {'(دستی)' if force else ''}"
    lg = tpl.lang(S, "daily")
    for sym in S["symbols"]:
        try:
            A = {tf: get_an(sym, tf) for tf in ("4H", "1D")}
            price, chg = market.last_price(sym)
        except Exception as e:
            log.warning("daily %s: %s", sym, e); dg["daily"] += f" خطا {sym}: {str(e)[:60]}"; continue
        text, res, sup = (narrative if lg == "fa" else narrative_en)(sym, price, chg, A)
        W = lambda k: tpl.word(S, k, lg)
        lv = []
        if res: lv.append(f"{W('resist')}: " + " ، ".join(f"<code>{rnd(x)}</code>" for x in res))
        if sup: lv.append(f"{W('support')}: " + " ، ".join(f"<code>{rnd(x)}</code>" for x in sup))
        msg = tpl.render(S, "daily", dict(pair=pair_of(sym), coin=coin(sym), price=rnd(price), chg=f"{chg:+.1f}", arrow="📈" if chg >= 0 else "📉",
                                           narrative=esc(text), levels="\n".join(lv)))
        im = chart.draw(A["4H"], img("daily", sym, "4H"), f"{sym.replace('-', '/')} 4H", watermark=wm(S))
        publish(S, "daily_analysis", msg, image=im, etype="daily_analysis", title=f"Daily {coin(sym)}",
                symbol=sym, data=dict(price=price, trend_1d=A["1D"]["trend"], trend_4h=A["4H"]["trend"]), plain=msg)


def job_news(S, state):
    p = S["params"]
    seen = state.setdefault("news_seen", [])
    st = {}
    lg = tpl.lang(S, "news")
    titles = state.setdefault("news_titles", [])
    for it in news.pick(seen, p["news_min_importance"], p["news_max_per_run"], st, titles):
        fa = it.get("fa")
        if lg == "fa":
            title, summary = (fa["title_fa"], fa["summary_fa"]) if fa else (it["title"], "(ترجمهٔ فارسی نیاز به GEMINI_API_KEY دارد)")
        else:
            title, summary = it["title"], (it.get("desc") or "")[:280]
        link = f'<a href="{esc(it["link"])}">{esc(tpl.word(S, "src", lg))}</a>'
        msg = tpl.render(S, "news", dict(title=esc(title), summary=esc(summary), source_link=link, source=it["link"].split("/")[2] if "//" in it["link"] else ""))
        im = None
        if int(p.get("news_images", 1)) and it.get("img"):
            im = news.download_image(it["img"], img("news", "NEWS", "x"), wm(S))
        publish(S, "news", msg, image=im, etype="news", title=title, data=dict(link=it["link"], source=it["link"].split("/")[2] if "//" in it["link"] else ""), plain=msg)
    state["news_seen"] = seen[-400:]
    state["news_titles"] = titles[-150:]
    state.setdefault("diag", {})["news"] = st


def job_prices(S, state, force=False):
    p = S["params"]
    lg = tpl.lang(S, "prices")
    W = lambda k: tpl.word(S, k, lg)
    usdt, src = prices.usdt_toman()
    if not usdt:
        state.setdefault("diag", {})["prices"] = "دریافت قیمت تتر ناموفق"
        return
    gold = prices.gold18_toman(usdt, p["gold_adjust_pct"])
    now = dt.datetime.now(TEH)
    ref = state.get("price_ref")
    reason = None
    if force:
        reason = W("pr_manual")
    elif now.hour >= p["price_hour"] and state.get("price_date") != now.strftime("%Y-%m-%d"):
        reason = W("pr_daily")
    elif p["price_every_hours"] and time.time() - state.get("price_ts", 0) >= p["price_every_hours"] * 3600:
        reason = W("pr_periodic")
    elif ref:
        mv = max(abs(usdt / ref["usdt"] - 1), abs(gold / ref["gold"] - 1) if gold and ref.get("gold") else 0) * 100
        if mv >= p["price_move_pct"]:
            reason = f"{W('pr_move')} ({mv:.1f}%)"
    if not reason:
        return
    ch = lambda a, b: (f"({'🟢' if a >= b else '🔴'} {(a / b - 1) * 100:+.1f}%)" if b else "")
    g = round(gold, -3) if gold else None
    msg = tpl.render(S, "prices", dict(reason=reason, usdt=f"{usdt:,.0f}", usdt_chg=ch(usdt, ref["usdt"]) if ref else "",
                                       gold=f"{g:,.0f}" if g else "", gold_chg=ch(gold, ref.get("gold")) if ref and g else "", note=W("pr_note")))
    rows = [("USDT", f"{usdt:,.0f} TOMAN", "#26a69a")] + ([("GOLD 18K / GRAM", f"{g:,.0f} TOMAN", "#f0b90b")] if g else [])
    im = chart.card(img("price", "IRT", "x"), "IRAN MARKET", rows, footer="", watermark=wm(S), color="#f0b90b")
    publish(S, "prices", msg, image=im, etype="prices", title="USDT / Gold 18K", data=dict(usdt=usdt, gold18=gold, src=src), plain=msg)
    state.update(price_ref=dict(usdt=usdt, gold=gold), price_date=now.strftime("%Y-%m-%d"), price_ts=time.time())


def write_stats(state):
    """آمار حرفه‌ای را برای پنل وب در docs/stats.json می‌نویسد."""
    try:
        (ROOT / "docs").mkdir(exist_ok=True)
        rep = sg.report(state.get("signals", []))
        rows, overall, n = learn.factor_table(state.get("signals", []))
        rep["learn"] = dict(n=n, overall=round(overall, 1), stop_mult=learn.STOP_MULT[0], factors=[r for r in rows if r["n"] >= 5][:12])
        (ROOT / "docs" / "stats.json").write_text(json.dumps(rep, ensure_ascii=False), "utf-8")
    except Exception as e:
        log.warning("stats: %s", e)
