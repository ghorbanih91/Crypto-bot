import datetime as dt, itertools, time
from collections import Counter
from zoneinfo import ZoneInfo
from . import market, smc, signals as sg, chart, news, prices, llm
from .router import publish
from .telegram import esc
from .util import DATA, fmt, rnd, log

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


def sig_text(s, S):
    long_ = s["dir"] == 1
    TAGS = ("کلاسیک:", "ICT:", "RTM:")
    tagged = [w for w in s["why"] if w.startswith(TAGS)]
    other = [w for w in s["why"] if not w.startswith(TAGS) and not w.startswith("RSI") and not w.startswith("ناحیه")]
    t = [f"{'🟢' if long_ else '🔴'} <b>سیگنال {'خرید 📈' if long_ else 'فروش 📉'} | #{coin(s['sym'])}USDT</b>",
         f"⏱ تایم‌فریم: {TF_FA[s['tf']]}   ⭐️ کیفیت: {s['score']}/{sg.MAX_SCORE}", SEP,
         f"📍 ورود: <code>{fmt(s['entry'])}</code>",
         f"🛑 حد ضرر: <code>{fmt(s['sl'])}</code>",
         f"🎯 هدف ۱: <code>{fmt(s['tp1'])}</code>",
         f"🎯 هدف ۲: <code>{fmt(s['tp2'])}</code>",
         f"⚖️ ریسک به ریوارد: <code>1:{s['rr2']:.1f}</code>", SEP,
         "🧠 " + " • ".join(other[:3] + tagged[:3])]
    d = S.get("texts", {}).get("disclaimer", "").strip()
    if d:
        t += ["", esc(d)]
    return rtl(t)


def event_line(e):
    up = e["dir"] == 1
    lvl = f"<code>{rnd(e['level'])}</code>"
    if e["kind"] == "Sweep":
        return f"🧲 جارو شدن نقدینگی {'کف‌ها' if up else 'سقف‌ها'} در {lvl} ➜ احتمال حرکت {'صعودی 📈' if up else 'نزولی 📉'}"
    name = "تغییر ساختار (CHoCH)" if e["kind"] == "CHoCH" else "شکست ساختار (BOS)"
    return f"{'🟢' if up else '🔴'} {name} {'صعودی' if up else 'نزولی'} — کندل {'بالای' if up else 'زیر'} {lvl}" + (" ⚠️" if e["kind"] == "CHoCH" else "")


def _recent_events(an, bars=2):
    n = len(an["c"])
    return [e for e in an["events"] if e["i"] >= n - bars] + [e for e in an["sweeps"] if e["i"] >= n - bars]


BANNER = {"sl": ("STOP LOSS", "#ef5350"), "tp1": ("TP1 HIT", "#26a69a"), "tp2": ("TP2 HIT", "#26a69a"),
          "be": ("BREAKEVEN", "#8aa0c0"), "expired": ("EXPIRED", "#8aa0c0")}
UPD = {"sl": "❌ حد ضرر فعال شد", "tp1": "✅ هدف ۱ رسید — حد ضرر را روی ورود ببرید", "tp2": "🏆 هدف ۲ رسید",
       "be": "➖ با سود هدف ۱ بسته شد", "expired": "⌛️ سیگنال منقضی شد"}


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
    openers = [s["sym"] for s in sigs if s.get("status", "open") in ("open", "tp1")]
    syms = reg + uni + [x for x in dict.fromkeys(openers) if x not in reg + uni]
    msgs = 0
    for sym in syms:
        is_reg = sym in reg
        try:
            A = {"4H": get_an(sym, "4H"), "1D": get_an(sym, "1D")}
            if is_reg or sym in openers or A["4H"]["trend"] != 0:
                A["15m"], A["1H"] = get_an(sym, "15m"), get_an(sym, "1H")
        except Exception as e:
            errs.append(f"{sym}: {str(e)[:80]}"); continue
        # ردیابی سیگنال‌های باز
        for s in sigs:
            if s["sym"] == sym and s.get("status", "open") in ("open", "tp1") and s["tf"] in A:
                if sg.resolve(s, A[s["tf"]]["c"]):
                    msg = rtl([UPD[s["status"]], SEP, f"#{coin(sym)}USDT · {TF_FA[s['tf']]} · {'خرید' if s['dir'] == 1 else 'فروش'} از <code>{fmt(s['entry'])}</code>"])
                    im = chart.draw(A[s["tf"]], img("upd", sym, s["tf"]), f"{sym.replace('-', '/')} {s['tf']}", sig=s, watermark=wm(S), banner=BANNER[s["status"]])
                    publish(S, "signals", msg, image=im, etype="signal_update", title=f"{coin(sym)} {s['status']}", symbol=sym, data=s, plain=msg)
        # رویدادهای چارت (فقط ارزهای ثبت‌شده)
        for tf in (("4H", "1D", "1H") if is_reg and S["features"].get("events", True) and "1H" in A else ()):
            an, items = A[tf], []
            for e in _recent_events(an):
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
            lines = [f"🔔 <b>رویداد چارت | #{coin(sym)}USDT</b>", f"⏱ تایم‌فریم: {TF_FA[tf]}", SEP] + [event_line(e) for e in items]
            msg = rtl(lines)
            im = chart.draw(an, img("ev", sym, tf), f"{sym.replace('-', '/')} {tf}", watermark=wm(S))
            publish(S, "events", msg, image=im, etype="chart_event", title=f"{coin(sym)} {tf} " + "/".join(e["kind"] for e in items),
                    symbol=sym, data=dict(tf=tf, events=[dict(kind=e["kind"], dir=e["dir"], level=e["level"]) for e in items]), plain=msg)
        # سیگنال جدید (همهٔ ارزها)
        for tf in (("15m", "1H") if S["features"].get("signals", True) and "1H" in A else ()):
            d = {}
            s = sg.find_signal(sym, tf, A[tf], A["4H"], A["1D"], p["min_rr"], diag=d)
            why = d.get("why", "")
            reasons[why] += 1
            if is_reg:
                reg_diag[f"{coin(sym)} {tf}"] = f"{why} ({d.get('score', 0)})" if d.get("score") else why
            if d.get("score", 0) > best[0]:
                best = (d["score"], coin(sym), tf)
            if not s or s["score"] < p["min_score"]:
                continue
            if sg.blocked(sigs, sym, s["dir"], tf):
                reasons["سیگنال قبلی هنوز باز است"] += 1; continue
            key = f"{sym}|{s['dir']}|{round(s['entry'] / (A[tf]['atr'][-1] * 3))}"
            if time.time() - keys.get(key, 0) < 6 * 3600:
                continue
            keys[key] = time.time()
            s["id"] = f"{int(time.time())}{coin(sym)}{tf}"
            sigs.append(s)
            state["signals"] = sigs = sigs[-300:]
            im = chart.draw(A[tf], img("sig", sym, tf), f"{sym.replace('-', '/')} {tf} — {'LONG' if s['dir'] == 1 else 'SHORT'} ({s['score']}/{sg.MAX_SCORE})", sig=s, watermark=wm(S))
            txt = sig_text(s, S)
            publish(S, "signals", txt, image=im, etype="signal", title=f"{coin(sym)} {tf} {'LONG' if s['dir'] == 1 else 'SHORT'}",
                    symbol=sym, data=s, plain=txt)
    state["sig_keys"] = {k: v for k, v in keys.items() if time.time() - v < 86400}
    dg.update(scan_t=time.time(), n_syms=len(syms), reasons=dict(reasons.most_common(6)), best=list(best), reg=reg_diag, errors=errs[-4:])


def _near(levels, price, above=True, k=2):
    return sorted({round(x, 2) for x in levels if (x > price) == above}, key=lambda x: abs(x - price))[:k]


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


def job_daily(S, state, force=False):
    now = dt.datetime.now(TEH)
    today = now.strftime("%Y-%m-%d")
    dg = state.setdefault("diag", {})
    if not force and (now.hour < S["params"]["daily_hour"] or state.get("daily_date") == today):
        return
    if not force:
        state["daily_date"] = today          # اجرای دستی تاریخ روز را «مصرف» نمی‌کند
    dg["daily"] = f"{today} {now.strftime('%H:%M')} {'(دستی)' if force else ''}"
    for sym in S["symbols"]:
        try:
            A = {tf: get_an(sym, tf) for tf in ("4H", "1D")}
            price, chg = market.last_price(sym)
        except Exception as e:
            log.warning("daily %s: %s", sym, e); dg["daily"] += f" خطا {sym}: {str(e)[:60]}"; continue
        text, res, sup = narrative(sym, price, chg, A)
        lines = [f"📊 <b>تحلیل روزانه | #{coin(sym)}USDT</b>", f"💰 قیمت: <code>{rnd(price)}</code> دلار  {'📈' if chg >= 0 else '📉'} {chg:+.1f}٪", SEP]
        lines += [esc(x) if x else "" for x in text.split("\n")]
        if res or sup:
            lines += ["", SEP]
            if res: lines.append("🔺 مقاومت: " + " ، ".join(f"<code>{rnd(x)}</code>" for x in res))
            if sup: lines.append("🔻 حمایت: " + " ، ".join(f"<code>{rnd(x)}</code>" for x in sup))
        msg = rtl(lines)
        im = chart.draw(A["4H"], img("daily", sym, "4H"), f"{sym.replace('-', '/')} 4H", watermark=wm(S))
        publish(S, "daily_analysis", msg, image=im, etype="daily_analysis", title=f"تحلیل روزانه {coin(sym)}",
                symbol=sym, data=dict(price=price, trend_1d=A["1D"]["trend"], trend_4h=A["4H"]["trend"]), plain=msg)


def job_news(S, state):
    p = S["params"]
    seen = state.setdefault("news_seen", [])
    st = {}
    for it in news.pick(seen, p["news_min_importance"], p["news_max_per_run"], st):
        fa = it.get("fa")
        if fa:
            msg = rtl([f"📰 <b>{esc(fa['title_fa'])}</b>", SEP, esc(fa['summary_fa']), "", f"🔗 <a href=\"{esc(it['link'])}\">منبع خبر</a>"])
        else:
            msg = f"📰 <b>{esc(it['title'])}</b>\n" + rtl([SEP, "(ترجمهٔ فارسی نیاز به GEMINI_API_KEY دارد)", f"🔗 <a href=\"{esc(it['link'])}\">منبع خبر</a>"])
        im = chart.card(img("news", "NEWS", "x"), "CRYPTO NEWS", [("", it["title"], None)], footer=it["link"].split("/")[2] if "//" in it["link"] else "", watermark=wm(S))
        publish(S, "news", msg, image=im, etype="news", title=(fa or it).get("title_fa", it["title"]), data=dict(link=it["link"]), plain=msg)
    state["news_seen"] = seen[-300:]
    state.setdefault("diag", {})["news"] = st


def job_prices(S, state, force=False):
    p = S["params"]
    usdt, src = prices.usdt_toman()
    if not usdt:
        state.setdefault("diag", {})["prices"] = "دریافت قیمت تتر ناموفق"
        return
    gold = prices.gold18_toman(usdt, p["gold_adjust_pct"])
    now = dt.datetime.now(TEH)
    ref = state.get("price_ref")
    reason = None
    if force:
        reason = "درخواست دستی"
    elif now.hour >= p["price_hour"] and state.get("price_date") != now.strftime("%Y-%m-%d"):
        reason = "گزارش روزانه"
    elif p["price_every_hours"] and time.time() - state.get("price_ts", 0) >= p["price_every_hours"] * 3600:
        reason = "گزارش دوره‌ای"
    elif ref:
        mv = max(abs(usdt / ref["usdt"] - 1), abs(gold / ref["gold"] - 1) if gold and ref.get("gold") else 0) * 100
        if mv >= p["price_move_pct"]:
            reason = f"حرکت شدید ({mv:.1f}٪)"
    if not reason:
        return
    ch = lambda a, b: (f" ({'🟢' if a >= b else '🔴'} {(a / b - 1) * 100:+.1f}٪)" if b else "")
    g = round(gold, -3) if gold else None
    t = [f"💵 <b>قیمت بازار ایران</b> | {reason}", SEP, f"💲 تتر: <code>{usdt:,.0f}</code> تومان{ch(usdt, ref['usdt']) if ref else ''}"]
    if g:
        t.append(f"🥇 طلای ۱۸ عیار: <code>{g:,.0f}</code> تومان/گرم{ch(gold, ref.get('gold')) if ref else ''}")
        t.append("ℹ️ طلا تخمینی بر پایهٔ قیمت جهانی است")
    msg = rtl(t)
    rows = [("USDT", f"{usdt:,.0f} TOMAN", "#26a69a")] + ([("GOLD 18K / GRAM", f"{g:,.0f} TOMAN", "#f0b90b")] if g else [])
    im = chart.card(img("price", "IRT", "x"), "IRAN MARKET", rows, footer=reason.split(" (")[0] if reason.isascii() else "", watermark=wm(S), color="#f0b90b")
    publish(S, "prices", msg, image=im, etype="prices", title="قیمت تتر و طلا", data=dict(usdt=usdt, gold18=gold, src=src), plain=msg)
    state.update(price_ref=dict(usdt=usdt, gold=gold), price_date=now.strftime("%Y-%m-%d"), price_ts=time.time())
