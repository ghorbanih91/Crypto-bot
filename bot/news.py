"""اخبار مهم: RSS → فیلتر کلیدواژه → (اختیاری) ترجمه و امتیازدهی با Claude."""
import hashlib, json, os, re, time
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
import requests
from .util import log
from . import llm as _llm

FEEDS = [
    "https://cointelegraph.com/rss",
    "https://www.coindesk.com/arc/outputfeeds/rss/",
    "https://decrypt.co/feed",
    "https://bitcoinmagazine.com/.rss/full/",
    "https://cryptoslate.com/feed/",
    "https://www.theblock.co/rss.xml",
]
KW = {"etf": 3, "sec ": 3, "fed": 3, "fomc": 3, "rate cut": 3, "rate hike": 3, "cpi": 3, "inflation": 2, "hack": 3,
      "exploit": 3, "bankrupt": 3, "ban": 2, "approve": 2, "lawsuit": 2, "liquidat": 2, "record": 2, "crash": 3,
      "surge": 2, "plunge": 3, "halving": 3, "tariff": 2, "trump": 2, "blackrock": 3, "binance": 2, "tether": 2,
      "stablecoin": 2, "treasury": 2, "reserve": 2, "bitcoin": 1, "ethereum": 1, "whale": 1, "regulat": 2}
MODEL = os.environ.get("ANTHROPIC_MODEL", "claude-haiku-5-5")
KEY = os.environ.get("ANTHROPIC_API_KEY", "")


def _img_of(it, raw):
    for tag in it.iter():
        t = tag.tag.lower()
        u = tag.get("url")
        if u and ((t.endswith("content") and "video" not in tag.get("medium", "") and "image" in (tag.get("medium", "") + tag.get("type", "image")))
                  or t.endswith("thumbnail") or (t == "enclosure" and "image" in tag.get("type", ""))):
            return u
    m = re.search(r'<img[^>]+src=["\']([^"\']+)["\']', raw)
    return m.group(1) if m else None


def download_image(url, path, watermark=""):
    """تصویر خبر را می‌گیرد، کوچک می‌کند و واترمارک می‌زند؛ در خطا None."""
    try:
        from io import BytesIO
        from PIL import Image, ImageDraw, ImageFont
        r = requests.get(url, timeout=20, headers={"User-Agent": "Mozilla/5.0"})
        if not r.ok or len(r.content) > 8_000_000:
            return None
        im = Image.open(BytesIO(r.content)).convert("RGB")
        if im.width < 300 or im.height < 160:
            return None
        im.thumbnail((1100, 1100))
        if watermark and watermark.isascii():
            d = ImageDraw.Draw(im, "RGBA")
            try:
                f = ImageFont.load_default(size=max(14, im.width // 40))
            except Exception:
                f = ImageFont.load_default()
            w = d.textlength(watermark, font=f)
            d.text((im.width - w - 12, im.height - 12 - max(14, im.width // 40)), watermark, font=f, fill=(255, 255, 255, 170))
        out = str(path).rsplit(".", 1)[0] + ".jpg"
        im.save(out, "JPEG", quality=85)
        return out
    except Exception as e:
        log.warning("news image: %s", e)
        return None


def fetch():
    out = []
    for u in FEEDS:
        try:
            root = ET.fromstring(requests.get(u, timeout=20, headers={"User-Agent": "Mozilla/5.0"}).content)
            for it in root.iter("item"):
                title = (it.findtext("title") or "").strip()
                link = (it.findtext("link") or "").strip()
                desc = re.sub("<[^>]+>", "", it.findtext("description") or "")[:400]
                try:
                    ts = parsedate_to_datetime(it.findtext("pubDate")).timestamp()
                except Exception:
                    ts = time.time()
                raw = (it.findtext("description") or "") + (it.findtext("{http://purl.org/rss/1.0/modules/content/}encoded") or "")
                out.append(dict(id=hashlib.md5(link.encode()).hexdigest()[:12], title=title, link=link, desc=desc, ts=ts, img=_img_of(it, raw)))
        except Exception as e:
            log.warning("feed %s: %s", u, e)
    return out


def kw_score(it):
    t = (it["title"] + " ").lower()
    return sum(w for k, w in KW.items() if k in t)


GEM_KEY = os.environ.get("GEMINI_API_KEY", "")
GEM_MODEL = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")


def _prompt(it):
    return ("You are a crypto news editor. For the news below return ONLY JSON: "
            '{"importance":1-10 (market-moving for BTC/ETH traders),"title_fa":"Persian headline","summary_fa":"1-2 sentence Persian summary"}\n\n'
            f"Title: {it['title']}\nText: {it['desc']}")


def _json(txt):
    return json.loads(re.search(r"\{.*\}", txt, re.S).group(0))


PROMPT = ("You are an expert Persian crypto-news editor. For the news below return ONLY compact JSON with keys: "
          '"importance" (integer 1-10: how market-moving for BTC/ETH traders), "title_fa", "summary_fa".\n'
          "Rules for Persian text: natural, formal news Persian (not word-by-word). Keep tickers, company, person and product names in Latin "
          "(BTC, ETH, SEC, ETF, Binance, BlackRock...). Use the standard Persian forms: استیبل‌کوین, بلاک‌چین, صرافی, نهنگ, نقدینگی. "
          "Never change numbers, percentages, dates or prices. Do not add facts that are not in the text. "
          "title_fa: one clear headline (max 14 words). summary_fa: at most 2 short sentences (max 45 words), only what the text says.\n\n")


def _parse(txt):
    return json.loads(re.search(r"\{.*\}", txt, re.S).group(0))


def llm(it):
    """ترجمه + اهمیت ۱ تا ۱۰ با Gemini/Claude؛ در خطا None (علت در llm.LAST_ERR)."""
    txt = _llm.ask(PROMPT + f"Title: {it['title']}\nText: {it['desc']}", json_mode=True)
    if not txt:
        return None
    try:
        return _parse(txt)
    except Exception as e:
        _llm.LAST_ERR[0] = f"json parse: {e}"
        return None


GLOSS = {"استیبل کوین": "استیبل‌کوین", "بلاک چین": "بلاک‌چین", "بیت کوین": "بیت‌کوین", "اتریوم": "اتریوم", "رمزنگاری": "ارز دیجیتال",
         "ارزهای رمزنگاری": "ارزهای دیجیتال", "ارز رمزپایه": "ارز دیجیتال", "ارزهای رمزپایه": "ارزهای دیجیتال", "کریپتو": "ارز دیجیتال",
         "دارایی های دیجیتال": "دارایی‌های دیجیتال", "نهنگ ها": "نهنگ‌ها", "سرمایه گذاران": "سرمایه‌گذاران", "سرمایه گذاری": "سرمایه‌گذاری"}


def _clean_fa(t):
    for a, b in GLOSS.items():
        t = t.replace(a, b)
    return t


STOP = set("the a an of to in on for and or with as at by from is are was were be been will would can could after amid over into than that this "
           "its their his her new says say said why how what who when about more less up down out off not has have had".split())


def _stem(x):
    for suf in ("ing", "ed", "es", "s", "e"):
        if len(x) > 4 and x.endswith(suf):
            return x[: -len(suf)]
    return x


def norm_tokens(title):
    w = re.findall(r"[a-z0-9]+", title.lower())
    return sorted({_stem(x) for x in w if len(x) >= 3 and x not in STOP})


def is_dup(tokens, titles):
    """خبر مشابه (همان ماجرا از منبع دیگر) را تشخیص می‌دهد."""
    a = set(tokens)
    if len(a) < 3:
        return False
    for t in titles:
        b = set(t)
        inter = len(a & b)
        j, ov = inter / len(a | b), inter / min(len(a), len(b))
        if (inter >= 3 and (j >= 0.5 or ov >= 0.7)) or (inter >= 4 and (j >= 0.4 or ov >= 0.6)):
            return True
    return False


def gtx(t):
    """ترجمهٔ رایگان پشتیبان (بدون کلید) وقتی هوش مصنوعی در دسترس نیست."""
    if not t:
        return ""
    try:
        r = requests.get("https://translate.googleapis.com/translate_a/single", timeout=20,
                         params={"client": "gtx", "sl": "en", "tl": "fa", "dt": "t", "q": t[:800]})
        return _clean_fa("".join(x[0] for x in r.json()[0] if x and x[0]).strip())
    except Exception as e:
        _llm.LAST_ERR[0] = f"gtx: {e}"
        return ""


def pick(seen, min_importance=5, max_n=3, stats=None, titles=None):
    """خبرهای مهم جدید را برمی‌گرداند (با فیلد fa). stats برای عیب‌یابی پر می‌شود."""
    st = stats if stats is not None else {}
    allit = fetch()
    items = [i for i in allit if i["id"] not in seen and time.time() - i["ts"] < 10 * 3600]
    titles = titles if titles is not None else []
    st.update(fetched=len(allit), fresh=len(items), kw=0, llm_ok=0, llm_fail=0, low=0, sent=0, dup=0)
    items.sort(key=lambda i: -kw_score(i))
    res = []
    for it in items:
        s = kw_score(it)
        if s < 2:
            continue
        tk = norm_tokens(it["title"])
        if is_dup(tk, titles):                      # همان خبر از منبع دیگر
            seen.append(it["id"]); st["dup"] += 1
            continue
        st["kw"] += 1
        info = llm(it)
        if info is not None:
            st["llm_ok"] += 1
            if int(info.get("importance", 0)) < min_importance:
                seen.append(it["id"]); st["low"] += 1; continue
            it["fa"] = info
        else:
            st["llm_fail"] += 1
            if s < 4:  # بدون هوش مصنوعی فیلتر سخت‌تر
                continue
            t_fa = gtx(it["title"])
            if t_fa:
                it["fa"] = dict(title_fa=t_fa, summary_fa=gtx(it["desc"][:300]), importance=0)
                st["gtx"] = st.get("gtx", 0) + 1
        res.append(it); seen.append(it["id"]); titles.append(tk)
        if len(res) >= max_n:
            break
    st["sent"] = len(res); st["err"] = _llm.LAST_ERR[0]
    return res
