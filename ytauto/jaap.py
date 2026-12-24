"""Daily long mantra-jaap video for the devotional channel:  python -m ytauto.jaap [--no-upload] [--ahead-hours H]

The deity of the day it goes live, one of that deity's best-known mantras recited 108 times (or 2-3 malas for
short mantras) by the channel's own AI narrator over a tanpura drone and temple bells synthesised here: no
third-party audio at all, so no Content ID claims. On screen: AI paintings of the deity (slow zoom, cross-fades),
the mantra text and a live count. It opens with a ~1 min spoken introduction to the mantra's meaning and closes
with a bell and a blessing. Watch hours (not Shorts views) are what this niche earns, so these run 15-40 min.
"""
import argparse
import json
import logging
import math
import re
import shutil
import subprocess
import time
from datetime import datetime, timedelta, timezone

from . import config, footage, llm, render, upload, voice

log = logging.getLogger("ytauto")

SR = 24000          # audio built at the narrator's own rate, upsampled when encoding
FPS = 24
W, H = 1920, 1080
PAUSE = 1.3         # silence between two recitations
IMG_SECONDS = 30    # each painting stays ~30 s, then cross-fades into the next
FADE = 2.0
TARGET_MIN = 20     # short mantras are chanted for several malas of 108 to reach about this length
JAAP_FILE = config.DATA_DIR / "jaap.json"
IST = timezone(timedelta(hours=5, minutes=30))

DAYS = [("सोमवार", "Somvar"), ("मंगलवार", "Mangalvar"), ("बुधवार", "Budhvar"), ("गुरुवार", "Guruvar"),
        ("शुक्रवार", "Shukravar"), ("शनिवार", "Shanivar"), ("रविवार", "Ravivar")]

# How each deity must look (FLUX draws what it is told; vague prompts gave a Buddha for Hanuman).
ICON = {
    "shiv": "Lord Shiva, calm blue-grey skin, matted hair with a crescent moon and the river Ganga flowing from it, "
            "third eye on the forehead, rudraksha beads, a trident (trishul) with a small damru drum, tiger skin, "
            "snake around the neck, seated in meditation on snowy Mount Kailash",
    "hanuman": "Lord Hanuman, the Hindu monkey god with a monkey face, strong body with orange-red (sindoor) "
               "complexion, golden crown and jewellery, holding a golden mace (gada) on his shoulder, devoted and "
               "serene expression",
    "ganesh": "Lord Ganesha, elephant head with one broken tusk, curved trunk, four arms holding a modak sweet, an "
              "axe, a noose and one hand blessing, round belly, red and gold silk clothes, golden crown, a small "
              "mouse at his feet, seated on a lotus",
    "vishnu": "Lord Vishnu, calm blue skin, four arms holding a conch (shankha), a spinning golden discus (sudarshana "
              "chakra), a mace and a lotus, yellow silk dhoti, tall golden crown, reclining on the coiled "
              "thousand-headed serpent Shesha on the cosmic ocean",
    "lakshmi": "Goddess Lakshmi, beautiful serene face, red silk saree with gold border, four arms, gold coins "
               "flowing from one hand, holding lotuses, seated on a large pink lotus, two white elephants beside her",
    "durga": "Goddess Durga, serene powerful face, red saree, golden crown, eight arms holding a trident, discus, "
             "conch, sword, bow and lotus, one hand blessing, riding a majestic lion",
    "shani": "Lord Shani Dev, dark blue-black complexion, dark blue robes, golden crown, holding a bow and a trident, "
             "seated on a large black crow, calm stern face, deep blue sky",
    "surya": "Lord Surya the sun god, radiant golden skin with a blazing sun halo, golden crown, holding two lotuses, "
             "riding a golden chariot pulled by seven white horses across the sky",
}
SCENES = [
    "{icon}. Close portrait, divine golden halo, temple lamps glowing behind",
    "{icon}. Full figure inside a grand temple sanctum lit by many diyas, marigold garlands",
    "{icon}. In the heavens among glowing clouds at sunrise, rays of divine light",
    "{icon}. Seen above a riverside ghat at dawn, floating diyas on the water",
    "{icon}. Surrounded by lotus flowers and soft golden light, peaceful and majestic",
    "{icon}. Majestic view with a stone temple shikhara and saffron flags behind",
]

# Weekday (Mon=0) -> that day's mantras; videos rotate through them so a week never repeats the last one.
# Every text is a well-known ancient mantra or shloka (public domain).
MANTRAS = {
    0: [{"id": "om-namah-shivaya", "deva": "ॐ नमः शिवाय", "roman": "Om Namah Shivaya", "short": "ॐ नमः शिवाय",
         "deity": "Shiv", "icon": "shiv"},
        {"id": "mahamrityunjay", "deva": "ॐ त्र्यम्बकं यजामहे सुगन्धिं पुष्टिवर्धनम्।\nउर्वारुकमिव बन्धनान्मृत्योर्मुक्षीय माऽमृतात्॥",
         "roman": "Mahamrityunjay Mantra", "short": "महामृत्युंजय मंत्र", "deity": "Shiv", "icon": "shiv"}],
    1: [{"id": "om-hanumate-namah", "deva": "ॐ हं हनुमते नमः", "roman": "Om Hum Hanumate Namah",
         "short": "ॐ हं हनुमते नमः", "deity": "Hanuman", "icon": "hanuman"},
        {"id": "manojavam", "deva": "मनोजवं मारुततुल्यवेगं जितेन्द्रियं बुद्धिमतां वरिष्ठम्।\nवातात्मजं वानरयूथमुख्यं श्रीरामदूतं शरणं प्रपद्ये॥",
         "roman": "Manojavam Marutatulya Vegam", "short": "हनुमान मंत्र", "deity": "Hanuman", "icon": "hanuman"}],
    2: [{"id": "om-gan-ganapataye", "deva": "ॐ गं गणपतये नमः", "roman": "Om Gan Ganapataye Namah",
         "short": "ॐ गं गणपतये नमः", "deity": "Ganesh", "icon": "ganesh"},
        {"id": "vakratunda", "deva": "वक्रतुण्ड महाकाय सूर्यकोटि समप्रभ।\nनिर्विघ्नं कुरु मे देव सर्वकार्येषु सर्वदा॥",
         "roman": "Vakratunda Mahakaya", "short": "वक्रतुण्ड महाकाय", "deity": "Ganesh", "icon": "ganesh"}],
    3: [{"id": "om-namo-bhagavate", "deva": "ॐ नमो भगवते वासुदेवाय", "roman": "Om Namo Bhagavate Vasudevaya",
         "short": "ॐ नमो भगवते वासुदेवाय", "deity": "Vishnu", "icon": "vishnu"},
        {"id": "shantakaram", "deva": "शान्ताकारं भुजगशयनं पद्मनाभं सुरेशं\nविश्वाधारं गगनसदृशं मेघवर्णं शुभाङ्गम्।\n"
                                     "लक्ष्मीकान्तं कमलनयनं योगिभिर्ध्यानगम्यं\nवन्दे विष्णुं भवभयहरं सर्वलोकैकनाथम्॥",
         "roman": "Shantakaram Bhujagashayanam", "short": "शान्ताकारं विष्णु मंत्र", "deity": "Vishnu", "icon": "vishnu"}],
    4: [{"id": "om-shreem-mahalakshmyai", "deva": "ॐ श्रीं महालक्ष्म्यै नमः", "roman": "Om Shreem Mahalakshmyai Namah",
         "short": "ॐ श्रीं महालक्ष्म्यै नमः", "deity": "Lakshmi", "icon": "lakshmi"},
        {"id": "sarva-mangala", "deva": "सर्वमङ्गलमाङ्गल्ये शिवे सर्वार्थसाधिके।\nशरण्ये त्र्यम्बके गौरि नारायणि नमोऽस्तु ते॥",
         "roman": "Sarva Mangala Mangalye", "short": "दुर्गा मंत्र", "deity": "Durga", "icon": "durga"}],
    5: [{"id": "om-sham-shanaishcharaya", "deva": "ॐ शं शनैश्चराय नमः", "roman": "Om Sham Shanaishcharaya Namah",
         "short": "ॐ शं शनैश्चराय नमः", "deity": "Shani", "icon": "shani"},
        {"id": "nilanjana", "deva": "नीलाञ्जनसमाभासं रविपुत्रं यमाग्रजम्।\nछायामार्तण्डसम्भूतं तं नमामि शनैश्चरम्॥",
         "roman": "Neelanjana Samabhasam", "short": "शनि मंत्र", "deity": "Shani", "icon": "shani"}],
    6: [{"id": "om-ghrini-suryaya", "deva": "ॐ घृणि सूर्याय नमः", "roman": "Om Ghrini Suryaya Namah",
         "short": "ॐ घृणि सूर्याय नमः", "deity": "Surya", "icon": "surya"},
        {"id": "gayatri", "deva": "ॐ भूर्भुवः स्वः\nतत्सवितुर्वरेण्यं भर्गो देवस्य धीमहि\nधियो यो नः प्रचोदयात्॥",
         "roman": "Gayatri Mantra", "short": "गायत्री मंत्र", "deity": "Surya", "icon": "surya"}],
}

SCHEMA = {
    "type": "object",
    "properties": {
        "intro": {"type": "array", "items": {"type": "string"},
                  "description": "5-7 spoken Hindi sentences in Devanagari, 90-130 words in total"},
        "closing": {"type": "string", "description": "1-2 spoken Hindi sentences after the jaap"},
        "meaning": {"type": "string", "description": "the mantra's meaning in simple Hindi, 1-3 sentences"},
        "description": {"type": "string", "description": "YouTube description in Hindi, 2 short paragraphs"},
        "tags": {"type": "array", "items": {"type": "string"}},
        "hashtags": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["intro", "closing", "meaning", "description", "tags", "hashtags"],
    "additionalProperties": False,
}

SYSTEM = ("You write for a respectful Hindi devotional YouTube channel. Warm and calm, like a family elder. Present "
          "beliefs as tradition ('मान्यता है', 'शास्त्रों के अनुसार'); never promise guaranteed results (money, cures, "
          "jobs, removal of a dosh), never use fear, never compare or rank gods or religions, no politics. Explain only "
          "what is well established about the mantra; never invent a story or a source.")


def _run(args, cwd=None):
    subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", *args], cwd=cwd, check=True)


# ---------- schedule and choice ----------

def _history():
    return json.loads(JAAP_FILE.read_text(encoding="utf-8")) if JAAP_FILE.exists() else []


def next_slot(lead_minutes=75):
    """Earliest free jaap slot (India time) far enough away to make the video first. Returns an aware datetime."""
    taken = {i["publish_at"] for i in _history() if i.get("publish_at")}
    earliest = datetime.now(timezone.utc) + timedelta(minutes=lead_minutes)
    day = earliest.astimezone(IST).date()
    for d in range(30):
        for slot in sorted(config.JAAP_SLOTS):
            h, m = map(int, slot.split(":"))
            t = datetime(day.year, day.month, day.day, h, m, tzinfo=IST) + timedelta(days=d)
            if t >= earliest and _iso(t) not in taken:
                return t
    raise RuntimeError("no free jaap slot")


def _iso(t):
    return t.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def pick_mantra(weekday):
    used = [i["mantra"] for i in _history()]
    options = MANTRAS[weekday]
    # never used first, then the one used longest ago
    return min(options, key=lambda m: (m["id"] in used, max((k for k, u in enumerate(used) if u == m["id"]), default=-1)))


# ---------- sound (all synthesised here or spoken by our own narrator) ----------

def _tanpura(seconds, sa=138.6):
    """A seamless loop of tanpura-like drone (Pa, Sa, Sa, low Sa plucked in turn, buzzing harmonics, soft room)."""
    import numpy as np
    n = int(seconds * SR)
    out = np.zeros(n, np.float32)
    plucks = round(seconds / 1.15)
    gap = n // plucks
    t = np.arange(int(6 * SR)) / SR
    rng = np.random.default_rng(108)
    notes = [sa * 0.75, sa, sa, sa * 0.5]
    for k in range(plucks):
        f = notes[k % 4] * (1 + rng.normal(0, 0.0006))
        tone = np.zeros_like(t)
        for h in range(1, 22):
            if f * h > SR / 2.2:
                break
            amp = 1 / h ** 0.8
            env = np.exp(-t / (4.5 / (1 + 0.06 * h)))
            if h >= 3:  # jawari: upper harmonics swell after the pluck and shimmer, the tanpura's "buzz"
                env = env * (1 - np.exp(-t * (0.8 + 0.15 * h))) * (0.75 + 0.25 * np.sin(2 * np.pi * 0.35 * t + h))
            tone += amp * env * np.sin(2 * np.pi * f * h * t + rng.uniform(0, 6.28))
        tone *= 1 - np.exp(-t * 300)
        start = k * gap
        idx = (start + np.arange(len(t))) % n  # wrap around: the loop has no seam
        np.add.at(out, idx, tone.astype(np.float32))
    # small room: circular convolution with decaying noise keeps the loop seamless
    ir = np.zeros(n, np.float32)
    m = int(1.2 * SR)
    ir[:m] = rng.normal(0, 1, m) * np.exp(-np.arange(m) / (0.35 * SR))
    wet = np.fft.irfft(np.fft.rfft(out) * np.fft.rfft(ir), n)
    out = 0.75 * out / (np.abs(out).max() + 1e-9) + 0.25 * wet / (np.abs(wet).max() + 1e-9)
    return (out / np.abs(out).max()).astype(np.float32)


def _bell(f=440.0):
    """A temple ghanti: inharmonic partials with slow beating and a bright strike."""
    import numpy as np
    t = np.arange(int(7 * SR)) / SR
    sig = np.zeros_like(t)
    for ratio, amp, decay in [(0.5, 0.6, 5.0), (1.0, 1.0, 4.0), (1.19, 0.55, 3.0), (1.56, 0.5, 2.4),
                              (2.0, 0.4, 1.8), (2.51, 0.3, 1.3), (3.01, 0.22, 1.0), (4.1, 0.15, 0.6), (5.4, 0.1, 0.4)]:
        for detune in (1.0, 1.0025):  # two close partials beat slowly, like real bronze
            sig += amp * np.exp(-t / decay) * np.sin(2 * np.pi * f * ratio * detune * t)
    sig += np.random.default_rng(1).normal(0, 1, len(t)) * np.exp(-t * 300) * 0.8
    sig *= 1 - np.exp(-t * 2000)
    return (sig / np.abs(sig).max()).astype(np.float32)


def _load(path):
    """Any audio file -> mono float32 at SR, leading/trailing silence trimmed."""
    import numpy as np
    import soundfile as sf
    wav = path.with_name(path.stem + "_n.wav")
    _run(["-i", str(path), "-ac", "1", "-ar", str(SR), str(wav)])
    a, _ = sf.read(str(wav), dtype="float32")
    loud = np.flatnonzero(np.abs(a) > 0.03 * (np.abs(a).max() + 1e-9))
    if len(loud):
        a = a[max(loud[0] - int(0.04 * SR), 0): loud[-1] + int(0.08 * SR)]
    return a


def _chant_text(deva):
    text = deva.replace("ॐ", "ओम्").replace("ऽ", "").replace("॥", "।").replace("\n", " ").strip()
    words = text.rstrip("।").split()
    if len(words) <= 6:  # a short mantra is chanted, not said: a slow, separate breath on every word
        return ", ".join(words) + "।"
    return text


def _takes(mantra, workdir, n=6):
    """Several recitations of the mantra; outliers (cut short or rambling) are dropped."""
    import numpy as np
    takes = []
    for k in range(n):
        p = workdir / f"take_{k}.wav"
        try:
            voice.chant(_chant_text(mantra["deva"]), p)
            takes.append(_load(p))
        except Exception as e:
            log.warning("Recitation %d failed: %s", k + 1, e)
    if not takes:
        raise RuntimeError("no recitation of the mantra")
    mid = float(np.median([len(a) for a in takes]))
    good = [a for a in takes if 0.75 * mid <= len(a) <= 1.3 * mid] or takes
    log.info("Recitations: %d good of %d, %.1f s each", len(good), len(takes), mid / SR)
    return good


# ---------- pictures ----------

ART_DIR = config.ROOT / "assets" / "deity"  # vetted paintings we made, reused when the free image quota is used up
VET_SCHEMA = {"type": "object", "properties": {"ok": {"type": "array", "items": {"type": "boolean"}},
                                               "why": {"type": "array", "items": {"type": "string"},
                                                       "description": "for each image, a few words on why it fails ('' if ok)"}},
              "required": ["ok", "why"], "additionalProperties": False}
STOCK = 12  # vetted paintings kept ready per deity, so a day without free image quota still has a video


def _vet(paths, mantra):
    """Keep only paintings that clearly and respectfully show the right deity, with no distorted body or face."""
    import base64
    content = [{"type": "text", "text": (
        f"These are paintings for a Hindu devotional video about {mantra['deity']} ({ICON[mantra['icon']]}). For each "
        f"image in order answer ok=true only if it clearly shows {mantra['deity']} with the right form (not another "
        "deity or religion), respectfully, with no distorted face, no extra or missing limbs beyond the deity's "
        "traditional arms, no garbled text or letters, and nothing scary or inappropriate.")}]
    for k, p in enumerate(paths):
        small = p.with_name(p.stem + "_s.jpg")
        _run(["-i", str(p), "-vf", "scale=384:-2", "-q:v", "4", str(small)])
        content += [{"type": "text", "text": f"Image {k}:"},
                    {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                                 "data": base64.b64encode(small.read_bytes()).decode()}}]
        small.unlink()
    try:
        answer = llm.structured(content, VET_SCHEMA, effort="low")
    except Exception as e:
        log.warning("Painting check failed (%s); keeping all", e)
        return paths
    ok, why = answer["ok"], answer.get("why", [])
    keep = [p for p, good in zip(paths, ok) if good]
    log.info("Painting check: %d of %d look right", len(keep), len(paths))
    for k, good in enumerate(ok):
        if not good:
            log.info("  rejected %s: %s", paths[k].name if k < len(paths) else k, why[k] if k < len(why) else "?")
    return keep


def _draw(mantra, workdir, retry=True):
    """Make 6 new paintings of the deity, keep the ones that pass the check, and add them to the deity's stock."""
    made = []
    for k, scene in enumerate(SCENES):
        p = workdir / f"art_{k}.jpg"
        # A refusal minutes after the daily reset can be temporary: wait and retry a few times early on.
        for wait in (60, 120, 240) if retry and k < 2 else ():
            if "cloudflare" not in footage._disabled:
                break
            log.info("Image service refused; retrying in %d s", wait)
            time.sleep(wait)
            footage._disabled.discard("cloudflare")
        if "cloudflare" in footage._disabled and not retry:
            break
        art = footage.ai_image(scene.format(icon=ICON[mantra["icon"]]), p,
                               shape="Square composition, the deity centred with the whole head and crown in view")
        if art and render.looks_ok(p, True):
            made.append(p)
    paths = _vet(made, mantra) if made else []
    cache = ART_DIR / mantra["icon"]
    cache.mkdir(parents=True, exist_ok=True)
    stamp = workdir.name[:13]
    for p in paths:  # keep the newest 24 vetted paintings per deity
        (cache / f"{stamp}_{p.name}").write_bytes(p.read_bytes())
    for old in sorted(cache.glob("*.jpg"))[:-24]:
        old.unlink()
    log.info("%s: %d made, %d passed, %d in stock", mantra["deity"], len(made), len(paths),
             len(list(cache.glob("*.jpg"))))
    return paths, len(made)


def _paintings(mantra, workdir):
    paths, made = _draw(mantra, workdir)
    stamp = workdir.name[:13]
    if len(paths) < 6:  # top up from the stock, newest first
        cache = ART_DIR / mantra["icon"]
        extra = [c for c in sorted(cache.glob("*.jpg"), reverse=True) if not c.name.startswith(stamp)]
        paths += extra[: 6 - len(paths)]
    if not paths and TEST_RUN:  # a no-upload test can still check sound, length and layout
        p = workdir / "art_placeholder.jpg"
        _run(["-f", "lavfi", "-i", "gradients=s=1024x1024:c0=0xff9933:c1=0x8b1a1a:n=2", "-frames:v", "1", str(p)])
        paths = [p]
    if not paths:
        raise RuntimeError("no deity painting: none passed the check today and no earlier paintings of this deity")
    log.info("Deity paintings: %d new, %d in use", made, len(paths))
    return paths


def stock(days=3):
    """Build up vetted paintings for the deities of the next few days, so the jaap never depends on that
    morning's free image quota (the Shorts share it) or on one batch passing the check."""
    today = datetime.now(IST).date()
    icons = {}
    for d in range(days):
        for m in MANTRAS[(today + timedelta(days=d)).weekday()]:
            icons.setdefault(m["icon"], m)
    for icon, mantra in icons.items():
        have = len(list((ART_DIR / icon).glob("*.jpg")))
        if have >= STOCK:
            continue
        if "cloudflare" in footage._disabled:
            log.info("Image quota used up; stock stops here")
            break
        workdir = config.OUTPUT_DIR / f"{datetime.now():%Y%m%d-%H%M}_stock_{icon}"
        workdir.mkdir(parents=True, exist_ok=True)
        _draw(mantra, workdir, retry=False)
        shutil.rmtree(workdir, ignore_errors=True)


def _clip(img, out, seconds):
    """A painting shown whole over a blurred copy of itself, with a very slow push-in."""
    frames = int(seconds * FPS)
    step = 0.07 / frames
    _run(["-i", str(img), "-frames:v", str(frames), "-filter_complex", (
        f"[0:v]split[a][b];[a]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},boxblur=30:3,"
        f"eq=brightness=-0.18[bg];[b]scale=-2:{H}[fg];[bg][fg]overlay=(W-w)/2:0,scale={W * 2}:{H * 2},"
        f"zoompan=z='1+{step}*on':d={frames}:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s={W}x{H}:fps={FPS},"
        f"setsar=1,eq=contrast=1.05:saturation=1.12,format=yuv420p"),
        "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", str(out)])


def _picture_loop(images, workdir):
    clips = []
    for k, img in enumerate(images):
        clips.append(workdir / f"clip_{k}.mp4")
        _clip(img, clips[-1], IMG_SECONDS)
    loop = workdir / "loop.mp4"
    if len(clips) == 1:
        clips[0].replace(loop)
        return loop
    inputs, graph, prev, offset = [], "", "[0:v]", 0.0
    for c in clips:
        inputs += ["-i", c.name]
    for k in range(1, len(clips)):
        offset += IMG_SECONDS - FADE
        graph += f"{prev}[{k}:v]xfade=transition=fade:duration={FADE}:offset={offset:.2f}[x{k}];"
        prev = f"[x{k}]"
    _run([*inputs, "-filter_complex", graph.rstrip(";"), "-map", prev, "-c:v", "libx264", "-preset", "veryfast",
          "-crf", "20", "-pix_fmt", "yuv420p", loop.name], cwd=workdir)
    return loop


# ---------- on-screen text ----------

def _ass(path, top, captions, mantra, reps, per_mala, jaap_from, jaap_to):
    font = config.SUBTITLE_FONT
    lines = mantra["deva"].split("\n")
    longest = max(len(x) for x in lines)
    size = max(44, min(84 if len(lines) <= 2 else 58, int(1700 / (0.5 * longest))))
    styles = [
        f"Style: Top,{font},46,&H0000D8FF,&H0000D8FF,&H00000000,&H96000000,-1,0,0,0,100,100,0,0,1,4,2,8,40,40,36,1",
        f"Style: Cap,{font},62,&H00FFFFFF,&H00FFFFFF,&H00000000,&H96000000,-1,0,0,0,100,100,0,0,1,4,2,2,120,120,70,1",
        f"Style: Mantra,{font},{size},&H00FFFFFF,&H00FFFFFF,&H00002A4A,&H96000000,-1,0,0,0,100,100,0,0,1,5,3,2,60,60,60,1",
        f"Style: Count,{font},50,&H0000D8FF,&H0000D8FF,&H00000000,&H96000000,-1,0,0,0,100,100,0,0,1,4,2,9,40,50,40,1",
    ]
    ts, clean = render._ts, render._clean
    ev = [f"Dialogue: 1,{ts(0)},{ts(jaap_to + 30)},Top,,0,0,0,,{clean(top)}"]
    ev += [f"Dialogue: 2,{ts(s)},{ts(e)},Cap,,0,0,0,,{clean(t)}" for s, e, t in captions]
    ev.append(f"Dialogue: 2,{ts(jaap_from - 1.5)},{ts(jaap_to + 1)},Mantra,,0,0,0,,{{\\fad(800,800)}}"
              + "\\N".join(clean(x) for x in lines))
    malas = math.ceil(len(reps) / per_mala)
    for k, (s, e) in enumerate(reps):
        mala, n = divmod(k, per_mala)
        label = f"जाप {n + 1}/{per_mala}" + (f"  •  माला {mala + 1}/{malas}" if malas > 1 else "")
        ev.append(f"Dialogue: 3,{ts(s)},{ts(e)},Count,,0,0,0,,{label}")
    path.write_text(f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
""" + "\n".join(styles) + """

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
""" + "\n".join(ev) + "\n", encoding="utf-8")


def thumbnail(img, out, big, name, top, workdir):
    """1280x720: the painting on the right, big count and the mantra on the left."""
    size = max(54, min(96, int(600 / (0.55 * max(len(name), 1)))))
    ass = workdir / "thumb.ass"
    font = config.SUBTITLE_FONT
    ass.write_text(f"""[Script Info]
ScriptType: v4.00+
PlayResX: 1280
PlayResY: 720
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Top,{font},50,&H00000000,&H00000000,&H0000D8FF,&H0000D8FF,-1,0,0,0,100,100,0,0,3,14,0,5,0,0,0,1
Style: Big,{font},170,&H0000D8FF,&H0000D8FF,&H00000000,&H64000000,-1,0,0,0,100,100,0,0,1,12,6,5,0,0,0,1
Style: Name,{font},{size},&H00FFFFFF,&H00FFFFFF,&H00000000,&H64000000,-1,0,0,0,100,100,0,0,1,9,5,5,0,0,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
Dialogue: 1,0:00:00.00,0:00:10.00,Top,,0,0,0,,{{\\pos(300,110)}}{render._clean(top)}
Dialogue: 1,0:00:00.00,0:00:10.00,Big,,0,0,0,,{{\\pos(300,330)}}{render._clean(big)}
Dialogue: 1,0:00:00.00,0:00:10.00,Name,,0,0,0,,{{\\pos(300,540)}}{render._clean(name)}
""", encoding="utf-8")
    _run(["-i", str(img), "-frames:v", "1", "-filter_complex", (
        "[0:v]split[a][b];[a]scale=1280:720:force_original_aspect_ratio=increase,crop=1280:720,boxblur=25:3,"
        "eq=brightness=-0.3:saturation=1.2[bg];[b]scale=720:720,eq=contrast=1.12:saturation=1.35[fg];"
        "[bg][fg]overlay=560:0,ass=thumb.ass"), "-q:v", "2", out.name], cwd=workdir)


# ---------- the video ----------

TEST_RUN = False


def make(do_upload=True):
    import numpy as np
    import soundfile as sf
    global TEST_RUN
    TEST_RUN = not do_upload

    slot = next_slot()
    weekday = slot.astimezone(IST).weekday()
    mantra = pick_mantra(weekday)
    day_hi, day_en = DAYS[weekday]
    log.info("Jaap for %s %s: %s (%s)", day_en, f"{slot.astimezone(IST):%d %b %H:%M IST}", mantra["roman"], mantra["deity"])
    workdir = config.OUTPUT_DIR / f"{datetime.now():%Y%m%d-%H%M}_jaap_{mantra['id']}"
    workdir.mkdir(parents=True, exist_ok=True)

    images = _paintings(mantra, workdir)  # first: cheap, and without paintings there is no video
    text = llm.structured(
        f"Tomorrow's long video on our channel ({day_hi}, {day_en}) is a jaap of this mantra of {mantra['deity']}, "
        f"recited 108 times:\n{mantra['deva']}\n\nWrite:\n- intro: the spoken opening before the jaap, 5-7 short "
        f"Hindi sentences in Devanagari (90-130 words): greet with the deity's jaikara, say why {day_hi} is "
        f"{mantra['deity']}'s day, what the mantra means word by word in simple language and its source (only if "
        f"well known), how to listen (sit calmly, light a diya if you wish, chant along), and end with 'आइए, जाप "
        f"शुरू करते हैं।'. Numbers in words.\n- closing: 1-2 sentences after the jaap: a blessing in tradition's "
        f"words and an invitation to write the mantra or 'जय {mantra['deity']}' in the comments.\n- meaning: the "
        f"mantra's meaning in simple Hindi.\n- description: a warm Hindi description of the video (no links).\n"
        f"- tags: 15 search tags (Hindi in Roman letters and English, e.g. '{mantra['roman'].lower()} 108 times').\n"
        f"- hashtags: 5 hashtags starting with #.", SCHEMA, system=SYSTEM)
    (workdir / "text.json").write_text(json.dumps(text, ensure_ascii=False, indent=2), encoding="utf-8")

    # --- sound ---
    parts, captions, t = [], [], 1.5  # (start seconds, samples)
    for k, sentence in enumerate(text["intro"]):
        p = workdir / f"intro_{k}.wav"
        words = voice.speak(sentence, p)
        a = _load(p)
        parts.append((t, a))
        captions += render.captions(words, sentence, t, len(a) / SR, 6)
        t += len(a) / SR + 0.35
    bell = _bell()
    bells = [t + 0.6]
    jaap_from = t + 3.5
    takes = _takes(mantra, workdir)
    rep = float(np.mean([len(a) for a in takes])) / SR + PAUSE
    malas = max(1, min(3, round(TARGET_MIN * 60 / (108 * rep))))
    reps, t = [], jaap_from
    for k in range(108 * malas):
        a = takes[k % len(takes)]
        parts.append((t, a))
        reps.append((t, t + len(a) / SR + PAUSE))
        t += len(a) / SR + PAUSE
        if (k + 1) % 108 == 0 and k + 1 < 108 * malas:  # a bell between malas
            bells.append(t + 0.3)
            t += 4.0
    jaap_to = t
    bells.append(t + 0.5)
    t += 4.0
    p = workdir / "closing.wav"
    words = voice.speak(text["closing"], p)
    a = _load(p)
    parts.append((t, a))
    captions += render.captions(words, text["closing"], t, len(a) / SR, 6)
    total = t + len(a) / SR + 4.0
    log.info("Jaap: %d recitations (%d mala), %.1f min", len(reps), malas, total / 60)

    n = int(total * SR)
    drone = _tanpura(48.0)
    mix = np.tile(drone, n // len(drone) + 1)[:n] * 0.16
    for start, a in parts:
        i = int(start * SR)
        mix[i:i + len(a)] += a[: max(0, n - i)] * (0.9 / (np.abs(a).max() + 1e-9))
    for b in bells:
        i = int(b * SR)
        mix[i:i + len(bell)] += bell[: max(0, n - i)] * 0.35
    mix /= max(1.0, float(np.abs(mix).max()) / 0.95)
    sf.write(str(workdir / "audio.wav"), mix, SR)

    # --- picture ---
    loop = _picture_loop(images, workdir)
    top = f"{day_hi} विशेष  •  {mantra['short']}"
    _ass(workdir / "jaap.ass", top, captions, mantra, reps, 108, jaap_from, jaap_to)
    final = workdir / "final.mp4"
    log.info("Rendering final video (%.0f s)", total)
    _run(["-stream_loop", "-1", "-i", loop.name, "-i", "audio.wav", "-filter_complex",
          "[0:v]ass=jaap.ass[v];[1:a]loudnorm=I=-16:TP=-1.5:LRA=11,aresample=48000[a]",
          "-map", "[v]", "-map", "[a]", "-t", f"{total:.2f}", "-r", str(FPS), "-c:v", "libx264", "-preset", "veryfast",
          "-tune", "stillimage", "-crf", "23", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", "-ac", "2",
          "-movflags", "+faststart", final.name], cwd=workdir)
    _run(["-ss", f"{max(jaap_from - 60, 0):.1f}", "-i", final.name, "-t", "90", "-c", "copy", "preview.mp4"], cwd=workdir)
    thumb = workdir / "thumbnail.jpg"
    count = "108 बार" if malas == 1 else f"{108 * malas} बार"
    thumbnail(images[0], thumb, count, mantra["short"], f"{day_hi} विशेष", workdir)

    for pattern in ("take_*", "intro_*", "clip_*", "*_n.wav", "closing.wav", "audio.wav", "loop.mp4"):
        for f in workdir.glob(pattern):
            f.unlink()
    problems = render.quality_check(final, "jaap")
    if problems:
        raise RuntimeError(f"Quality check failed, not uploading: {'; '.join(problems)}")
    log.info("Quality check passed")

    mm = int(jaap_from) // 60, int(jaap_from) % 60
    count_title = "108 Baar" if malas == 1 else f"108 Baar ({malas} Mala)"
    title = f"{mantra['roman']} {count_title} | {day_en} Special {mantra['deity']} Mantra Jaap 🙏"
    if len(title) > 100:
        title = f"{mantra['roman']} {count_title} | {mantra['deity']} Mantra Jaap 🙏"
    script = {
        "title": title,
        "description": (f"{text['description']}\n\nमंत्र:\n{mantra['deva']}\n\nअर्थ: {text['meaning']}\n\n"
                        f"0:00 परिचय\n{mm[0]}:{mm[1]:02d} जाप आरंभ\n\n"
                        "मंत्र-पाठ और परिचय AI आवाज़ में हैं; चित्र AI से बनाए गए हैं। संगीत (तानपुरा, घंटी) इसी चैनल का।"),
        "tags": text["tags"] + [f"{mantra['roman']} 108 times", f"{mantra['deity']} mantra", "mantra jaap",
                                f"{day_en.lower()} mantra"],
        "hashtags": text["hashtags"], "credits": [],
    }
    (workdir / "script.json").write_text(json.dumps(script, ensure_ascii=False, indent=2), encoding="utf-8")
    video_id = publish_at = None
    if do_upload:
        publish_at = _iso(slot) if slot - datetime.now(timezone.utc) > timedelta(minutes=10) else None
        log.info("Uploading (%s)", f"goes public {publish_at}" if publish_at else "now")
        video_id = upload.upload(final, script, "jaap", thumb, publish_at=publish_at)
        log.info("Uploaded: https://youtu.be/%s", video_id)
    items = _history()
    items.append({"date": datetime.now().isoformat(timespec="minutes"), "mantra": mantra["id"], "title": title,
                  "video_id": video_id, "minutes": round(total / 60, 1), "folder": workdir.name,
                  **({"publish_at": publish_at} if video_id and publish_at else {})})
    if video_id:  # a test run without upload must not take the slot
        JAAP_FILE.parent.mkdir(parents=True, exist_ok=True)
        JAAP_FILE.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")
    return workdir


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--no-upload", action="store_true")
    parser.add_argument("--ahead-hours", type=float, default=0, help="skip unless the next free slot is this close")
    parser.add_argument("--stock", action="store_true", help="only make paintings for the next days' deities")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    if not config.JAAP_SLOTS:
        raise SystemExit(f"{config.CHANNEL_NAME} has no jaap_slots")
    if args.stock:
        stock()
        return
    if args.ahead_hours and next_slot() - datetime.now(timezone.utc) > timedelta(hours=args.ahead_hours):
        log.info("Next jaap slot %s is already covered or far away; nothing to do", next_slot())
        return
    make(do_upload=not args.no_upload)
    log.info("Claude cost: $%.3f", llm.spent_usd)


if __name__ == "__main__":
    main()
