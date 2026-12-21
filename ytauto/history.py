"""Remembers past topics so the channel never repeats itself."""
import json
from datetime import datetime, timedelta, timezone

from . import config

HISTORY_FILE = config.DATA_DIR / "history.json"


def load():
    if HISTORY_FILE.exists():
        return json.loads(HISTORY_FILE.read_text(encoding="utf-8"))
    return []


def add(entry):
    items = load()
    items.append({"date": datetime.now().isoformat(timespec="minutes"), **entry})
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    HISTORY_FILE.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")


def recent_titles(n=60):
    return [f"{i['kind']}: {i['title']}" for i in load()[-n:]]


STOP = set("me mein main ka ki ke ko se hai hain ye yeh kya kyu kyun kyon kaise kab aur ya par pe toh to "
           "the a an of in is how why what shorts sach facts fact baad what if "
           "का की के को से है हैं में ये यह क्या क्यों कैसे और या पर तो हो जाए होगा अगर जो".split())


def _words(title):
    import re
    return {w for w in re.findall(r"[a-z0-9]+|[ऀ-ॿ]+", title.lower().replace("-", "")) if w not in STOP and len(w) > 1}


def _all_channels(n):
    """This channel's recent videos plus every other channel's: two of our channels posting the same story looks
    mass-produced (three channels made a "pillar in deep water" Short in Dec 2026)."""
    items = load()[-n:]
    for f in sorted(config.ROOT.joinpath("data").glob("**/history.json")):
        if f.resolve() != HISTORY_FILE.resolve():
            try:
                items += json.loads(f.read_text(encoding="utf-8"))[-n:]
            except (OSError, ValueError):
                pass
    return items


def similar_title(title, n=120):
    """The past title this one repeats (most key words shared), or None. The model sometimes ignores the list."""
    new = _words(title)
    for item in reversed(_all_channels(n)):
        old = _words(item["title"])
        if not (new and old):
            continue
        overlap = len(new & old) / len(new | old)
        # The same headline number with its unit ("52 ton", "230 db") is the same topic even if the rest is reworded.
        if overlap >= 0.45 or (_figures(title) & _figures(item["title"]) and overlap >= 0.25):
            return item["title"]
    return None


def _figures(title):
    import re
    t = title.lower().replace(",", "")
    same = {"cr": "crore", "l": "lakh", "lac": "lakh", "k": "hazar", "thousand": "hazar", "kms": "km", "mtr": "metre",
            "meter": "metre", "m": "metre", "sec": "second", "seconds": "second", "saal": "year", "years": "year",
            "ton": "tonne", "tons": "tonne"}  # "₹4000 Cr" and "₹4000 Crore" are the same figure
    return {f"{n} {same.get(u, u)}" for n, u in re.findall(r"(\d+(?:\.\d+)?)\s*([a-z]+)", t)
            if u not in STOP and not (n.isdigit() and int(n) <= 10)}


def recent_formats(kind, n=5):
    return [i.get("format") for i in load() if i["kind"] == kind][-n:]


IST = timezone(timedelta(hours=5, minutes=30))


def next_slot(min_lead_minutes=20):
    """Earliest publish slot (India time) at least min_lead_minutes away that no earlier video has taken.
    Returns an RFC 3339 UTC string for YouTube's publishAt, or None if no slots are configured."""
    if not config.PUBLISH_SLOTS:
        return None
    taken = {i["publish_at"] for i in load() if i.get("publish_at")}
    earliest = datetime.now(timezone.utc) + timedelta(minutes=min_lead_minutes)
    day = earliest.astimezone(IST).date()
    for d in range(30):
        for slot in sorted(config.PUBLISH_SLOTS):
            h, m = map(int, slot.split(":"))
            t = datetime(day.year, day.month, day.day, h, m, tzinfo=IST) + timedelta(days=d)
            iso = t.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            if t >= earliest and iso not in taken:
                return iso
    return None


def slot_due(ahead_hours):
    """True when the next free publish slot is within ahead_hours, i.e. a video should be made now."""
    slot = next_slot()
    if not slot:
        return False
    when = datetime.strptime(slot, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    return when - datetime.now(timezone.utc) <= timedelta(hours=ahead_hours)
