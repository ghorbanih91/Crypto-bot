import datetime as dt, itertools, time
from collections import Counter
from zoneinfo import ZoneInfo
import json
import numpy as np
from . import market, smc, signals as sg, signals2 as s2, signals3 as s3, signals4 as s4, spot as sp, chart, news, prices, llm, tpl, quality, learn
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
SHADOW_MAX = 25            # حداکثر سیگنال سایه‌ایِ هم‌زمان باز (برای کنترل بار ردیابی)
_n = itertools.count()
_cache, _uni = {}, [0.0, []]


def trim_sigs(sigs, cap=600):
    """سقف تعداد سیگنال‌های ذخیره‌شده: اول سایه‌ای‌های تمام‌شدهٔ قدیمی حذف می‌شوند، بعد قدیمی‌ترین‌ها."""
    if len(sigs) <= cap:
        return sigs
    extra, out = len(sigs) - cap, []
    for x in sigs:
        if extra > 0 and x.get("shadow") and x.get("status") in ("sl", "be", "tp2", "tp3", "expired", "missed", "pexp"):
            extra -= 1
            continue
        out.append(x)
    return out[-cap:]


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


def chart_an(an, sym, tf):
    """تحلیل + کندل(های) تازه و در حال تشکیل، فقط برای رسم (تا قیمت ورود/هدف/استاپ با کندل‌ها دیده شود)."""
    try:
        lv = market.candles_live(sym, tf, 40)
    except Exception:
        return an
    c = an["c"]
    m = lv.t > c.t[-1]
    if not m.any():
        return an
    cat = lambda a_, b_: np.concatenate([a_, b_[m]])
    a2 = dict(an)
    a2["c"] = market.C(cat(c.t, lv.t), cat(c.o, lv.o), cat(c.h, lv.h), cat(c.l, lv.l), cat(c.c, lv.c), cat(c.v, lv.v), c.tf)
    return a2


KIND_OF = {"v1": "signal", "v2": "signal2", "v3": "signal3", "v4": "signal3"}
MODEL_W = {"v1": "model_a", "v2": "model_b", "v3": "model_c", "v4": "model_d", "spot": "model_s"}
PEND = ("v3", "v4")          # مدل‌های حد معلق (لیمیت)


def touch_str(s):
    st = s.get("status")
    t = {"tp1": s.get("tp1_t"), "tp2": s.get("tp2_t") if s.get("model") in ("v2", "v3", "v4", "spot") else s.get("end_t"), "tp3": s.get("end_t"),
         "sl": s.get("end_t"), "be": s.get("end_t"), "open": s.get("fill_t"), "missed": s.get("end_t"), "pexp": s.get("end_t")}.get(st) or s.get("end_t")
    return dt.datetime.fromtimestamp(float(t), TEH).strftime("%Y-%m-%d %H:%M") + " (Tehran)" if t else ""


def sig_text(s, S):
    model = s.get("model", "v1")
    v2 = model == "v2"
    kind = KIND_OF.get(model, "signal")
    lg = tpl.lang(S, kind)
    long_ = s["dir"] == 1
    reasons = ""
    if int(S["params"].get("show_reasons", 1)):
        TAGS = ("کلاسیک:", "ICT:", "RTM:")
        tagged = [w for w in s["why"] if w.startswith(TAGS)]
        other = [w for w in s["why"] if not w.startswith(TAGS) and not w.startswith("RSI") and not w.startswith("ناحیه")]
        parts = (other[:4] + tagged[:3]) if model in ("v2", "v3", "v4") else (other[:3] + tagged[:3])
        reasons = " • ".join(why_en(w) if lg == "en" else w for w in parts)
    d = (S.get("texts", {}).get("disclaimer" if lg == "fa" else "disclaimer_en", "") or "").strip()
    mx = {"v1": sg.MAX_SCORE, "v2": s2.MAX_SCORE_V2, "v3": s3.MAX_SCORE_V3, "v4": s4.MAX_SCORE_V4}[model]
    v = dict(emoji="🟢" if long_ else "🔴", dir=tpl.word(S, "buy" if long_ else "sell", lg), pair=pair_of(s["sym"]), coin=coin(s["sym"]),
             tf=tpl.TF_EN[s["tf"]], tf_fa=tpl.TF_FA[s["tf"]], score=s["score"], max=mx, entry=fmt(s["entry"]), sl=fmt(s["sl"]),
             tp1=fmt(s["tp1"]), tp2=fmt(s["tp2"]), rr=f"{s['rr2']:.1f}", rr1=f"{s['rr1']:.1f}", reasons=esc(reasons), disclaimer=esc(d), time=now_str(),
             model=tpl.word(S, MODEL_W[model], lg))
    if model in ("v2", "v3", "v4"):
        v.update(entry1=fmt(s["entry"]), entry2=fmt(s["entry2"]), tp3=fmt(s["tp3"]))
    if model in PEND:
        v.update(entry1="", entry2="")            # فقط «محدودهٔ ورود» نمایش داده شود (خطوط ورود ۱/۲ حذف می‌شوند)
        zl, zh = sorted(s["zone"])
        h = int(s.get("valid_h", 24))
        v.update(zone_lo=fmt(zl), zone_hi=fmt(zh), valid=(f"{h} ساعت" if lg == "fa" else f"{h}h"))
    return tpl.render(S, kind, v)


def spot_text(s, S):
    lg = tpl.lang(S, "spot")
    reasons = ""
    if int(S["params"].get("show_reasons", 1)):
        reasons = " • ".join(s["why"][:6])
    d = (S.get("texts", {}).get("disclaimer" if lg == "fa" else "disclaimer_en", "") or "").strip()
    pct = lambda x: f"{(x / s['entry'] - 1) * 100:.1f}"
    zl, zh = sorted(s["zone"])
    v = dict(pair=pair_of(s["sym"]), coin=coin(s["sym"]), price=fmt(s["entry"]), zone_lo=fmt(zl), zone_hi=fmt(zh), sl=fmt(s["sl"]), sl_pct=pct(s["sl"]),
             tp1=fmt(s["tp1"]), tp1_pct=pct(s["tp1"]), tp2=fmt(s["tp2"]), tp2_pct=pct(s["tp2"]), tp3=fmt(s["tp3"]), tp3_pct=pct(s["tp3"]),
             score=s["score"], max=sp.MAX_SPOT, reasons=esc(reasons), disclaimer=esc(d), time=now_str())
    return tpl.render(S, "spot", v)


def result_text(s, S):
    lg = tpl.lang(S, "result")
    st, model = s["status"], s.get("model", "v1")
    multi = model in ("v2", "v3", "v4", "spot")
    price = {"sl": s["sl"], "tp1": s["tp1"], "tp2": s["tp2"], "tp3": s.get("tp3"), "open": s["entry"], "missed": s.get("miss_px")}.get(st) or s["entry"]
    u = tpl.word(S, "r_unit", lg)
    if "r" in s and st in ("sl", "be", "tp2", "tp3") and not (multi and st == "tp2"):
        r = f"{s['r']:+.2f}{u}"
    elif multi and st in ("tp1", "tp2"):
        r = f"{s.get('r_partial', 0):+.2f}{u}"
    else:
        r = ""
    key = {"open": "res_fill", "pexp": "res_pexp", "missed": "res_missed"}.get(st) or ("res_tp2b" if multi and st == "tp2" else "res_" + st)
    v = dict(result=tpl.word(S, key, lg), pair=pair_of(s["sym"]), coin=coin(s["sym"]), tf=tpl.TF_EN[s["tf"]],
             tf_fa=tpl.TF_FA[s["tf"]], dir=tpl.word(S, "buy" if s["dir"] == 1 else "sell", lg), entry=fmt(s["entry"]), price=fmt(price), r=r,
             time=now_str(), touch=touch_str(s), model=tpl.word(S, MODEL_W[model], lg))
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


BANNER = {"missed": ("MISSED", "#8aa0c0"), "pexp": ("EXPIRED", "#8aa0c0"), "sl": ("STOP LOSS", "#ef5350"), "tp1": ("TP1 HIT", "#26a69a"), "tp2": ("TP2 HIT", "#26a69a"), "tp3": ("TP3 HIT", "#26a69a"),
          "be": ("BREAKEVEN", "#8aa0c0"), "expired": ("EXPIRED", "#8aa0c0")}


def announce_signal(S, s, an_tf):
    """چارت + پیام سیگنال را در صف ارسال می‌گذارد."""
    sym, tf, model = s["sym"], s["tf"], s.get("model", "v1")
    txt = spot_text(s, S) if model == "spot" else sig_text(s, S)
    try:
        im = chart.draw(chart_an(an_tf, sym, tf), img("sig", sym, tf), f"{sym.replace('-', '/')} {tf} | {now_str()}", sig=s, watermark=wm(S), new=True,
                        banner=("PENDING LIMIT", "#f0b90b") if model in PEND else (("SPOT", "#26a69a") if model == "spot" else None))
    except Exception as e:                       # اگر چارت خراب شد، پیام بدون تصویر ارسال شود
        log.warning("chart %s: %s", sym, e)
        im = None
    feat = "spot" if model == "spot" else "signals"
    lab = {"v1": "A", "v2": "B", "v3": "C", "v4": "D", "spot": "SPOT"}[model]
    publish(S, feat, txt, image=im, etype="signal", title=f"{coin(sym)} {tf} {'LONG' if s['dir'] == 1 else 'SHORT'} ({lab})",
            symbol=sym, data=s, plain=txt, key=s["id"])


ACTIVE = {"v1": ("open", "tp1"), "v2": ("open", "tp1", "tp2"), "v3": ("pending", "open", "tp1", "tp2"), "v4": ("pending", "open", "tp1", "tp2"), "spot": ("open", "tp1", "tp2")}


def track_signals(S, state, errs):
    """ردیابی دقیق با کندل ۱دقیقه‌ای بعد از لحظهٔ ورود (اسپات: ۴ساعته)؛ نتیجه به همان پیام ریپلای می‌شود."""
    p = S["params"]
    sigs = state.setdefault("signals", [])
    for s_ in sigs:
        model = s_.get("model", "v1")
        prev = s_.get("status", "pending" if model in PEND else "open")
        if prev not in ACTIVE[model]:
            continue
        shadow = bool(s_.get("shadow"))
        if shadow:                                   # سایه‌ای‌ها کم‌تر چک می‌شوند (کاهش بار API)
            if time.time() - s_.get("trk", 0) < 120:
                continue
            s_["trk"] = time.time()
        if model == "spot":
            if time.time() - s_.get("trk", 0) < 300:
                continue
            s_["trk"] = time.time()
            s_["last_t"] = max(float(s_.get("last_t", 0)), float(int(s_.get("ts", s_["t"])) // 14400 * 14400))
            try:
                c1 = market.klines_since(s_["sym"], s_["last_t"] + 1, interval="4h")
            except Exception as e:
                errs.append(f"track {s_['sym']}: {str(e)[:70]}"); continue
        else:
            s_["last_t"] = max(float(s_.get("last_t", 0)), float(int(s_.get("ts", s_["t"])) // 60 * 60))
            try:
                c1 = market.klines_since(s_["sym"], s_["last_t"] + 60)
            except Exception as e:
                errs.append(f"track {s_['sym']}: {str(e)[:70]}"); continue
        if len(c1) == 0:
            continue
        s_.setdefault("be", bool(int(p.get("move_be", 1))))
        fn = {"v1": sg.resolve, "v2": s2.resolve2, "v3": s3.resolve3, "v4": s3.resolve3, "spot": sp.resolve_spot}[model]
        if not fn(s_, c1):
            continue
        if shadow:                                   # فقط برای یادگیری؛ پیامی ارسال نمی‌شود
            continue
        if not int(p.get({"v1": "publish_v1", "v2": "publish_v2", "v3": "publish_v3", "v4": "publish_v4", "spot": "publish_spot"}[model], 1)):
            continue
        feat = "spot" if model == "spot" else "signals"
        steps = []
        if prev == "pending" and s_["status"] not in ("pending", "missed", "pexp"):
            steps.append("open")                 # ابتدا پیام «ورود فعال شد»
        if s_["status"] != "open" or prev != "pending":
            steps.append(s_["status"])
        for stt in steps:
            sn = dict(s_); sn["status"] = stt
            if stt == "open":
                sn["fill_t"] = s_.get("fill_t")
            try:
                tf_ = "1D" if model == "spot" else s_["tf"]
                an = get_an(s_["sym"], tf_)
                im = chart.draw(chart_an(an, s_["sym"], tf_), img("upd", s_["sym"], tf_), f"{s_['sym'].replace('-', '/')} {tf_} | {now_str()}", sig=s_ if stt != "open" else sn,
                                watermark=wm(S), banner=BANNER.get(stt, ("FILLED", "#26a69a")))
            except Exception as e:
                log.warning("result chart: %s", e); im = None
            msg = result_text(sn, S)
            publish(S, feat, msg, image=im, etype="signal_update", title=f"{coin(s_['sym'])} {stt}", symbol=s_["sym"], data=s_, plain=msg, reply_to=s_.get("id"))


def pm_text(s_):
    pm = s_["pm"]
    why = [w for w in s_.get("why", []) if not w.startswith("RSI")][:6]
    rev = pm["rev"]
    L = [f"📋 <b>بررسی استاپ</b> | #{pair_of(s_['sym'])} · {tpl.TF_EN[s_['tf']]} · مدل {learn.MN.get(s_.get('model', 'v1'), 'A')} · امتیاز {s_.get('score')}",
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
            if pm and not s_.get("shadow"):
                for a in tg.ADMINS:
                    try:
                        tg.send(a, pm_text(s_))
                    except Exception:
                        pass
    if time.time() - state.get("learn_t", 0) > 600:
        state["learn_t"] = time.time()
        bases = {"v1": int(p.get("min_score", 10)), "v2": int(p.get("min_score_v2", 10)), "v3": int(p.get("min_score_v3", 6)), "v4": int(p.get("min_score_v4", 8))}
        for ch in learn.update(state, bases)[:8]:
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
        if s_.get("shadow") or s_.get("announced") or not int(p.get("publish_" + s_.get("model", "v1"), 1)):
            continue
        if s_["id"] in router.MSGMAP:
            s_["announced"] = True; continue
        age = time.time() - s_.get("ts", 0)
        if s_["id"] in queued or age < 150 or age > 3600 or s_.get("retries", 0) >= 3 or s_.get("status", "open") not in ("open", "pending"):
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
    openers = [s["sym"] for s in sigs if s.get("status", "open") in ("open", "pending", "tp1", "tp2") and s.get("model") != "spot"]
    syms = reg + uni + [x for x in dict.fromkeys(openers) if x not in reg + uni]
    msgs = 0
    quality.CFG.update(poi=int(p.get("require_htf_poi", 1)), confirm=int(p.get("v1_confirm", 1)))
    s3.CFG["min_fill"] = float(p.get("v3_min_fill", 0.5))
    learn.CFG.update(thr=int(p.get("auto_threshold", 1)), seg=int(p.get("learn_segments", 1)))
    if not int(p.get("auto_learn", 1)):
        learn.reset()
    miss_h, sl_h = float(p.get("cooldown_miss_h", 4)), float(p.get("cooldown_sl_h", 3))
    n_shadow = sum(1 for x in sigs if x.get("shadow") and x.get("status", "open") in ("open", "pending", "tp1", "tp2"))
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
        quality.CFG["poi_b"] = int(p.get("b_poi_hard", 0))
        models = [m for m in ("v3", "v4") if int(p.get("model_" + m, 1))]      # مدل‌های A/B حذف شده‌اند
        for tf in (("15m", "1H") if S["features"].get("signals", True) and "1H" in A else ()):
            for model in models:
                d = {}
                learn.LAST_ADJ[0] = 0
                if model == "v1":
                    s = sg.find_signal(sym, tf, A[tf], A["4H"], A["1D"], p["min_rr"], diag=d, price=livep, an1h=A["1H"]); need = p["min_score"]
                elif model == "v2":
                    s = s2.find_signal_v2(sym, tf, A[tf], A["4H"], A["1D"], p["min_rr"], diag=d, price=livep, an1h=A["1H"]); need = p.get("min_score_v2", 10)
                elif model == "v4":
                    s = s4.find_signal_v4(sym, tf, A[tf], A["4H"], A["1D"], p["min_rr"], diag=d, price=livep, an1h=A["1H"]); need = p.get("min_score_v4", 8)
                else:
                    if tf != "1H":
                        continue
                    s = s3.find_signal_v3(sym, tf, A[tf], A["4H"], A["1D"], p["min_rr"], diag=d, price=livep, an1h=A["1H"]); need = p.get("min_score_v3", 6)
                why = d.get("why", "")
                reasons[f"[{model}] {why}"] += 1
                if is_reg:
                    reg_diag[f"{coin(sym)} {tf} {model}"] = f"{why} ({d.get('score', 0)})" if d.get("score") else why
                if d.get("score", 0) > best[0]:
                    best = (d["score"], coin(sym) + f" {model}", tf)
                if not s:
                    continue
                s["adj"] = int(learn.LAST_ADJ[0])
                base_need, need = need, need + learn.thr_bonus(model)
                shadow = False
                if s["score"] < need:
                    # سایه‌ای: امتیاز خامِ سیگنال به حد پایه می‌رسد ولی یادگیری آن را (فعلاً) منتشر نمی‌کند → بی‌صدا ردیابی می‌شود تا یادگیری بتواند اصلاحش کند
                    if int(p.get("learn_shadow", 1)) and int(p.get("auto_learn", 1)) and s["score"] - s["adj"] >= base_need and n_shadow < SHADOW_MAX:
                        shadow = True
                    else:
                        continue
                if sg.blocked(sigs, sym, s["dir"], tf, model, shadow):
                    reasons["سیگنال قبلی هنوز باز است"] += 1; continue
                cool = sg.cooling(sigs, sym, s["dir"], model, miss_h, sl_h)
                if cool:
                    reasons[cool] += 1; continue
                key = f"{'s|' if shadow else ''}{model}|{sym}|{s['dir']}|{round(s['entry'] / (A[tf]['atr'][-1] * 3))}"
                if time.time() - keys.get(key, 0) < 6 * 3600:
                    continue
                keys[key] = time.time()
                s["id"] = f"{int(time.time())}{coin(sym)}{tf}{model}" + ("s" if shadow else "")
                s["ts"] = time.time()
                s["last_t"] = float(int(s["ts"]) // 60 * 60)          # ردیابی فقط از دقیقهٔ بعد از ورود
                s["be"] = bool(int(p.get("move_be", 1)))
                if model in PEND:
                    s["cancel_tp"] = int(p.get("v3_cancel_tp", 1))
                if shadow:
                    s["shadow"] = True; n_shadow += 1
                sigs.append(s)
                state["signals"] = sigs = trim_sigs(sigs)
                if not shadow and int(p.get("publish_" + model, 1)):
                    try:
                        announce_signal(S, s, A[tf])
                    except Exception as e:
                        errs.append(f"announce {sym}: {str(e)[:80]}"); log.warning("announce: %s", e)
    state["sig_keys"] = {k: v for k, v in keys.items() if time.time() - v < 86400}
    write_stats(state, p)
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


def write_stats(state, p=None):
    """آمار حرفه‌ای را برای پنل وب در docs/stats.json می‌نویسد (شامل منحنی سرمایه، افت سرمایه، درصدها و وضعیت یادگیری)."""
    try:
        (ROOT / "docs").mkdir(exist_ok=True)
        rp = float((p or {}).get("risk_pct", 1.0) or 1.0)
        sigs_all = state.get("signals", [])
        act = [x for x in sigs_all if x.get("model") in ("v3", "v4") or x.get("shadow")] if int((p or {}).get("stats_active_only", 1)) else sigs_all
        rep = sg.report(act, risk_pct=rp)
        rows, overall, n = learn.factor_table(state.get("signals", []))
        L = state.get("learn", {})
        strong = sorted([r for r in rows if r["n"] >= 6], key=lambda r: -r["shr_r"])
        fac = strong[:7] + [r for r in strong[::-1][:7] if r not in strong[:7]]
        rep["learn"] = dict(n=n, overall=round(overall, 1), stop_mult=learn.STOP_MULT[0], factors=fac, base_r=L.get("base_r", 0.0), n_shadow=L.get("n_shadow", 0),
                            thr={k: v for k, v in learn.THR.items()}, segs=[dict(k=k, label=learn.seg_label(k), adj=v) for k, v in sorted(learn.SEG.items(), key=lambda x: x[1])],
                            log=L.get("log", [])[-10:], stop_frac=L.get("stop_frac"))
        (ROOT / "docs" / "stats.json").write_text(json.dumps(rep, ensure_ascii=False), "utf-8")
    except Exception as e:
        log.warning("stats: %s", e)


def job_spot(S, state):
    """سیگنال اسپات: حمایت‌های مهم هفتگی/روزانه در جهت روند، با تأیید ۴ساعته."""
    p = S["params"]
    if not S["features"].get("spot", True):
        return
    sigs = state.setdefault("signals", [])
    dg = state.setdefault("diag", {})
    reasons, best = Counter(), (0, "")
    try:
        top = int(p.get("spot_universe_top", 40))
        uni = list(dict.fromkeys(S["symbols"] + (market.universe(top) if top else [])))
    except Exception as e:
        dg["spot"] = f"universe: {str(e)[:60]}"; return
    n_ok = 0
    for sym in uni:
        if sym.startswith("XAU"):
            continue
        if any(x["sym"] == sym and x.get("model") == "spot" and (x.get("status", "open") in ("open", "tp1", "tp2") or time.time() - x.get("ts", 0) < 7 * 86400) for x in sigs):
            continue
        try:
            aw, ad, a4 = get_an(sym, "1W"), get_an(sym, "1D"), get_an(sym, "4H")
        except Exception:
            continue
        d = {}
        s = sp.find_spot(sym, aw, ad, a4, price=market.live(sym), diag=d)
        n_ok += 1
        reasons[d.get("why", "")] += 1
        if d.get("score", 0) > best[0]:
            best = (d["score"], coin(sym))
        if not s or s["score"] < p.get("spot_min_score", 6):
            continue
        s["id"] = f"{int(time.time())}{coin(sym)}spot"
        s["ts"] = time.time()
        s["last_t"] = float(int(s["ts"]) // 14400 * 14400)
        s["be"] = bool(int(p.get("move_be", 1)))
        sigs.append(s)
        state["signals"] = sigs = trim_sigs(sigs)
        if int(p.get("publish_spot", 1)):
            try:
                announce_signal(S, s, ad)
            except Exception as e:
                dg["spot"] = f"announce {sym}: {str(e)[:60]}"
    dg["spot"] = f"{n_ok} ارز بررسی شد | بهترین امتیاز {best[0]} {best[1]} | " + " ، ".join(f"{k}: {v}" for k, v in reasons.most_common(3))
