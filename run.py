"""Make one video end to end:  python run.py short|long [--no-upload] [--script-only]"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import logging
import re
import shutil
from datetime import datetime, timezone

from ytauto import config, footage, history, llm, performance, picker, render, topics, upload, voice, writer

log = logging.getLogger("ytauto")


def pick_visual(preferred, queries, out_base, fmt, used_ids, credits, max_tries=15):
    """First usable visual: Claude's picks first, then tag ranking; must pass the brightness check.

    Returns (path, is_photo, fit).
    """
    def ordered():
        yield from preferred
        yield from footage.candidates(queries, fmt, used_ids)

    tried = set()
    for cand in ordered():
        if len(tried) >= max_tries:
            break
        if cand["id"] in tried or cand["id"] in used_ids:
            continue
        tried.add(cand["id"])
        path = footage.download(cand, out_base)
        if not path:
            continue
        is_photo = cand["kind"] == "photo"
        if not render.looks_ok(path, is_photo):
            log.info("Skipped %s (too dark or too bright)", cand["id"])
            path.unlink()
            continue
        if not cand.get("ai"):
            used_ids.add(cand["id"])
        if cand["credit"] and cand["credit"] not in credits:
            credits.append(cand["credit"])
        return path, is_photo, bool(cand.get("fit"))
    raise RuntimeError(f"No usable visual for {queries}")


def make_video(kind, do_upload=True, script_only=False):
    fmt = config.FORMATS[kind]
    video_format = topics.pick_format(kind)

    if config.TOPIC_MODE == "trending":
        brief = topics.trending_brief(video_format)
    elif kind == "short":
        brief = topics.short_brief(video_format)
    else:
        log.info("Researching a long-video topic (format: %s)", video_format)
        brief = topics.research_topic(kind, video_format)
    brief += topics.insights_block()
    brief += performance.winners_block(kind)

    log.info("Writing script")
    script = writer.write_script(kind, video_format, brief)
    log.info("Title: %s", script["title"])

    slug = re.sub(r"[^a-z0-9]+", "-", script["scenes"][0]["footage_queries"][0].lower()).strip("-")[:30]
    workdir = config.OUTPUT_DIR / f"{datetime.now():%Y%m%d-%H%M}_{kind}_{slug}"
    workdir.mkdir(parents=True, exist_ok=True)
    (workdir / "brief.txt").write_text(brief, encoding="utf-8")
    (workdir / "script.json").write_text(json.dumps(script, ensure_ascii=False, indent=2), encoding="utf-8")
    if script_only:
        log.info("Script saved in %s", workdir)
        return workdir

    scene_videos, scene_audios, events, used_ids, credits = [], [], [], footage.load_used(), []
    scenes = script["scenes"]
    log.info("Shortlisting visuals for %d scenes", len(scenes))
    shortlists = [footage.shortlist(s["footage_queries"], fmt, used_ids) for s in scenes]
    # Free AI illustrations (Cloudflare): the cover (used only as the thumbnail), then the scenes with the
    # weakest stock options.
    cover_art = footage.ai_image(script.get("cover_prompt"), workdir / "cover_ai.jpg") if kind == "short" else None
    need = sorted(range(1, len(scenes)), key=lambda i: len(shortlists[i]))
    need = set(need[:footage.AI_PER_VIDEO])
    with ThreadPoolExecutor(3) as pool:
        ai = list(pool.map(lambda i: footage.ai_image(scenes[i].get("image_prompt"), workdir / f"ai_{i:03d}.jpg")
                           if i in need else None, range(len(scenes))))
    log.info("Cover art: %s", "made" if cover_art else "not available, using the first scene")
    for sl, cand in zip(shortlists, ai):
        if cand:
            sl.append(cand)
    log.info("AI illustrations made for %d of %d scenes", sum(1 for c in ai if c), len(scenes))
    for start in range(0, len(scenes), 20):  # Claude looks at the previews, 20 scenes per request
        shortlists[start:start + 20] = picker.choose(scenes[start:start + 20], shortlists[start:start + 20])
    offset, last_visual = 0.0, None
    for i, scene in enumerate(script["scenes"]):
        log.info("Scene %d/%d", i + 1, len(script["scenes"]))
        mp3 = workdir / f"voice_{i:03d}.mp3"
        words = voice.speak(scene["narration"], mp3)
        length = render.frame_aligned(render.duration(mp3))

        # Open on moving footage: in the Shorts feed a still title card looks like an ad and gets swiped away
        # (Trending views fell ~6x in the days the Shorts opened on the still cover). Videos first for scene 0.
        preferred = sorted(shortlists[i], key=lambda c: c["kind"] != "video") if i == 0 else shortlists[i]
        scene_videos.append(workdir / f"scene_{i:03d}.mp4")
        scene_audios.append(workdir / f"voice_{i:03d}.wav")
        for attempt in range(3):  # a clip that renders with black frames is swapped (black fails the final check)
            try:
                raw, is_photo, fit = pick_visual(preferred, scene["footage_queries"], workdir / f"raw_{i:03d}_{attempt}",
                                                 fmt, used_ids, credits)
            except RuntimeError as e:
                log.warning("%s; using an AI illustration or the previous picture instead", e)
                art = footage.ai_image(scene.get("image_prompt"), workdir / f"ai_fallback_{i:03d}.jpg")
                if art:
                    raw, is_photo, fit = art["path"], True, bool(art.get("fit"))
                elif last_visual:
                    raw, is_photo, fit = last_visual
                else:
                    raise
            render.scene_video(raw, scene_videos[-1], length, fmt, is_photo, fit)
            if render.black_seconds(scene_videos[-1]) < 0.3:
                break
            log.info("Scene %d has black frames; trying another visual", i + 1)
            preferred = [c for c in preferred if str(c.get("path")) != str(raw)]
        last_visual = (raw, is_photo, fit)
        render.scene_audio(mp3, scene_audios[-1], length)

        events += render.captions(words, scene["narration"], offset, length, fmt["words_per_caption"])
        offset += length

    log.info("Rendering final video (%.0f s)", offset)
    video, voice_track, subs = workdir / "video.mp4", workdir / "voice.wav", workdir / "subs.ass"
    render.concat(scene_videos, video, workdir)
    render.concat(scene_audios, voice_track, workdir)
    render.subtitles_for(kind, events, subs)
    final = workdir / "final.mp4"
    first_len = render.duration(scene_audios[0]) if scene_audios else 0
    render.final_mix(workdir, video, voice_track, subs, final,
                     cover_text=script.get("thumbnail_text") if kind == "short" else None, cover_seconds=first_len)

    thumb = None
    if kind == "short":
        thumb = workdir / "thumbnail.jpg"
        src = workdir / "cover_ai.jpg" if cover_art else scene_videos[0]
        try:
            render.cover_image(workdir, src, script["thumbnail_text"], thumb, tagline=script.get("cover_tagline"))
        except Exception as e:
            log.warning("Cover image failed: %s", e)
            thumb = None
    if kind == "long":
        thumb = workdir / "thumbnail.jpg"
        render.thumbnail(workdir, scene_videos[0], script["thumbnail_text"], thumb)

    # Keep only what is worth keeping.
    for pattern in ("raw_*", "scene_*", "voice_*", "*_list.txt", "video.mp4", "voice.wav"):
        for p in workdir.glob(pattern):
            p.unlink()

    script["credits"] = credits
    (workdir / "script.json").write_text(json.dumps(script, ensure_ascii=False, indent=2), encoding="utf-8")
    problems = render.quality_check(final, kind)
    if problems:
        raise RuntimeError(f"Quality check failed, not uploading: {'; '.join(problems)}")
    log.info("Quality check passed (length, size, sound, no black or frozen picture)")
    video_id = publish_at = None
    if do_upload:
        publish_at = history.next_slot() if config.UPLOAD_PRIVACY == "public" else None
        log.info("Uploading to YouTube (%s)", f"goes public {publish_at}" if publish_at else config.UPLOAD_PRIVACY)
        video_id = upload.upload(final, script, kind, thumb, publish_at=publish_at)
        log.info("Uploaded: https://youtu.be/%s", video_id)

    footage.save_used(used_ids)
    history.add({"kind": kind, "format": video_format, "title": script["title"], "video_id": video_id, "hook_type": script.get("hook_type"),
                 "script": " ".join(s["narration"] for s in script["scenes"])[:1500],
                 "folder": workdir.name, **({"publish_at": publish_at} if video_id and publish_at else {})})
    return workdir


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("kind", choices=["short", "long", "auto"],
                        help="auto: a long video on the channel's long-video days (Wed, Sun), otherwise a Short")
    parser.add_argument("--no-upload", action="store_true", help="make the video but do not upload")
    parser.add_argument("--script-only", action="store_true", help="only research and write the script")
    parser.add_argument("--daily-limit", type=int, default=0, help="skip if this channel already uploaded this many today")
    parser.add_argument("--ahead-hours", type=float, default=0,
                        help="skip unless the next free publish slot is within this many hours")
    parser.add_argument("--max-videos", type=int, default=1,
                        help="with --ahead-hours: make up to this many videos while free slots are due")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    kind = args.kind
    for n in range(max(1, args.max_videos) if args.ahead_hours else 1):
        args.kind = kind
        if args.ahead_hours and not history.slot_due(args.ahead_hours):
            log.info("Next publish slots are already filled; nothing to make now")
            return
        if n:
            log.info("Another slot is due soon: making video %d of up to %d", n + 1, args.max_videos)
        _make_one(args)


def _make_one(args):
    if args.kind == "auto":
        slot = history.next_slot()
        day = (datetime.strptime(slot, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc) if slot
               else datetime.now(timezone.utc)).astimezone(history.IST)
        args.kind = "long" if day.weekday() in config.LONG_DAYS else "short"
        log.info("Making a %s video for %s", args.kind, f"{day:%A %d %b}")
    today = datetime.now().date().isoformat()
    done_today = sum(1 for i in history.load() if i.get("video_id") and i["kind"] == args.kind and i["date"].startswith(today))
    if args.daily_limit and done_today >= args.daily_limit:
        log.info("Already uploaded %d %s video(s) today; skipping this scheduled run", done_today, args.kind)
        return
    if args.ahead_hours and not history.slot_due(args.ahead_hours):
        log.info("Next publish slots are already filled; nothing to make now")
        return
    for tool in ("ffmpeg", "ffprobe"):
        if not args.script_only and not shutil.which(tool):
            raise SystemExit(f"{tool} is not installed")
    make_video(args.kind, do_upload=not args.no_upload, script_only=args.script_only)
    log.info("Claude cost for this video: $%.3f", llm.spent_usd)


if __name__ == "__main__":
    main()
