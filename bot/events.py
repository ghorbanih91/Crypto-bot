"""فید رویدادها برای اپ و سایت: data/events.json + docs/events.json + docs/img/*.jpg"""
import html as _h, json, re, time, uuid
from .util import ROOT, save, load, log

MAX = 300
DOCS = ROOT / "docs"


def clean(t):
    t = re.sub(r"<[^>]+>", "", t or "")
    return _h.unescape(t).replace("\u200f", "").strip()


DIRTY = [0.0]        # زمان آخرین رویداد جدیدی که هنوز به ریپو نرفته (برای همگام‌سازی فوری)


def add_event(etype, title, text, symbol=None, data=None, image=None):
    ev = load("events.json", [])
    eid = uuid.uuid4().hex[:10]
    rel = None
    if image:
        try:
            from PIL import Image
            (DOCS / "img").mkdir(parents=True, exist_ok=True)
            im = Image.open(image).convert("RGB")
            im.thumbnail((1000, 1000))
            im.save(DOCS / "img" / f"{eid}.jpg", "JPEG", quality=80)
            rel = f"img/{eid}.jpg"
        except Exception as e:
            log.warning("feed image: %s", e)
    d = data or {}
    e = dict(id=eid, ts=int(time.time()), type=etype, symbol=symbol, model=({"v3": "C", "v4": "D", "vg": "G"}.get(d.get("model"), d.get("model"))), status=d.get("status"),
             title=clean(title), text=clean(text), image=rel, data=d)
    ev = (ev + [e])[-MAX:]
    save("events.json", ev)
    DOCS.mkdir(exist_ok=True)
    (DOCS / "events.json").write_text(json.dumps(ev, ensure_ascii=False), "utf-8")
    DIRTY[0] = DIRTY[0] or time.time()
    keep = {x["image"].split("/")[-1] for x in ev if x.get("image")}
    for f in (DOCS / "img").glob("*.jpg") if (DOCS / "img").exists() else []:
        if f.name not in keep:
            f.unlink()
    return e
