"""python tools/playlist.py [token files]  --  put every existing Short into its channel's "Saare Shorts" playlist.

New uploads are added by ytauto/upload.py; this backfills the older ones once (50 API units per video,
skipping videos already in the playlist). Needs the youtube.force-ssl permission in the token.
"""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build

from ytauto.upload import add_to_series, series_playlist

sys.stdout.reconfigure(encoding="utf-8")

for token in sys.argv[1:]:
    creds = Credentials.from_authorized_user_file(token)
    if not creds.valid:
        creds.refresh(Request())
    yt = build("youtube", "v3", credentials=creds, cache_discovery=False)
    ch = yt.channels().list(part="snippet,contentDetails", mine=True).execute()["items"][0]
    name = ch["snippet"]["title"]
    try:
        pid = series_playlist(yt, name)
        have = {i["snippet"]["resourceId"]["videoId"] for i in yt.playlistItems().list(
            part="snippet", playlistId=pid, maxResults=50).execute().get("items", [])}
        ids = [i["contentDetails"]["videoId"] for i in yt.playlistItems().list(
            part="contentDetails", playlistId=ch["contentDetails"]["relatedPlaylists"]["uploads"],
            maxResults=50).execute()["items"]]
        vids = yt.videos().list(part="contentDetails,status", id=",".join(ids)).execute()["items"]
        added = 0
        for v in reversed(vids):  # oldest first, so the playlist reads in posting order
            m = re.match(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", v["contentDetails"]["duration"])
            short = m and int(m[1] or 0) * 3600 + int(m[2] or 0) * 60 + int(m[3] or 0) <= 180
            if short and v["id"] not in have and v["status"]["privacyStatus"] in ("public", "private"):
                add_to_series(yt, name, v["id"], pid)
                added += 1
        print(f"{name}: playlist {pid}, added {added} Shorts")
    except Exception as e:
        print(f"{name}: failed ({getattr(e, 'reason', '') or str(e)[-200:]})")
