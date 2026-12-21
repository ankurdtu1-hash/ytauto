"""python tools/inspect_video.py <token file> <video id> [...]  --  read-only look at any public video and its channel.

For learning from other creators: stats, title, description, tags, length, and the channel's most-viewed uploads.
"""
import sys

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build

sys.stdout.reconfigure(encoding="utf-8")
creds = Credentials.from_authorized_user_file(sys.argv[1])
if not creds.valid:
    creds.refresh(Request())
yt = build("youtube", "v3", credentials=creds, cache_discovery=False)
# "@handle" = a whole channel: study its 2 most-viewed videos and its latest one.
args = []
for a in sys.argv[2:]:
    if not a.startswith("@"):
        args.append(a)
        continue
    ch = yt.channels().list(part="id,snippet", forHandle=a).execute().get("items", [])
    if not ch:
        print(f"channel {a} not found")
        continue
    cid = ch[0]["id"]
    print(f"CHANNEL {a}: {ch[0]['snippet']['title']}\n{ch[0]['snippet'].get('description', '')[:600]}\n")
    top = yt.search().list(part="id", channelId=cid, order="viewCount", type="video", maxResults=2).execute()
    new = yt.search().list(part="id", channelId=cid, order="date", type="video", maxResults=1).execute()
    args += [i["id"]["videoId"] for i in top.get("items", []) + new.get("items", [])]
sys.argv[2:] = list(dict.fromkeys(args))
for vid in sys.argv[2:]:
    v = yt.videos().list(part="snippet,statistics,contentDetails", id=vid).execute()["items"][0]
    sn, st = v["snippet"], v["statistics"]
    ch = yt.channels().list(part="snippet,statistics", id=sn["channelId"]).execute()["items"][0]
    cs = ch["statistics"]
    print(f"VIDEO {vid}\n title: {sn['title']}\n channel: {sn['channelTitle']} ({cs.get('subscriberCount')} subs, "
          f"{cs.get('videoCount')} videos, {cs.get('viewCount')} views)\n published: {sn['publishedAt']}  "
          f"length: {v['contentDetails']['duration']}\n views: {st.get('viewCount')}  likes: {st.get('likeCount')}  "
          f"comments: {st.get('commentCount')}\n language: {sn.get('defaultAudioLanguage')}  category: {sn.get('categoryId')}\n"
          f" tags: {', '.join(sn.get('tags', []))}\n description:\n{sn.get('description', '')}\n")
    top = yt.search().list(part="snippet", channelId=sn["channelId"], order="viewCount", type="video", maxResults=15).execute()
    ids = [i["id"]["videoId"] for i in top.get("items", [])]
    rows = yt.videos().list(part="snippet,statistics,contentDetails", id=",".join(ids)).execute().get("items", []) if ids else []
    print(" channel's most viewed:")
    for r in rows:
        print(f"  {int(r['statistics'].get('viewCount', 0)):>10,}  {r['contentDetails']['duration']:>8}  "
              f"{r['snippet']['publishedAt'][:10]}  {r['snippet']['title'][:90]}")
    recent = yt.search().list(part="snippet", channelId=sn["channelId"], order="date", type="video", maxResults=10).execute()
    print(" channel's latest:")
    for i in recent.get("items", []):
        print(f"  {i['snippet']['publishedAt'][:16]}  {i['snippet']['title'][:90]}")
    print()

# Gemini can watch a public YouTube video: a summary of what it teaches (free tier; ideas only, never copies).
import os  # noqa: E402
import requests  # noqa: E402

KEY = os.getenv("GEMINI_API_KEY", "").strip()
ASK = """Watch this video fully. Report, in English, detailed and concrete:
1. What the video is about and who is speaking (channel type).
2. Every growth tip or strategy it gives (numbered), with any numbers, examples, tools and settings it mentions.
3. What it says about YouTube Shorts specifically: hooks, length, retention, posting, titles, thumbnails, SEO,
   algorithm, monetization, faceless/AI channels.
4. Anything it warns against.
Do not invent anything that is not in the video."""
for vid in sys.argv[2:] if KEY else []:
    for model in ("gemini-3.5-flash", "gemini-flash-latest", "gemini-3.1-flash-lite"):
        try:
            r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                              headers={"x-goog-api-key": KEY}, timeout=600,
                              json={"contents": [{"parts": [{"file_data": {"file_uri": f"https://www.youtube.com/watch?v={vid}"}},
                                                            {"text": ASK}]}]})
            if r.status_code != 200:
                print(f"gemini {model}: HTTP {r.status_code} {r.text[:200]}")
                continue
            parts = r.json()["candidates"][0]["content"]["parts"]
            print(f"=== WHAT THE VIDEO {vid} SAYS (Gemini {model}) ===\n"
                  + "".join(p.get("text", "") for p in parts if not p.get("thought")))
            break
        except Exception as e:
            print(f"gemini {model}: {str(e)[:200]}")
