"""Upload to YouTube with the Data API v3 using the saved OAuth token."""
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

import logging

from . import config

log = logging.getLogger("ytauto")

SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.readonly",
]


def _youtube():
    creds = Credentials.from_authorized_user_file(str(config.TOKEN_FILE))  # every scope the login granted
    if not creds.valid:
        creds.refresh(Request())
        config.TOKEN_FILE.write_text(creds.to_json(), encoding="utf-8")
    return build("youtube", "v3", credentials=creds, cache_discovery=False)


SERIES = {"short": ("Saare Shorts", "ke saare Shorts, ek jagah."),
          "jaap": ("Mantra Jaap 108 Baar", ": har din ke devta ka mantra jaap, ek jagah.")}


def series_playlist(youtube, channel_title, kind="short"):
    """Id of the channel's public playlist for this kind of video, created on first use (50 API units once)."""
    series, blurb = SERIES[kind]
    name = f"{channel_title} | {series}"
    for p in youtube.playlists().list(part="snippet", mine=True, maxResults=50).execute().get("items", []):
        if p["snippet"]["title"] == name:
            return p["id"]
    body = {"snippet": {"title": name, "description": f"{channel_title} {blurb}",
                        "defaultLanguage": "hi"},
            "status": {"privacyStatus": "public"}}
    return youtube.playlists().insert(part="snippet,status", body=body).execute()["id"]


def add_to_series(youtube, channel_title, video_id, playlist_id=None, kind="short"):
    playlist_id = playlist_id or series_playlist(youtube, channel_title, kind)
    youtube.playlistItems().insert(part="snippet", body={"snippet": {
        "playlistId": playlist_id, "resourceId": {"kind": "youtube#video", "videoId": video_id}}}).execute()
    log.info("Added to the series playlist")


def upload(video_path, script, kind, thumbnail_path=None, publish_at=None):
    hashtags = " ".join(script["hashtags"][:15])
    tags, total = [], 0
    for t in script["tags"]:  # YouTube rejects the upload if tags add up to more than 500 characters
        t = t.replace("<", "").replace(">", "").strip()
        if t and total + len(t) + 3 <= 480:
            tags.append(t)
            total += len(t) + 3
    credits = script.get("credits") or []
    credit_text = ("\n\nVisual credits:\n" + "\n".join(credits)) if credits else ""
    title = script["title"]
    if kind == "short" and "#shorts" not in title.lower():
        title = f"{title} #Shorts"

    body = {
        "snippet": {
            "title": title[:100],
            "description": f"{script['description']}{credit_text}\n\n{hashtags}"[:5000],
            "tags": tags,
            "categoryId": config.YOUTUBE_CATEGORY_ID,
            "defaultLanguage": "hi",
            "defaultAudioLanguage": "hi",
        },
        "status": {
            "privacyStatus": config.UPLOAD_PRIVACY,
            "selfDeclaredMadeForKids": False,
            # Honest AI disclosure: synthetic voice narration.
            "containsSyntheticMedia": True,
        },
    }

    if publish_at:  # YouTube keeps it private and makes it public by itself at this time
        body["status"]["privacyStatus"] = "private"
        body["status"]["publishAt"] = publish_at

    youtube = _youtube()
    # Safety: a login saved for the wrong channel must never post this channel's video somewhere else.
    title = youtube.channels().list(part="snippet", mine=True).execute()["items"][0]["snippet"]["title"]
    if title.strip().lower() not in {n.strip().lower() for n in config.CHANNEL_NAMES}:
        raise RuntimeError(f"Login belongs to channel '{title}', not '{config.CHANNEL_NAME}': not uploading")
    request = youtube.videos().insert(
        part="snippet,status",
        body=body,
        media_body=MediaFileUpload(str(video_path), chunksize=8 << 20, resumable=True),
    )
    response = None
    while response is None:
        _, response = request.next_chunk()
    video_id = response["id"]

    try:  # a playlist chip on the Short gives viewers a path to the channel's other Shorts
        if kind in SERIES:
            add_to_series(youtube, title, video_id, kind=kind)
    except Exception as e:  # e.g. an old login without the youtube.force-ssl permission: the video is up, keep going
        log.warning("Not added to the series playlist (%s)", str(e)[:200])

    if thumbnail_path:
        try:
            youtube.thumbnails().set(videoId=video_id, media_body=MediaFileUpload(str(thumbnail_path))).execute()
            log.info("Custom thumbnail set")
        except Exception as e:  # e.g. channel not phone-verified: the video is already up, keep going
            log.warning("Custom thumbnail not accepted (%s)", str(e)[:200])
    return video_id
