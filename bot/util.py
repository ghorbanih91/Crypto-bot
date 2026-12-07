import json, logging, os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
DATA.mkdir(exist_ok=True)
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
log = logging.getLogger("bot")

FEATURES = {
    "daily_analysis": "📊 تحلیل روزانه",
    "events": "🔔 رویدادهای چارت (BOS/CHoCH/FVG/نقدینگی)",
    "signals": "🎯 سیگنال معاملاتی",
    "news": "📰 اخبار مهم",
    "prices": "💵 قیمت تتر و طلا",
    "spot": "🪙 سیگنال اسپات",
}

DEFAULT_SETTINGS = {
    "features": {k: True for k in FEATURES} | {"app_feed": True},
    "routes": {k: ["all"] for k in FEATURES},
    "channels": {},
    "symbols": ["BTC-USDT", "ETH-USDT"],
    "params": {
        "min_score": 10,           # حداقل امتیاز سیگنال از 16
        "min_rr": 1.5,             # حداقل ریسک به ریوارد تا هدف ۲
        "daily_hour": 8,           # ساعت تحلیل روزانه (وقت تهران)
        "price_hour": 9,           # ساعت ارسال قیمت روزانه (وقت تهران)
        "price_move_pct": 1.0,     # حرکت شدید قیمت تتر/طلا (درصد)
        "price_every_hours": 0,    # 0 = فقط روزانه / حرکت شدید ؛ عدد > 0 = هر چند ساعت
        "gold_adjust_pct": 0.0,    # تنظیم اختلاف طلای جهانی با بازار ایران
        "news_min_importance": 5,  # حداقل اهمیت خبر از 10
        "news_max_per_run": 3,
        "require_htf_poi": 1,      # ۱ = سیگنال فقط داخل ناحیهٔ مهم تایم‌فریم بالا (FVG/OB/S/R ۴ساعته و روزانه)
        "v1_confirm": 1,           # ۱ = مدل A کندل تأیید (رد قیمت از ناحیه) بخواهد
        "auto_learn": 1,           # ۱ = یادگیری خودکار از استاپ‌ها و موفقیت‌ها (محدود و شفاف)
        "event_only_heavy": 1,     # ۱ = فقط رویدادهای نقدینگیِ مهم (جارو شدن EQH/EQL/سقف-کف رنج، CHoCH روزانه)
        "event_1h": 0,             # ۱ = رویدادهای ۱ساعته هم بیاید
        "move_be": 1,              # ۱ = بعد از TP1 حد ضرر به ورود می‌آید (BE)
        "b_poi_hard": 0,           # ۱ = مدل B هم ناحیهٔ مهم تایم‌فریم بالا را اجباری بخواهد
        "model_v4": 1,             # مدل D (شکست ساختار BOS و ریتست)
        "publish_v4": 1,
        "min_score_v4": 8,         # حداقل امتیاز مدل D (از ۱۲)
        "stats_active_only": 1,    # ۱ = آمار فقط مدل‌های فعال (C و D) را نشان بدهد
        "model_v3": 1,             # مدل C (محدودهٔ ورود لیمیت مطابق سیگنال نمونه)
        "publish_v3": 1,
        "min_score_v3": 6,         # حداقل امتیاز مدل C (از ۹)
        "publish_spot": 0,
        "spot_min_score": 6,       # حداقل امتیاز اسپات (از ۱۰)
        "spot_universe_top": 40,   # اسپات از N ارز برتر بایننس
        "model_v1": 0,             # مدل A (فعلی) روشن = ۱
        "model_v2": 0,             # مدل B (ICT/RTM/کلاسیک/پرایس‌اکشن؛ ۲ ورود و ۳ هدف)
        "publish_v1": 1,           # ۰ = فقط ثبت و آمار، بدون ارسال به کانال (تست بی‌صدا)
        "publish_v2": 1,
        "min_score_v2": 10,        # حداقل امتیاز مدل B (از ۱۶)
        "show_reasons": 1,         # ۱ = نمایش دلایل سیگنال ، ۰ = حذف
        "news_images": 1,          # ۱ = تصویر خود خبر (اگر منبع داشته باشد)
        "send_gap_sec": 8,         # فاصلهٔ ارسال پیام‌ها (ثانیه)
        "scan_every_sec": 30,      # هر چند ثانیه بازار بررسی شود
        "signal_universe_top": 30, # سیگنال از N ارز برتر بایننس (۰ = فقط ارزهای ثبت‌شده)
        "v3_cancel_tp": 1,         # مدل C: اگر قیمت بدون پر شدن ورود به این هدف برسد، حد معلق لغو می‌شود (۱ = هدف ۱ ، ۲ = هدف ۲)
        "v3_min_fill": 0.5,        # مدل C: حداقل احتمال تقریبی پر شدن ورود قبل از رسیدن قیمت به هدف ۱ (۰ = خاموش، ۰.۵ پیش‌فرض)
        "cooldown_miss_h": 4,      # وقفه (ساعت) بعد از «لغو/منقضی شدن» حد معلق روی همان ارز و جهت (۰ = خاموش)
        "cooldown_sl_h": 3,        # وقفه (ساعت) بعد از حد ضرر روی همان ارز و جهت (۰ = خاموش)
        "auto_threshold": 1,       # ۱ = یادگیری اجازه دارد آستانهٔ امتیاز هر مدل را تا +۲ بالا ببرد (و دوباره پایین بیاورد)
        "learn_segments": 1,       # ۱ = یادگیری از عملکرد هر ارز و هر «مدل|تایم‌فریم|جهت»
        "learn_shadow": 1,         # ۱ = سیگنال‌های ردشده توسط یادگیری بی‌صدا ردیابی شوند تا یادگیری بتواند اشتباهش را اصلاح کند
        "risk_pct": 1.0,           # ریسک هر معامله (٪ سرمایه) برای نمایش بازده حساب در آمار
    },
    "texts": {
        "watermark": "",           # متن واترمارک روی تصاویر (ترجیحاً انگلیسی)
        "disclaimer": "⚠️ توصیهٔ مالی نیست؛ ریسک هر معامله حداکثر ۱٪ سرمایه.",
        "disclaimer_en": "⚠️ Not financial advice. Risk max 1% per trade.",
        "footer": "",              # امضای پایین همهٔ پیام‌ها (مثلاً @channel)
        "tag_signals": "", "tag_events": "", "tag_daily_analysis": "", "tag_news": "", "tag_prices": "", "tag_spot": "",
    },
    "lang": {"signal": "fa", "signal2": "fa", "signal3": "fa", "spot": "fa", "result": "fa", "event": "fa", "daily": "fa", "news": "fa", "prices": "fa"},
    "templates": {},           # قالب‌های سفارشی: {نوع: {fa: متن, en: متن}}
    "words": {"fa": {}, "en": {}},
    "score_max": 16,
    "schema": 7,
}

TEXT_KEYS = {
    "disclaimer_en": "هشدار ریسک (انگلیسی)",
    "watermark": "واترمارک تصاویر", "disclaimer": "هشدار ریسک سیگنال‌ها", "footer": "امضای پایین پیام‌ها",
    "tag_signals": "هشتگ سیگنال‌ها", "tag_events": "هشتگ رویدادها", "tag_daily_analysis": "هشتگ تحلیل روزانه",
    "tag_news": "هشتگ اخبار", "tag_prices": "هشتگ قیمت‌ها", "tag_spot": "هشتگ اسپات",
}


def load(name, default):
    p = DATA / name
    if p.exists():
        try:
            return json.loads(p.read_text("utf-8"))
        except Exception as e:  # noqa
            log.warning("bad json %s: %s", name, e)
    return default


def save(name, obj):
    p = DATA / name
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=1), "utf-8")
    os.replace(tmp, p)


def merge_defaults(s):
    out = json.loads(json.dumps(DEFAULT_SETTINGS))
    for k, v in s.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k].update(v)
        else:
            out[k] = v
    return out


def load_settings():
    return merge_defaults(load("settings.json", {}))


def fmt(x):
    x = float(x)
    if abs(x) >= 1000:
        return f"{x:,.1f}"
    if abs(x) >= 1:
        return f"{x:,.2f}"
    return f"{x:.5f}"


def fmt(x):
    """عدد دقیق (برای سیگنال)."""
    x = float(x)
    if abs(x) >= 1000:
        return f"{x:,.1f}"
    if abs(x) >= 1:
        return f"{x:,.2f}"
    return f"{x:.5f}"


def rnd(x):
    """عدد رند و خوانا (برای تحلیل‌ها): ۶۱٬۲۳۴ ← 61,200"""
    x = float(x)
    a = abs(x)
    if a >= 10000:
        return f"{round(x, -2):,.0f}"
    if a >= 1000:
        return f"{round(x, -1):,.0f}"
    if a >= 100:
        return f"{x:,.0f}"
    if a >= 10:
        return f"{x:,.1f}"
    if a >= 1:
        return f"{x:,.2f}"
    return f"{x:.4f}"


def fmt(x):  # noqa: F811  (نسخهٔ نهایی: رقم اعشار متناسب با اندازهٔ قیمت)
    x = float(x)
    a = abs(x)
    d = 1 if a >= 1000 else 2 if a >= 100 else 3 if a >= 10 else 4 if a >= 1 else 5 if a >= 0.1 else 6
    return f"{x:,.{d}f}"


import math as _m


def _dec(a, sig=4):
    """تعداد اعشار برای نمایش sig رقم معنادار (مثلاً PEPE: 0.000003345)."""
    if a >= 1000: return 1
    if a >= 100: return 2
    if a >= 10: return 3
    if a >= 1: return 4
    return min(12, max(5, sig - 1 - int(_m.floor(_m.log10(a)))))


def fmt(x):  # noqa: F811  نسخهٔ نهایی
    x = float(x)
    a = abs(x)
    return f"{x:,.{_dec(a) if a else 2}f}"


def rnd(x):  # noqa: F811  نسخهٔ نهایی
    x = float(x)
    a = abs(x)
    if a >= 10000: return f"{round(x, -2):,.0f}"
    if a >= 1000: return f"{round(x, -1):,.0f}"
    if a >= 100: return f"{x:,.0f}"
    if a >= 10: return f"{x:,.1f}"
    if a >= 1: return f"{x:,.2f}"
    return f"{x:.{max(4, 3 - int(_m.floor(_m.log10(a))) if a else 4)}f}"
