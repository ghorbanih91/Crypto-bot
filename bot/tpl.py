"""قالب‌های پیام (فارسی/انگلیسی) و کلمات؛ همه از پنل قابل تغییرند."""
import re

KINDS = {"signal3": "سیگنال (مدل C و D — حد معلق)", "result": "نتیجهٔ سیگنال", "event": "رویداد چارت", "daily": "تحلیل روزانه", "news": "خبر", "prices": "قیمت‌ها"}
SEP = "┄┄┄┄┄┄┄┄┄┄┄┄"
RLM, LRM = "\u200f", "\u200e"

PLACEHOLDERS = {
    "signal3": "{emoji} {dir} {pair} {tf} {tf_fa} {score} {max} {zone_lo} {zone_hi} {sl} {targets} {rr} {reasons} {disclaimer} {time} {valid} {model} {sep}",
    "result": "{result} {pair} {coin} {tf} {tf_fa} {dir} {entry} {price} {r} {time} {touch} {model} {sep}",
    "event": "{pair} {coin} {tf} {tf_fa} {lines} {sep}",
    "daily": "{pair} {coin} {price} {chg} {arrow} {narrative} {levels} {sep}",
    "news": "{title} {summary} {source_link} {source} {sep}",
    "prices": "{reason} {usdt} {usdt_chg} {gold} {gold_chg} {note} {sep}",
}

TPL = {
    "signal3": {
        "fa": "{emoji} <b>سیگنال {dir} — حد معلق | #{pair}</b>  <i>{model}</i>\n⏱ تایم‌فریم: {tf_fa}   ⭐️ کیفیت: {score}/{max}\n🕒 {time}\n{sep}\n📍 محدودهٔ ورود: <code>{zone_lo}</code> ↔ <code>{zone_hi}</code>\n🛑 حد ضرر: <code>{sl}</code>\n{targets}\n⌛️ اعتبار: {valid}\n{sep}\n🧠 {reasons}\n\n{disclaimer}",
        "en": "<b>#{pair}  |  {tf}</b>  <i>{model}</i>\n{emoji} <b>{dir} — limit order</b>   ⭐️ Quality: {score}/{max}\n🕒 {time}\n{sep}\n📍 Entry zone: <code>{zone_lo}</code> ↔ <code>{zone_hi}</code>\n🛑 Stop loss: <code>{sl}</code>\n{targets}\n⌛️ Valid for: {valid}\n{sep}\n🧠 {reasons}\n\n{disclaimer}",
    },
    "result": {
        "fa": "{result}\n{sep}\n#{pair} · {tf_fa} · {dir}\n💰 قیمت: <code>{price}</code>\n📍 ورود: <code>{entry}</code>\n📊 نتیجه: {r}\n🕒 {time}\n🕐 زمان لمس قیمت: {touch}",
        "en": "<b>#{pair}  |  {tf}</b>\n{result}\nPrice: <code>{price}</code>\nEntry: <code>{entry}</code>\nResult: {r}\n🕒 {time}\n🕐 Price touched at: {touch}",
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
        "res_be": "✅ هدف {k} لمس شد؛ باقیِ پوزیشن با حد ضرر بسته شد (معامله موفق)", "res_time": "⏱ مدت معامله (۷ روز) تمام شد؛ هدف {k} لمس شده بود — معامله موفق بسته شد", "res_expired": "⌛️ سیگنال منقضی شد",
        "res_tp3": "🏆 همهٔ هدف‌ها رسید — معامله بسته شد", "res_tp2b": "✅ هدف ۲ رسید", "model_c": "مدل C", "model_d": "مدل D", "model_g": "مدل G (طلا)",
        "res_fill": "✅ قیمت به ناحیه رسید — ورود ۱ فعال شد", "res_missed": "⌛️ قیمت بدون ورود به ناحیه به هدف رسید — سفارش لیمیت را لغو کنید (ورودی فعال نشد، ضرری ثبت نشد)", "res_pexp": "⌛️ حد معلق منقضی شد — سفارش لیمیت را لغو کنید (ورود فعال نشد)",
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
        "res_be": "✅ TP{k} touched; the rest closed at stop (successful trade)", "res_time": "⏱ Trade time limit (7 days) reached; TP{k} had been touched — closed as successful", "res_expired": "⌛️ Signal expired",
        "res_tp3": "🏆 TP3 hit — trade closed", "res_tp2b": "✅ TP2 hit", "model_c": "Model C", "model_d": "Model D", "model_g": "Model G (Gold)",
        "res_fill": "✅ Price reached the zone — Entry 1 filled", "res_missed": "⌛️ Price reached the target without entering the zone — cancel the limit order (not filled, no loss)", "res_pexp": "⌛️ Pending order expired — cancel the limit order (not filled)",
        "ev_bos": "{emoji} Break of Structure (BOS) {dir} — candle closed {pos} {level}",
        "ev_choch": "{emoji} Change of Character (CHoCH) {dir} — candle closed {pos} {level} ⚠️",
        "ev_sweep": "🧲 Liquidity sweep of {side} at {level} ➜ possible {move} move",
        "up": "bullish", "down": "bearish", "above": "above", "below": "below", "lows": "lows", "highs": "highs",
        "up_move": "bullish 📈", "down_move": "bearish 📉", "src": "Source", "resist": "🔺 Resistance", "support": "🔻 Support",
        "pr_daily": "Daily update", "pr_manual": "Manual request", "pr_periodic": "Periodic update", "pr_move": "Sharp move",
        "pr_note": "Gold is an estimate from the global price", "r_unit": "R",
    },
}
TF_EN = {"5m": "5M", "15m": "15M", "1H": "1H", "4H": "4H", "1D": "1D"}
TF_FA = {"5m": "۵ دقیقه", "15m": "۱۵ دقیقه", "1H": "۱ ساعته", "4H": "۴ ساعته", "1D": "روزانه"}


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
    t = template(S, kind)
    if kind == "signal3":                              # اجزای قابل خاموش/روشن (امتیاز و مدل)
        t = re.sub(r"⭐️[^\n{]*\{score\}/\{max\}", "{quality}", t).replace("<i>{model}</i>", "{modeltag}")
    if kind == "signal3" and "{targets}" not in t:        # سه خط هدف قالب (حتی قالب‌های ذخیره‌شده) با فهرست کامل اهداف جایگزین می‌شود
        t = re.sub(r"[^\n]*\{tp1\}[^\n]*\n[^\n]*\{tp2\}[^\n]*\n[^\n]*\{tp3\}[^\n]*(\n|$)", "{targets}\n", t)
    return "\n".join((mark + l) if l.strip() else "" for l in fill(t, vals).split("\n"))
