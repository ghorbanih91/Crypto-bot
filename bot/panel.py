"""پنل مدیریت داخل تلگرام (دکمه‌های شیشه‌ای) + دستورات."""
import json
from . import telegram as tg
from .signals import report
from . import tpl, learn
from .util import FEATURES, DEFAULT_SETTINGS, TEXT_KEYS, save, log

ROUTABLE = list(FEATURES)


def kb(rows):
    return {"inline_keyboard": rows}


def feat_menu(S):
    rows = []
    for k, name in FEATURES.items():
        on = S["features"].get(k, True)
        rows.append([{"text": f"{'✅' if on else '⛔️'} {name}", "callback_data": f"t:{k}"},
                     {"text": "📍 مقصد", "callback_data": f"r:{k}"}])
    rows.append([{"text": f"{'✅' if S['features'].get('app_feed', True) else '⛔️'} 📱 فید اپ", "callback_data": "t:app_feed"}])
    rows.append([{"text": "⬅️ بازگشت", "callback_data": "home"}])
    return "🎛 <b>ویژگی‌ها و مقصدها</b>\nروی هر گزینه بزنید تا روشن/خاموش شود.", kb(rows)


def main_menu(S):
    rows = [[{"text": "🎛 ویژگی‌ها و مقصدها", "callback_data": "feat"}, {"text": "🌐 زبان قالب‌ها", "callback_data": "lang"}],
            [{"text": "📡 کانال‌ها", "callback_data": "ch"}, {"text": "📈 آمار", "callback_data": "st"}],
            [{"text": "⚙️ پارامترها و متن‌ها", "callback_data": "pm"}, {"text": "🩺 وضعیت", "callback_data": "dg"}],
            [{"text": "▶️ اجرای فوری همهٔ بخش‌ها", "callback_data": "run"}]]
    return "🎛 <b>پنل مدیریت بات</b>\nیک بخش را انتخاب کنید:", kb(rows)


def lang_menu(S):
    rows = [[{"text": f"{n}: {'فارسی' if tpl.lang(S, k) == 'fa' else 'English'}", "callback_data": f"lg:{k}"}] for k, n in tpl.KINDS.items()]
    rows.append([{"text": "⬅️ بازگشت", "callback_data": "home"}])
    return ("🌐 <b>زبان هر قالب</b>\nبرای تغییر فارسی ⇄ English روی هر مورد بزنید.\n"
            "ویرایش متن قالب‌ها: <code>/tpl نوع زبان متن</code> یا از پنل وب.\nنوع‌ها: " + ", ".join(tpl.KINDS), kb(rows))


def route_menu(S, feat):
    r = S["routes"].get(feat, ["all"])
    rows = [[{"text": f"{'✅' if 'all' in r else '▫️'} همهٔ کانال‌ها", "callback_data": f"ra:{feat}"}]]
    for cid, title in S["channels"].items():
        rows.append([{"text": f"{'✅' if cid in r else '▫️'} {title}", "callback_data": f"rc:{feat}:{cid}"}])
    rows.append([{"text": "⬅️ بازگشت", "callback_data": "feat"}])
    return f"📍 مقصد «{FEATURES[feat]}»\nیک یا چند کانال انتخاب کنید:", kb(rows)


def channels_menu(S):
    rows = [[{"text": f"🗑 حذف {t}", "callback_data": f"cd:{c}"}] for c, t in S["channels"].items()]
    rows.append([{"text": "⬅️ بازگشت", "callback_data": "home"}])
    txt = "📡 <b>کانال‌های ثبت‌شده</b>\n" + ("\n".join(f"• {t} (<code>{c}</code>)" for c, t in S["channels"].items()) or "هنوز کانالی ثبت نشده.")
    txt += "\n\nبرای افزودن: بات را در کانال <b>ادمین</b> کنید (خودکار ثبت می‌شود) یا بنویسید:\n<code>/addchannel @username</code>"
    return txt, kb(rows)


def params_text(S):
    lines = [f"<code>{k}</code> = {v}" for k, v in S["params"].items()]
    tl = [f"<code>{k}</code> ({n}) = {tg.esc(str(S['texts'].get(k, '')) or '—')}" for k, n in TEXT_KEYS.items()]
    return ("⚙️ <b>پارامترها</b>\n" + "\n".join(lines) + "\n\n✏️ <b>متن‌ها</b>\n" + "\n".join(tl) +
            "\n\nتغییر عدد: <code>/set نام مقدار</code> (مثال: <code>/set min_score 11</code>)\n"
            "تغییر متن: <code>/text نام متن</code> (مثال: <code>/text tag_signals #سیگنال #بیتکوین</code>)\nبرای پاک کردن: <code>/text نام -</code>",
            kb([[{"text": "⬅️ بازگشت", "callback_data": "home"}]]))


def diag_text(S, state):
    import time as _t
    d = state.get("diag", {})
    ago = lambda t: f"{int((_t.time() - t) / 60)} دقیقه پیش" if t else "—"
    L = ["🩺 <b>وضعیت بات</b>", f"آخرین بررسی بازار: {ago(d.get('scan_t'))} | تعداد ارز: {d.get('n_syms', 0)}",
         f"ارز‌های ثبت‌شده: {', '.join(S['symbols'])}", f"تحلیل روزانه: {d.get('daily', 'هنوز نشده')} (ساعت تنظیم‌شده {S['params']['daily_hour']})"]
    L.append(f"زنجیرهٔ اجرا: {d.get('chain', '—')} | آخرین خاموشی: {d.get('downtime_min', 0)} دقیقه")
    L.append(f"ذخیره‌سازی در ریپو: {tg.esc(str(d.get('sync', '—')))}")
    b = d.get("best")
    if b and b[0]:
        L.append(f"بهترین امتیاز اخیر: {b[0]}/16 ({b[1]} {b[2]}) | حداقل لازم: {S['params']['min_score']}")
    if d.get("reasons"):
        L.append("دلیل رد شدن ستاپ‌ها:\n" + "\n".join(f"• {k}: {v}" for k, v in d["reasons"].items()))
    if d.get("reg"):
        L.append("ارزهای ثبت‌شده:\n" + "\n".join(f"• {k}: {tg.esc(str(v))}" for k, v in list(d["reg"].items())[:6]))
    if d.get("spot"):
        L.append("اسپات: " + tg.esc(str(d["spot"])))
    n = d.get("news")
    if n:
        L.append(f"اخبار: دریافت {n.get('fetched')} | تازه {n.get('fresh')} | کلیدواژه {n.get('kw')} | هوش‌مصنوعی موفق {n.get('llm_ok')} / ناموفق {n.get('llm_fail')} | ارسال {n.get('sent')}" + (f"\n{tg.esc(str(n.get('err')))}" if n.get("err") else ""))
    if d.get("prices"):
        L.append("قیمت‌ها: " + tg.esc(d["prices"]))
    if d.get("errors"):
        L.append("خطاها:\n" + "\n".join(tg.esc(str(e)[:150]) for e in d["errors"]))
    return "\n".join(L)


def stats_text(state):
    r = report(state.get("signals", []))
    f = lambda d: f"{d['n']} سیگنال | ✅ {d['wins']} | ❌ {d['losses']} | {d['r']:+.1f}R"
    L = ["📈 <b>آمار سیگنال‌ها</b>", "━━━━━━━━━━━━",
         f"📦 کل: <b>{r['total']}</b>  |  🟡 باز: {r['open']}  |  🔵 در حال اجرا (بعد از TP1): {r['running']}  |  ⚪️ بسته: {r['closed']}", "",
         "🎯 <b>نتایج</b>",
         f"• هدف ۱ رسیده: {r['tp1_hits']}", f"• هدف ۲ رسیده: {r['tp2']}", f"• هدف ۱ لمس شد، سپس حد ضرر: {r['be']}", f"• حد ضرر: {r['sl']}", "",
         "📊 <b>عملکرد</b>",
         f"• وین‌ریت (حداقل TP1): <b>{r['winrate']:.0f}٪</b>  |  نرخ TP2: {r['tp2_rate']:.0f}٪",
         f"• میانگین R: {r['avg_r']:+.2f}  |  مجموع R: {r['total_r']:+.1f}",
         f"💰 بازده حساب (ریسک {r['risk_pct']:g}٪ هر معامله): <b>{r['total_pct']:+.2f}٪</b>  |  بیشترین افت: -{r['max_dd_pct']:.1f}٪  |  ضریب سود: {r['profit_factor']}", f"• بهترین: {r['best']:+.1f}R  |  بدترین: {r['worst']:+.1f}R", "",
         "🕒 <b>بازه‌ها</b>", f"• ۲۴ ساعت: {f(r['p24'])}", f"• ۷ روز: {f(r['p7'])}", f"• ۳۰ روز: {f(r['p30'])}"]
    if r["by_symbol"]:
        L += ["", "🪙 <b>بر اساس ارز</b>"] + [f"• {x['key']}: {x['n']} | وین‌ریت {x['winrate']:.0f}٪ | {x['r']:+.1f}R" for x in r["by_symbol"][:5]]
    if r["by_tf"]:
        L += ["", "⏱ <b>بر اساس تایم‌فریم</b>"] + [f"• {x['key']}: {x['n']} | وین‌ریت {x['winrate']:.0f}٪ | {x['r']:+.1f}R" for x in r["by_tf"]]
    if r.get("by_model"):
        L += ["", "🧠 <b>بر اساس مدل</b>"] + [f"• مدل {x['key']}: {x['n']} | وین‌ریت {x['winrate']:.0f}٪ | {x['r']:+.1f}R" for x in r["by_model"]]
    if r.get("by_score"):
        L += ["", "⭐️ <b>بر اساس امتیاز سیگنال</b>"] + [f"• امتیاز {x['key']}: {x['n']} سیگنال | ✅ {x['wins']} ❌ {x['losses']} | وین‌ریت {x['winrate']:.0f}٪ | {x['r']:+.1f}R" for x in r["by_score"]]
    SN = {"pending": "🟠 معلق", "missed": "⌛️ از دست رفت", "pexp": "⌛️", "open": "🟡 باز", "tp1": "🔵 TP1", "tp2": "🔵 TP2", "tp3": "🏆 TP3", "be": "➖ BE", "sl": "❌ SL", "expired": "⌛️"}
    if r.get("recent"):
        L += ["", "🕒 <b>آخرین سیگنال‌ها</b>"] + [f"• {x['sym']} {x['tf']} {'🟢' if x['dir'] == 1 else '🔴'} مدل {x['model']} | امتیاز {x['score']} | {SN.get(x['status'], x['status'])}" + (f" ({x['r']:+.1f}R)" if x.get('r') is not None else "") for x in r["recent"][:10]]
    if r["by_dir"]:
        L += ["", "↕️ <b>بر اساس جهت</b>"] + [f"• {x['key']}: {x['n']} | وین‌ریت {x['winrate']:.0f}٪ | {x['r']:+.1f}R" for x in r["by_dir"]]
    return "\n".join(L)


def handle(u, S, state, save_settings):
    """یک آپدیت تلگرام را پردازش می‌کند."""
    if "my_chat_member" in u:
        m = u["my_chat_member"]; chat = m["chat"]
        if chat["type"] in ("channel", "supergroup", "group"):
            cid = str(chat["id"])
            if m["new_chat_member"]["status"] in ("administrator", "member"):
                S["channels"][cid] = chat.get("title", cid); save_settings()
                for a in tg.ADMINS:
                    try: tg.send(a, f"✅ کانال «{tg.esc(chat.get('title', cid))}» ثبت شد.")
                    except Exception: pass
            elif m["new_chat_member"]["status"] in ("left", "kicked"):
                S["channels"].pop(cid, None)
                for k in S["routes"]:
                    S["routes"][k] = [x for x in S["routes"][k] if x != cid] or ["all"]
                save_settings()
        return

    if "callback_query" in u:
        q = u["callback_query"]; uid = q["from"]["id"]
        if uid not in tg.ADMINS:
            return tg.api("answerCallbackQuery", callback_query_id=q["id"], text="دسترسی ندارید")
        chat, mid, d = q["message"]["chat"]["id"], q["message"]["message_id"], q["data"]
        tg.api("answerCallbackQuery", callback_query_id=q["id"])
        parts = d.split(":", 2)
        a = parts[0]
        if a == "t":
            S["features"][parts[1]] = not S["features"].get(parts[1], True)
        elif a == "ra":
            S["routes"][parts[1]] = ["all"]
        elif a == "rc":
            r = [x for x in S["routes"].get(parts[1], []) if x != "all"]
            r = [x for x in r if x != parts[2]] if parts[2] in r else r + [parts[2]]
            S["routes"][parts[1]] = r or ["all"]
        elif a == "cd":
            S["channels"].pop(parts[1], None)
            for k in S["routes"]:
                S["routes"][k] = [x for x in S["routes"][k] if x != parts[1]] or ["all"]
        elif a == "lg":
            cur = tpl.lang(S, parts[1])
            S.setdefault("lang", {})[parts[1]] = "en" if cur == "fa" else "fa"
        elif a == "run":
            state["force"] = list(FEATURES)
            tg.send(chat, "▶️ همهٔ بخش‌ها در چرخهٔ بعدی (چند ثانیه دیگر) اجرا می‌شوند.")
        save_settings()
        if a == "feat" or a == "t":
            txt, mk = feat_menu(S)
        elif a in ("lang", "lg"):
            txt, mk = lang_menu(S)
        elif a == "dg":
            txt, mk = diag_text(S, state), kb([[{"text": "⬅️ بازگشت", "callback_data": "home"}]])
        elif a == "r":
            txt, mk = route_menu(S, parts[1])
        elif a == "rc" or a == "ra":
            txt, mk = route_menu(S, parts[1])
        elif a in ("ch", "cd"):
            txt, mk = channels_menu(S)
        elif a == "pm":
            txt, mk = params_text(S)
        elif a == "st":
            txt, mk = stats_text(state), kb([[{"text": "⬅️ بازگشت", "callback_data": "home"}]])
        else:
            txt, mk = main_menu(S)
        return tg.edit(chat, mid, txt, mk)

    m = u.get("message")
    if not m or "text" not in m:
        return
    uid, chat, text = m["from"]["id"], m["chat"]["id"], m["text"].strip()
    if m["chat"]["type"] != "private":
        return
    cmd = text.split()[0].split("@")[0].lower()
    if cmd in ("/start", "/id") and uid not in tg.ADMINS:
        return tg.send(chat, f"شناسه عددی شما: <code>{uid}</code>\nاین عدد را در تنظیمات ADMIN_IDS قرار دهید تا بتوانید بات را مدیریت کنید.")
    if uid not in tg.ADMINS:
        return
    if cmd in ("/start", "/panel", "/menu"):
        txt, mk = main_menu(S); tg.send(chat, txt, mk)
    elif cmd == "/learn":
        tg.send(chat, learn.report_text(state))
    elif cmd in ("/diag", "/status"):
        tg.send(chat, diag_text(S, state))
    elif cmd == "/stats":
        tg.send(chat, stats_text(state))
        try:
            from . import chart
            from .util import DATA
            rp = float(S["params"].get("risk_pct", 1.0) or 1.0)
            im = chart.stats_image(report(state.get("signals", []), risk_pct=rp), str(DATA / "stats_img.png"), S.get("texts", {}).get("watermark", ""))
            tg.send_photo(chat, im, "📈 منحنی سرمایه و سود/زیان روزانه")
        except Exception as e:
            log.warning("stats image: %s", e)
    elif cmd == "/addchannel" and len(text.split()) > 1:
        ref = text.split()[1]
        try:
            info = tg.api("getChat", chat_id=ref)
            S["channels"][str(info["id"])] = info.get("title", ref); save_settings()
            tg.send(chat, f"✅ «{tg.esc(info.get('title', ref))}» ثبت شد. (مطمئن شوید بات در آن ادمین است)")
        except Exception as e:
            tg.send(chat, f"❌ نشد: {tg.esc(str(e))}\nبات باید در کانال ادمین باشد.")
    elif cmd == "/tpl":
        parts = text.split(None, 3)
        if len(parts) < 3 or parts[1] not in tpl.KINDS or parts[2] not in ("fa", "en"):
            return tg.send(chat, "استفاده: <code>/tpl نوع زبان [متن]</code>\nنوع‌ها: " + ", ".join(tpl.KINDS) + "\nزبان: fa یا en\nبدون متن = نمایش قالب فعلی ، متن = ‎-‎ بازنشانی\n\n" +
                           "\n".join(f"<b>{k}</b>: <code>{tg.esc(v)}</code>" for k, v in tpl.PLACEHOLDERS.items()))
        kind, lg = parts[1], parts[2]
        if len(parts) == 3:
            return tg.send(chat, f"<code>{tg.esc(tpl.template({**S, 'lang': {kind: lg}}, kind))}</code>\n\nمتغیرها: <code>{tg.esc(tpl.PLACEHOLDERS[kind])}</code>")
        val = "" if parts[3].strip() == "-" else parts[3]
        S.setdefault("templates", {}).setdefault(kind, {})[lg] = val
        save_settings(); tg.send(chat, "✅ قالب ذخیره شد." if val else "✅ قالب به پیش‌فرض برگشت.")
    elif cmd == "/word":
        parts = text.split(None, 3)
        if len(parts) < 3 or parts[1] not in ("fa", "en") or parts[2] not in tpl.WORDS["fa"]:
            return tg.send(chat, "استفاده: <code>/word زبان کلید متن</code>\nکلیدها: " + ", ".join(tpl.WORDS["fa"]))
        val = "" if len(parts) < 4 or parts[3].strip() == "-" else parts[3]
        S.setdefault("words", {}).setdefault(parts[1], {})[parts[2]] = val
        save_settings(); tg.send(chat, "✅ ذخیره شد.")
    elif cmd == "/lang" and len(text.split()) == 3:
        k, lg = text.split()[1:]
        if k in tpl.KINDS and lg in ("fa", "en"):
            S.setdefault("lang", {})[k] = lg; save_settings(); tg.send(chat, f"✅ زبان {tpl.KINDS[k]}: {lg}")
    elif cmd == "/text":
        parts = text.split(None, 2)
        if len(parts) < 2 or parts[1] not in TEXT_KEYS:
            return tg.send(chat, "نام‌های مجاز:\n" + "\n".join(f"<code>{k}</code> — {n}" for k, n in TEXT_KEYS.items()))
        S["texts"][parts[1]] = "" if len(parts) < 3 or parts[2].strip() == "-" else parts[2].strip()
        save_settings(); tg.send(chat, f"✅ {parts[1]} ذخیره شد.")
    elif cmd == "/set" and len(text.split()) == 3:
        k, v = text.split()[1:]
        if k not in S["params"]:
            return tg.send(chat, "پارامتر نامعتبر. لیست: /panel ← پارامترها")
        try:
            S["params"][k] = type(DEFAULT_SETTINGS["params"][k])(float(v) if "." in v else int(v))
            save_settings(); tg.send(chat, f"✅ {k} = {S['params'][k]}")
        except ValueError:
            tg.send(chat, "مقدار باید عدد باشد.")
