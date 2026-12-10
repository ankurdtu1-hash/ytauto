"""python tools/research.py token.json  --  what the most-viewed Shorts in this channel's niche look like.

Read-only (YouTube Data API). For CHANNEL_PROFILE: top Hindi/Indian Shorts of the last 60 days for niche
searches, their length and engagement, the channels behind them (subscribers, posting pace, typical views),
and a contact sheet of their cover frames so the visual style can be studied. Ideas only, never copies.
Writes research/<profile>.txt and research/<profile>.jpg.
"""
import io
import os
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from ytauto import config  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8")
EXTRA = {  # broader searches than the weekly review's seeds
    "main": ["machine kaise kaam karti hai", "engineering facts hindi", "technology shorts hindi"],
    "trending": ["cricket shorts hindi", "bollywood shorts", "viral news shorts hindi"],
    "cricket": ["cricket shorts", "dhoni shorts", "virat kohli shorts", "cricket record"],
    "animals": ["animal shorts hindi", "wildlife shorts", "janwar video"],
    "places": ["amazing facts shorts", "rochak tathya", "ajab gajab"],
    "money": ["business shorts hindi", "brand story", "paisa shorts"],
}


def seconds(iso):
    m = re.match(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", iso or "")
    h, mi, s = (int(x or 0) for x in m.groups()) if m else (0, 0, 0)
    return h * 3600 + mi * 60 + s


def main(token):
    creds = Credentials.from_authorized_user_file(token)
    if not creds.valid:
        creds.refresh(Request())
    yt = build("youtube", "v3", credentials=creds, cache_discovery=False)
    profile = config.PROFILE
    queries = config.PROFILES[profile].get("seeds", [])[:3] + EXTRA.get(profile, [])
    since = (datetime.now(timezone.utc) - timedelta(days=60)).strftime("%Y-%m-%dT%H:%M:%SZ")
    ids = []
    for q in queries:
        try:  # 100 units per search
            res = yt.search().list(part="id", q=q, type="video", videoDuration="short", order="viewCount",
                                   publishedAfter=since, regionCode="IN", relevanceLanguage="hi", maxResults=25).execute()
            ids += [i["id"]["videoId"] for i in res.get("items", []) if i["id"]["videoId"] not in ids]
        except Exception as e:
            print(f"search '{q}' failed: {str(e)[:120]}")
    vids = []
    for k in range(0, len(ids), 50):
        vids += yt.videos().list(part="snippet,statistics,contentDetails", id=",".join(ids[k:k + 50])).execute()["items"]
    vids = [v for v in vids if seconds(v["contentDetails"]["duration"]) <= 180]
    vids.sort(key=lambda v: -int(v["statistics"].get("viewCount", 0)))
    top = vids[:30]

    chan_ids = list(dict.fromkeys(v["snippet"]["channelId"] for v in top))[:15]
    chans = {c["id"]: c for c in yt.channels().list(part="snippet,statistics,contentDetails",
                                                     id=",".join(chan_ids)).execute()["items"]}
    lines = [f"# {config.CHANNEL_NAME}: top Shorts of the last 60 days for {queries}\n"]
    for n, v in enumerate(top, 1):
        s, sn = v["statistics"], v["snippet"]
        views = int(s.get("viewCount", 0))
        lines.append(f"{n:2}. {views:>11,} views  {seconds(v['contentDetails']['duration']):3}s  "
                     f"likes {int(s.get('likeCount', 0)):>8,}  cmts {int(s.get('commentCount', 0)):>6,}  "
                     f"[{sn['channelTitle']}] {sn['title'][:90]}  ({sn['publishedAt'][:10]})")
        tags = ", ".join((sn.get("tags") or [])[:8])
        desc = " ".join(sn.get("description", "").split())[:160]
        lines.append(f"      desc: {desc}\n      tags: {tags}")

    lines.append("\n# Channels behind them (subs, total videos, age, uploads in the last 14 days, median views of last 20)")
    for cid in chan_ids:
        c = chans.get(cid)
        if not c:
            continue
        st = c["statistics"]
        try:
            items = yt.playlistItems().list(part="contentDetails", maxResults=20,
                                            playlistId=c["contentDetails"]["relatedPlaylists"]["uploads"]).execute()["items"]
            recent = [i["contentDetails"].get("videoPublishedAt", "") for i in items]
            last14 = sum(1 for t in recent if t and t >= (datetime.now(timezone.utc) - timedelta(days=14)).isoformat()[:19])
            vs = yt.videos().list(part="statistics,contentDetails",
                                  id=",".join(i["contentDetails"]["videoId"] for i in items)).execute()["items"]
            views = sorted(int(x["statistics"].get("viewCount", 0)) for x in vs)
            median = views[len(views) // 2] if views else 0
            shorts = sum(1 for x in vs if seconds(x["contentDetails"]["duration"]) <= 180)
        except Exception:
            last14 = median = shorts = "?"
        lines.append(f"- {c['snippet']['title']}: {int(st.get('subscriberCount', 0)):,} subs, {st.get('videoCount')} videos, "
                     f"since {c['snippet']['publishedAt'][:10]}, {last14} uploads in 14 days, "
                     f"{shorts}/20 recent are Shorts, median {median:,} views")

    out = Path("research")
    out.mkdir(exist_ok=True)
    (out / f"{profile}.txt").write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))

    # Contact sheet of the top 15 cover frames (YouTube's auto thumbnail of a Short is a frame from it).
    sheet = Image.new("RGB", (5 * 216, 3 * 400), "black")
    for n, v in enumerate(top[:15]):
        try:
            url = v["snippet"]["thumbnails"].get("high", v["snippet"]["thumbnails"]["default"])["url"]
            img = Image.open(io.BytesIO(requests.get(url, timeout=15).content)).convert("RGB")
            w, h = img.size  # 4:3 frame with the 9:16 Short in the middle
            img = img.crop((int(w / 2 - h * 9 / 32), 0, int(w / 2 + h * 9 / 32), h)).resize((216, 384))
            sheet.paste(img, ((n % 5) * 216, (n // 5) * 400))
            ImageDraw.Draw(sheet).text(((n % 5) * 216 + 4, (n // 5) * 400 + 384),
                                       f"#{n + 1} {int(v['statistics'].get('viewCount', 0)) // 1000}k", fill="yellow")
        except Exception as e:
            print(f"thumbnail {n + 1} failed: {e}")
    sheet.save(out / f"{profile}.jpg", quality=85)


if __name__ == "__main__":
    main(sys.argv[1])
