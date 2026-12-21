"""python tools/hide_old.py <token files> -- make TechSeekho AI's old tech videos private (owner's decision, Dec 2026).

Acts ONLY on the channel named in CHANNEL (default "TechSeekho AI"); every other token is skipped. Videos
uploaded before BEFORE (default: now, run it before the first devotional upload) become private. Reversible:
tools/set_privacy.py <token> <id> public.
"""
import os
import sys
from datetime import datetime, timezone

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build

sys.stdout.reconfigure(encoding="utf-8")
CHANNEL = os.getenv("CHANNEL", "TechSeekho AI")
BEFORE = os.getenv("BEFORE") or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")  # uploaded before now
for token in sys.argv[1:]:
    creds = Credentials.from_authorized_user_file(token)
    if not creds.valid:
        creds.refresh(Request())
    yt = build("youtube", "v3", credentials=creds, cache_discovery=False)
    ch = yt.channels().list(part="snippet,contentDetails", mine=True).execute()["items"][0]
    if ch["snippet"]["title"] != CHANNEL:
        continue
    ids, page = [], None
    while True:
        res = yt.playlistItems().list(part="contentDetails", maxResults=50, pageToken=page,
                                      playlistId=ch["contentDetails"]["relatedPlaylists"]["uploads"]).execute()
        ids += [i["contentDetails"]["videoId"] for i in res["items"]]
        page = res.get("nextPageToken")
        if not page:
            break
    hidden = 0
    for k in range(0, len(ids), 50):
        for v in yt.videos().list(part="status,snippet", id=",".join(ids[k:k + 50])).execute()["items"]:
            st = v["status"]
            when = v["snippet"]["publishedAt"]  # upload time (also for scheduled videos)
            if when >= BEFORE or (st["privacyStatus"] == "private" and not st.get("publishAt")):
                continue
            body = {k2: st[k2] for k2 in ("embeddable", "license", "publicStatsViewable", "selfDeclaredMadeForKids") if k2 in st}
            body["privacyStatus"] = "private"  # also cancels a scheduled publish
            yt.videos().update(part="status", body={"id": v["id"], "status": body}).execute()
            hidden += 1
            print(f"private: {v['snippet']['title'][:70]}")
    print(f"{CHANNEL}: {hidden} videos made private")
