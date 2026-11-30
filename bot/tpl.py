"""قالب‌های پیام (فارسی/انگلیسی) و کلمات؛ همه از پنل قابل تغییرند."""
import re

KINDS = {"signal": "سیگنال مدل A", "signal2": "سیگنال مدل B (۲ ورود، ۳ هدف)", "result": "نتیجهٔ سیگنال", "event": "رویداد چارت", "daily": "تحلیل روزانه", "news": "خبر", "prices": "قیمت‌ها"}
SEP = "┄┄┄┄┄┄┄┄┄┄┄┄"
RLM, LRM = "\u200f", "\u200e"

PLACEHOLDERS = {
    "signal": "{emoji} {dir} {pair} {coin} {tf} {tf_fa} {score} {max} {entry} {sl} {tp1} {tp2} {rr} {rr1} {reasons} {disclaimer} {time} {sep}",
    "signal2": "{emoji} {dir} {pair} {coin} {tf} {tf_fa} {score} {max} {entry1} {entry2} {sl} {tp1} {tp2} {tp3} {rr} {reasons} {disclaimer} {time} {model} {sep}",
    "result": "{result} {pair} {coin} {tf} {tf_fa} {dir} {entry} {price} {r} {time} {model} {sep}",
    "event": "{pair} {coin} {tf} {tf_fa} {lines} {sep}",
    "daily": "{pair} {coin} {price} {chg} {arrow} {narrative} {levels} {sep}",
    "news": "{title} {summary} {source_link} {source} {sep}",
    "prices": "{reason} {usdt} {usdt_chg} {gold} {gold_chg} {note} {sep}",
}

TPL = {
    "signal2": {
        "fa": "{emoji} <b>سیگنال {dir} | #{pair}</b>  <i>{model}</i>\n⏱ تایم‌فریم: {tf_fa}   ⭐️ کیفیت: {score}/{max}\n🕒 {time}\n{sep}\n📍 ورود ۱ (بازار): <code>{entry1}</code>\n📍 ورود ۲ (لیمیت): <code>{entry2}</code>\n🛑 حد ضرر: <code>{sl}</code>\n🎯 هدف ۱: <code>{tp1}</code>\n🎯 هدف ۲: <code>{tp2}</code>\n🎯 هدف ۳: <code>{tp3}</code>\n⚖️ ریسک به ریوارد (تا هدف ۲): <code>1:{rr}</code>\n{sep}\n🧠 {reasons}\n\n{disclaimer}",
        "en": "<b>#{pair}  |  {tf}</b>  <i>{model}</i>\n{emoji} <b>{dir}</b>   ⭐️ Quality: {score}/{max}\n🕒 {time}\n{sep}\n📍 Entry 1 (market): <code>{entry1}</code>\n📍 Entry 2 (limit): <code>{entry2}</code>\n🛑 Stop loss: <code>{sl}</code>\n🎯 TP1: <code>{tp1}</code>\n🎯 TP2: <code>{tp2}</code>\n🎯 TP3: <code>{tp3}</code>\n⚖️ R/R (to TP2): <code>1:{rr}</code>\n{sep}\n🧠 {reasons}\n\n{disclaimer}",
    },
    "signal": {
        "fa": "{emoji} <b>سیگنال {dir} | #{pair}</b>\n⏱ تایم‌فریم: {tf_fa}   ⭐️ کیفیت: {score}/{max}\n🕒 {time}\n{sep}\n📍 ورود: <code>{entry}</code>\n🛑 حد ضرر: <code>{sl}</code>\n🎯 هدف ۱: <code>{tp1}</code>\n🎯 هدف ۲: <code>{tp2}</code>\n⚖️ ریسک به ریوارد: <code>1:{rr}</code>\n{sep}\n🧠 {reasons}\n\n{disclaimer}",
        "en": "<b>#{pair}  |  {tf}</b>\n{emoji} <b>{dir}</b>   ⭐️ Quality: {score}/{max}\n🕒 {time}\n{sep}\n📍 Entry: <code>{entry}</code>\n🛑 Stop loss: <code>{sl}</code>\n🎯 TP1: <code>{tp1}</code>\n🎯 TP2: <code>{tp2}</code>\n⚖️ R/R: <code>1:{rr}</code>\n{sep}\n🧠 {reasons}\n\n{disclaimer}",
    },
    "result": {
        "fa": "{result}\n{sep}\n#{pair} · {tf_fa} · {dir}\n💰 قیمت: <code>{price}</code>\n📍 ورود: <code>{entry}</code>\n📊 نتیجه: {r}\n🕒 {time}",
        "en": "<b>#{pair}  |  {tf}</b>\n{result}\nPrice: <code>{price}</code>\nEntry: <code>{entry}</code>\nResult: {r}\n🕒 {time}",
    },
    "event": {
        "fa": "🔔 <b>رویداد چارت | #{pair}</b>\n⏱ تایم‌فریم: {tf_fa}\n{sep}\n{lines}",
        "en": "🔔 <b>#{pair}  |  {tf}</b>\n{sep}\n{lines}",
    },
    "daily": {
        "fa": "📊 <b>تحلیل روزانه | #{pair}</b>\n💰 قیمت: <code>{price}</code> دلار  {arrow} {chg}٪\n{sep}\n{narrative}\n\n{sep}\n{levels}",
        "en": "📊 <b>Daily Analysis | #{pair}</b>\n💰 Price: <code>{price}</code>  {arrow} {chg}%\n{sep}\n{narrative}\n\n{sep}\n{levels}",
    },
    "news": {
        "fa": "📰 <b>{title}</b>\n{sep}\n{summary}\n\n🔗 {source_link}",
        "en": "📰 <b>{title}</b>\n{sep}\n{summary}\n\n🔗 {source_link}",
    },
    "prices": {
        "fa": "💵 <b>قیمت بازار ایران</b> | {reason}\n{sep}\n💲 تتر: <code>{usdt}</code> تومان {usdt_chg}\n🥇 طلای ۱۸ عیار: <code>{gold}</code> تومان/گرم {gold_chg}\nℹ️ {note}",
        "en": "💵 <b>Iran Market</b> | {reason}\n{sep}\n💲 USDT: <code>{usdt}</code> Toman {usdt_chg}\n🥇 Gold 18K: <code>{gold}</code> Toman/g {gold_chg}\nℹ️ {note}",
    },
}

WORDS = {
    "fa": {
        "buy": "خرید 📈", "sell": "فروش 📉",
        "res_sl": "❌ حد ضرر فعال شد", "res_tp1": "✅ هدف ۱ رسید — حد ضرر را روی ورود ببرید", "res_tp2": "🏆 هدف ۲ رسید",
        "res_be": "➖ با سود هدف ۱ بسته شد", "res_expired": "⌛️ سیگنال منقضی شد",
        "res_tp3": "🏆 هدف ۳ رسید — معامله بسته شد", "res_tp2b": "✅ هدف ۲ رسید", "model_a": "مدل A", "model_b": "مدل B",
        "ev_bos": "{emoji} شکست ساختار (BOS) {dir} — کندل {pos} {level}",
        "ev_choch": "{emoji} تغییر ساختار (CHoCH) {dir} — کندل {pos} {level} ⚠️",
        "ev_sweep": "🧲 جارو شدن نقدینگی {side} در {level} ➜ احتمال حرکت {move}",
        "up": "صعودی", "down": "نزولی", "above": "بالای", "below": "زیر", "lows": "کف‌ها", "highs": "سقف‌ها",
        "up_move": "صعودی 📈", "down_move": "نزولی 📉", "src": "منبع خبر", "resist": "🔺 مقاومت", "support": "🔻 حمایت",
        "pr_daily": "گزارش روزانه", "pr_manual": "درخواست دستی", "pr_periodic": "گزارش دوره‌ای", "pr_move": "حرکت شدید",
        "pr_note": "طلا تخمینی بر پایهٔ قیمت جهانی است", "r_unit": "R",
    },
    "en": {
        "buy": "LONG 📈", "sell": "SHORT 📉",
        "res_sl": "🛑 Stop loss hit", "res_tp1": "✅ TP1 hit — move stop to entry", "res_tp2": "🏆 TP2 hit",
        "res_be": "➖ Closed at breakeven after TP1", "res_expired": "⌛️ Signal expired",
        "res_tp3": "🏆 TP3 hit — trade closed", "res_tp2b": "✅ TP2 hit", "model_a": "Model A", "model_b": "Model B",
        "ev_bos": "{emoji} Break of Structure (BOS) {dir} — candle closed {pos} {level}",
        "ev_choch": "{emoji} Change of Character (CHoCH) {dir} — candle closed {pos} {level} ⚠️",
        "ev_sweep": "🧲 Liquidity sweep of {side} at {level} ➜ possible {move} move",
        "up": "bullish", "down": "bearish", "above": "above", "below": "below", "lows": "lows", "highs": "highs",
        "up_move": "bullish 📈", "down_move": "bearish 📉", "src": "Source", "resist": "🔺 Resistance", "support": "🔻 Support",
        "pr_daily": "Daily update", "pr_manual": "Manual request", "pr_periodic": "Periodic update", "pr_move": "Sharp move",
        "pr_note": "Gold is an estimate from the global price", "r_unit": "R",
    },
}
TF_EN = {"15m": "15M", "1H": "1H", "4H": "4H", "1D": "1D"}
TF_FA = {"15m": "۱۵ دقیقه", "1H": "۱ ساعته", "4H": "۴ ساعته", "1D": "روزانه"}


def lang(S, kind):
    return S.get("lang", {}).get(kind, "fa") if S.get("lang", {}).get(kind, "fa") in ("fa", "en") else "fa"


def template(S, kind):
    lg = lang(S, kind)
    custom = (S.get("templates", {}).get(kind, {}) or {}).get(lg, "")
    return custom.strip("\n") if custom and custom.strip() else TPL[kind][lg]


def word(S, key, lg):
    c = (S.get("words", {}).get(lg, {}) or {}).get(key, "")
    return c if c and c.strip() else WORDS[lg].get(key, key)


def fill(text, vals):
    """جایگزینی {نام}؛ خط‌هایی که مقدارشان خالی است حذف می‌شوند."""
    out = []
    for line in text.split("\n"):
        keys = re.findall(r"\{(\w+)\}", line)
        real = [k for k in keys if k != "sep"]
        if real and all(k in vals and vals[k] in ("", None) for k in real):     # همهٔ متغیرهای خط خالی است
            continue
        out.append(re.sub(r"\{(\w+)\}", lambda m: str(vals[m.group(1)]) if m.group(1) in vals else m.group(0), line).rstrip())
    txt = re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip("\n")
    for _ in range(3):                                                         # جداکنندهٔ پشت‌سرهم یا انتهایی
        txt = re.sub(r"(┄+)\n+(?=┄+)", "", txt)
        txt = re.sub(r"\n*┄+\s*$", "", txt)
    return txt


def render(S, kind, vals):
    """قالب را با زبان انتخاب‌شده می‌سازد و جهت متن (راست‌به‌چپ/چپ‌به‌راست) را درست می‌کند."""
    lg = lang(S, kind)
    vals = dict(vals, sep=SEP)
    mark = RLM if lg == "fa" else LRM
    return "\n".join((mark + l) if l.strip() else "" for l in fill(template(S, kind), vals).split("\n"))
