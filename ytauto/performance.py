"""Double down on what works: this channel's real results steer every new video.

Before a video is made, the channel's last 60 days of YouTube Analytics (free, its own quota, not the Data API's)
are joined with history.json (which format and opening each Short used). Then:
- formats and hook types are chosen in proportion to how well they actually did (with some exploration, so a
  new or unlucky format still gets tried), instead of plain rotation;
- the writer sees the channel's best and worst recent Shorts, to make more like the winners (new subject,
  never a copy) and steer clear of what the losers had in common.
A Short's score blends reach (views) and holding power (% watched) and subscribers gained: the three signals
YouTube's Shorts feed and the channel's growth depend on. If analytics are unavailable it falls back to rotation.
"""
import logging
import math
import random
from datetime import date, timedelta

from . import config, history

log = logging.getLogger("ytauto")
_cache = None


def _rows():
    """{video_id: (views, avg % watched, subs gained)} for the last 60 days, or {} if unavailable."""
    global _cache
    if _cache is not None:
        return _cache
    _cache = {}
    try:
        from google.auth.transport.requests import Request
        from google.oauth2.credentials import Credentials
        from googleapiclient.discovery import build

        creds = Credentials.from_authorized_user_file(str(config.TOKEN_FILE))
        if not creds.valid:
            creds.refresh(Request())
        ya = build("youtubeAnalytics", "v2", credentials=creds, cache_discovery=False)
        end = date.today()
        res = ya.reports().query(ids="channel==MINE", startDate=str(end - timedelta(days=60)), endDate=str(end),
                                 metrics="views,averageViewPercentage,subscribersGained", dimensions="video",
                                 sort="-views", maxResults=200).execute()
        _cache = {vid: (int(v), float(p), int(s)) for vid, v, p, s in res.get("rows", [])}
        log.info("Performance: analytics for %d videos", len(_cache))
    except Exception as e:  # no token, no analytics permission, API hiccup: rotation still works
        log.warning("Performance data unavailable (%s)", str(e)[:150])
    return _cache


def _videos(kind):
    """Past videos of this kind with analytics, oldest first, each with a 0..1-ish score."""
    rows, out = _rows(), []
    own = config.PROFILES[config.PROFILE].get("formats")  # a channel that changed niche learns only from the new videos
    cutoff = str(date.today() - timedelta(days=2))  # a Short's first 2 days are its feed test: judge after that
    for item in history.load():
        vid = item.get("video_id")
        if own and kind == "short" and item.get("format") not in own:
            continue
        if item.get("kind") != kind or vid not in rows or (item.get("publish_at") or item["date"])[:10] > cutoff:
            continue
        views, pct, subs = rows[vid]
        score = math.log10(1 + views) / 3 * 0.5 + min(pct, 100) / 100 * 0.3 + min(subs, 5) / 5 * 0.2
        out.append({**item, "views": views, "pct": pct, "subs": subs, "score": score})
    return out


def _weighted_pick(options, key, vids, avoid=()):
    """Thompson-style pick: each option's mean score with a prior (so few samples stay uncertain), plus noise."""
    choices = [o for o in options if o not in avoid] or list(options)
    overall = sum(v["score"] for v in vids) / len(vids) if vids else 0.5
    best, best_val = None, -1.0
    for o in choices:
        scores = [v["score"] for v in vids if v.get(key) == o]
        n = len(scores)
        mean = (sum(scores) + overall * 2) / (n + 2)  # 2 pseudo-samples at the channel average
        val = random.gauss(mean, 0.12 / math.sqrt(n + 1))
        if val > best_val:
            best, best_val = o, val
    return best


def pick_format(kind, formats):
    vids = _videos(kind)
    recent = history.recent_formats(kind, n=2)  # never the same format three times running (looks templated)
    choice = _weighted_pick(formats, "format", vids, avoid=recent) if vids else None
    if choice:
        log.info("Format picked by results: %s", choice)
    return choice


def preferred_hooks(kind, hook_types, recent):
    """Hook types ordered best first by results (excluding the last few used)."""
    vids = [v for v in _videos(kind) if v.get("hook_type")]
    if len(vids) < 6:  # hook types are recorded since 14 Dec 2026: no claim until there is data behind it
        return []
    picks = []
    pool = [h for h in hook_types if h not in recent]
    while pool and len(picks) < 3:
        h = _weighted_pick(pool, "hook_type", vids)
        picks.append(h)
        pool.remove(h)
    return picks


def winners_block(kind):
    vids = [v for v in _videos(kind) if v["views"] >= 1][-45:]
    if len(vids) < 6:
        return ""
    ranked = sorted(vids, key=lambda v: -v["score"])
    fmt = lambda v: (f"  - {v['title']}  ({v['views']:,} views, {v['pct']:.0f}% watched, +{v['subs']} subs; "
                     f"format: {v.get('format')}{', hook: ' + v['hook_type'] if v.get('hook_type') else ''})")
    best, worst = ranked[:6], ranked[-5:]
    return ("\n\nThis channel's REAL results (last 60 days). Study what the winners have in common (subject type, "
            "emotion, stakes, the first line, the kind of number) and make this video the same KIND of video on a "
            "NEW subject, never a copy or a repeat. Avoid what the losers have in common.\n"
            "Winners:\n" + "\n".join(map(fmt, best)) + "\nLosers:\n" + "\n".join(map(fmt, worst)))
