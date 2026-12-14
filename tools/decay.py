"""python tools/decay.py [token files]  --  does a new Short take views away from the previous ones?

Read-only (YouTube Analytics API). Per channel: daily views of each recent Short (rows = videos by publish
date, columns = days, '|' marks the day it went live) and the channel's daily views by traffic source.
If a new post "steals" the feed, the previous Short's views should drop on the next one's publish day more
than they drop on days with no new post.
"""
import sys
from datetime import datetime, timedelta, timezone

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build

sys.stdout.reconfigure(encoding="utf-8")
DAYS = 21

for token in sys.argv[1:]:
    creds = Credentials.from_authorized_user_file(token)
    if not creds.valid:
        creds.refresh(Request())
    yt = build("youtube", "v3", credentials=creds, cache_discovery=False)
    ya = build("youtubeAnalytics", "v2", credentials=creds, cache_discovery=False)
    ch = yt.channels().list(part="snippet,contentDetails", mine=True).execute()["items"][0]
    print(f"\n=== {ch['snippet']['title']}")
    ids = [i["contentDetails"]["videoId"] for i in yt.playlistItems().list(
        part="contentDetails", playlistId=ch["contentDetails"]["relatedPlaylists"]["uploads"], maxResults=50).execute()["items"]]
    vids = yt.videos().list(part="snippet,status", id=",".join(ids)).execute()["items"]
    end = datetime.now(timezone.utc).date() - timedelta(days=1)
    start = end - timedelta(days=DAYS - 1)
    days = [start + timedelta(days=d) for d in range(DAYS)]
    live = []
    for v in vids:
        when = (v["status"].get("publishAt") or v["snippet"]["publishedAt"])[:10]
        if v["status"]["privacyStatus"] == "public" and str(start - timedelta(days=3)) <= when <= str(end):
            live.append((when, v["id"], v["snippet"]["title"]))
    live.sort()
    print("daily views per Short (UTC days " + f"{days[0]:%d %b} .. {days[-1]:%d %b}" + "; '|' = publish day)")
    print(" " * 34 + "".join(f"{d:%d}".rjust(6) for d in days))
    for when, vid, title in live:
        try:
            rows = ya.reports().query(ids="channel==MINE", startDate=str(start), endDate=str(end), metrics="views",
                                      dimensions="day", filters=f"video=={vid}").execute().get("rows", [])
        except Exception as e:
            print(f"  {title[:30]}: {str(e)[-120:]}")
            continue
        per = dict(rows)
        cells = "".join(((("|" if str(d) == when else " ") + str(per.get(str(d), "")))).rjust(6) for d in days)
        print(f"{when[5:]} {title[:28]:28}{cells}")
    try:
        res = ya.reports().query(ids="channel==MINE", startDate=str(start), endDate=str(end), metrics="views",
                                 dimensions="day,insightTrafficSourceType").execute().get("rows", [])
        src = {}
        for day, s, n in res:
            src.setdefault(s, {})[day] = n
        print("channel daily views by traffic source:")
        for s, per in sorted(src.items(), key=lambda kv: -sum(kv[1].values())):
            print(f"  {s[:30]:30}  " + "".join(str(per.get(str(d), "")).rjust(6) for d in days))
    except Exception as e:
        print(f"  traffic sources unavailable: {str(e)[-150:]}")
