import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

# One codebase, several channels. CHANNEL_PROFILE picks which one this run is for.
PROFILES = {
    "main": {
        # Dec 2026: TechSeekho AI (4 subs after 7 weeks of tech Shorts) pivots to a day-specific devotional
        # channel, modelled on what grows fastest in Hindi devotion: each weekday belongs to a deity.
        "name": "Devotional Archana",
        "names": ["TechSeekho AI"],  # earlier name (renamed in YouTube Studio, 22 Dec 2026)
        "niche": "Hindu devotion for every day of the week in Hindi: the deity of the day, their stories (katha) "
                 "from the Puranas and Ramayana/Mahabharata, the meaning of famous mantras and aartis, why each "
                 "ritual and vrat is done, famous temples and festivals",
        "voice": "hi-IN-MadhurNeural",
        "topic_mode": "evergreen",
        "data_dir": "data",
        "publish_slots": "05:30",  # devotional viewers are online at dawn, before puja
        "jaap_slots": "05:00",  # the daily long mantra-jaap video (ytauto/jaap.py)
        "devotional": True,  # day-of-week deity + festival of the day; deities may be shown in AI art
        "angle": "Every Short is about the deity of the day it goes live (given below) or that day's festival/vrat. "
                 "Best performers in this niche: a mini-film katha (struggle, divine turning point, blessing), "
                 "'why is X worshipped on this day', the meaning of a famous mantra, little-known facts about the "
                 "deity's form and symbols. Respectful and warm, like a family elder telling a story. Present beliefs "
                 "as tradition ('मान्यता है', 'शास्त्रों के अनुसार'); never promise guaranteed results (money, cures, "
                 "jobs), never use fear ('nahi kiya to bura hoga'), never rank or compare gods or religions, no "
                 "politics or controversy. Only well-known stories from the scriptures: never invent one.",
        "formats": [
            "the story behind today's ritual: why this deity is worshipped on this day",
            "a katha from the scriptures told like a mini film: struggle, divine turning point, blessing",
            "the meaning of a famous mantra or aarti line by line",
            "3 little-known facts about this deity",
            "what this deity's form and symbols mean (vahan, weapons, colours)",
            "the story behind a famous temple of this deity",
        ],
        "art_style": "traditional Indian devotional painting, divine golden glow, temple lamps, rich saffron red and "
                     "gold colours, serene and majestic, high detail",
        "seeds": ["bhakti shorts hindi", "bhagwan ki katha", "aaj ka din kis bhagwan ka"],
    },
    "trending": {
        "name": "Trending Kya Hai",
        "niche": "India's trending topics explained in about a minute in Hindi: cricket and sports, movies and OTT, "
                 "tech and gadget launches, science and space, festivals and viral internet trends",
        "voice": "hi-IN-SwaraNeural",
        "topic_mode": "trending",
        "data_dir": "data/trending",
        "publish_slots": "19:00",  # one strong Short at the evening peak (Dec 2026: two a day of minor news got 1-10 views)
        "category": "24",
        "art_style": "vibrant cinematic digital illustration, dramatic lighting, rich colours, high detail",
        "seeds": ["cricket news hindi", "bollywood news hindi", "trending news hindi"],  # YouTube searches for competitor research
    },
    # New channels (Nov 2026): one Short a day each, own voice, look and posting time.
    "cricket": {
        "name": "Cricket Ki Kahaniyan",
        "niche": "cricket history, records, rules and legendary moments explained in Hindi: Indian legends, "
                 "World Cups, IPL history, strange rules and unbreakable records",
        "angle": "True life stories win most: a star's childhood struggle, rejection or comeback told like a mini film "
                 "with one record or number as the payoff (e.g. a famous player's childhood story). "
                 "Indian players and India's matches first (Sachin, Dhoni, Kohli, Rohit, Bumrah, World Cups, IPL). "
                 "Hook with a star's name plus a record or number. Only records you are certain of; no live scores.",
        "voice": "hi-IN-MadhurNeural",
        "narrator": "male, young adult, high pitch",
        "topic_mode": "evergreen",
        "data_dir": "data/cricket",
        "publish_slots": "18:00",
        "category": "17",
        "art_style": "dramatic cinematic sports illustration, stadium floodlights, motion and dust, rich colours, "
                     "generic anonymous players only",
        "seeds": ["cricket facts hindi", "cricket records hindi", "cricket story hindi"],
    },
    "animals": {
        "name": "Janwar Ki Duniya",
        "niche": "amazing animal, bird, insect and ocean-life facts in Hindi, from Indian wildlife to the deep sea",
        "angle": "Real animal behaviour told as a short story with an emotional payoff (a mother protecting her "
                 "babies, a clever trick to survive, an unlikely friendship), plus shocking abilities and "
                 "'why does it do that' questions; animals Indians know first "
                 "(tiger, cobra, elephant, crow, cat, dog, cow, peacock), then exotic ones. No animal fights, "
                 "'X vs Y' battles, attacks, kills or blood: YouTube limits violent animal content.",
        "voice": "hi-IN-SwaraNeural",
        "narrator": "female, young adult, moderate pitch",
        "topic_mode": "evergreen",
        "data_dir": "data/animals",
        "publish_slots": "16:00",
        "category": "15",
        "art_style": "stunning National-Geographic-style wildlife illustration, natural light, sharp detail, vivid colours",
        "seeds": ["animal facts hindi", "janwar facts", "wildlife facts hindi"],  # YouTube searches for competitor research
    },
    "places": {
        "name": "Ajab Gajab Duniya",
        "niche": "strange places, countries, cities, world wonders and geography facts in Hindi, including "
                 "unbelievable places in India",
        "angle": "Strongest: 'kaise bana?' build stories of famous structures and strange true places. "
                 "One unbelievable place or country fact per Short: weird laws, record-breaking places, hidden "
                 "villages, natural wonders. Mix India and the world. No politics, borders or conflicts.",
        "voice": "hi-IN-MadhurNeural",
        "narrator": "male, middle-aged, moderate pitch",
        "topic_mode": "evergreen",
        "data_dir": "data/places",
        "publish_slots": "14:00",
        "category": "19",
        "art_style": "breathtaking cinematic travel illustration, golden hour light, epic wide view, vivid colours",
        "short_length": "long",  # 2-week test from 10 Dec 2026: 90-120 s build stories (compare watch time)
        "seeds": ["amazing facts hindi", "duniya ki ajeeb jagah", "country facts hindi"],  # YouTube searches for competitor research
    },
    "money": {
        "name": "Paisa Gyaan",
        "niche": "how money, business and famous brands work, explained in Hindi: brand origin stories, how "
                 "companies earn, how banks, UPI, cards and taxes work, money history and big business facts",
        "angle": "Tell it as a rags-to-riches story with a struggle, a smart move and a big number at the end "
                 "('kabad se lakhon ka business' style). Brand stories Indians know (Parle-G, Amul, Tata, Zomato, Maggi, Jio) and how everyday money "
                 "things work. Education only: never investment, loan or tax advice, never tips to buy or sell, "
                 "no current prices or rates.",
        "voice": "hi-IN-MadhurNeural",
        "narrator": "male, young adult, moderate pitch",
        "topic_mode": "evergreen",
        "data_dir": "data/money",
        "publish_slots": "09:00",
        "category": "27",
        "art_style": "clean premium 3D illustration, warm studio light, gold and deep green colours, high detail",
        "seeds": ["business case study hindi", "brand story hindi", "money facts hindi"],  # YouTube searches for competitor research
    },
}
PROFILE = os.getenv("CHANNEL_PROFILE", "main")
_profile = PROFILES[PROFILE]
TOPIC_MODE = _profile["topic_mode"]

OUTPUT_DIR = ROOT / "output"
DATA_DIR = ROOT / _profile["data_dir"]
MUSIC_DIR = ROOT / "assets" / "music"
CLIENT_SECRET_FILE = ROOT / os.getenv("CLIENT_SECRET_FILE", "client_secret.json")
TOKEN_FILE = ROOT / os.getenv("TOKEN_FILE", "token.json")

MODEL = os.getenv("ANTHROPIC_MODEL", "claude-opus-5-5")
PIXABAY_API_KEY = os.getenv("PIXABAY_API_KEY", "")
PEXELS_API_KEY = os.getenv("PEXELS_API_KEY", "").strip()
CF_ACCOUNT_ID = os.getenv("CLOUDFLARE_ACCOUNT_ID", "").strip()
CF_API_TOKEN = os.getenv("CLOUDFLARE_API_TOKEN", "").strip()
ART_STYLE = _profile["art_style"]

CHANNEL_NAME = os.getenv("CHANNEL_NAME") or _profile["name"]
CHANNEL_NAMES = [CHANNEL_NAME] + _profile.get("names", [])  # the upload safety check accepts any of these
DEVOTIONAL = bool(_profile.get("devotional"))
JAAP_SLOTS = [s.strip() for s in _profile.get("jaap_slots", "").split(",") if s.strip()]
# Weekday deities (Hindu tradition): the devotional channel's video is about the deity of the day it goes live.
DAY_DEITY = ["सोमवार: भगवान शिव (Somvar, Lord Shiva)", "मंगलवार: हनुमान जी (Mangalvar, Hanuman ji)",
             "बुधवार: गणेश जी (Budhvar, Ganesh ji)", "गुरुवार: भगवान विष्णु और बृहस्पति देव (Guruvar, Vishnu / Brihaspati)",
             "शुक्रवार: माँ लक्ष्मी, माँ संतोषी और माँ दुर्गा (Shukravar, the Devi)",
             "शनिवार: शनि देव और हनुमान जी (Shanivar, Shani Dev / Hanuman ji)", "रविवार: सूर्य देव (Ravivar, Surya Dev)"]
CHANNEL_NICHE = os.getenv("CHANNEL_NICHE") or _profile["niche"]

TTS_VOICE = os.getenv("TTS_VOICE") or _profile["voice"]
TTS_RATE = os.getenv("TTS_RATE", "+30%")  # about 1.2x the earlier pace

UPLOAD_PRIVACY = os.getenv("UPLOAD_PRIVACY", "private")
# Each video goes public at the next free one of these India-time slots (YouTube scheduled publish),
# so Shorts are spread through the day even when GitHub starts several runs close together.
PUBLISH_SLOTS = [s.strip() for s in (os.getenv("PUBLISH_SLOTS") or _profile["publish_slots"]).split(",") if s.strip()]
if os.getenv("PUBLISH_NOW", "").lower() == "true":  # manual runs: public right away
    PUBLISH_SLOTS = []
YOUTUBE_CATEGORY_ID = os.getenv("YOUTUBE_CATEGORY_ID") or _profile.get("category", "27")

SUBTITLE_FONT = os.getenv("SUBTITLE_FONT", "Noto Sans Devanagari")
FPS = 30

# Per-format settings. Hindi narration runs at roughly 130-150 words per minute.
# Days (Mon=0 ... Sun=6, India time) a channel posts a long (7-8 min) video instead of its Short. Off by default:
# the 12 long videos of 29 Nov-2 Dec got 0-8 views each while Shorts got 100-1,300 (channels this small get no
# browse traffic for long videos). Turn back on (e.g. LONG_DAYS=6) once a channel has ~1,000 subscribers.
LONG_DAYS = {int(d) for d in os.getenv("LONG_DAYS", "").split(",") if d.strip()}

FORMATS = {
    "short": {
        "width": 1080,
        "height": 1920,
        "orientation": "portrait",
        "words": "105 to 125 words — never more than 130 (about 32-38 seconds; the narrator speaks ~3.4 words a second)",
        "scenes": "10 to 13",
        "scene_rule": "Each scene is ONE short spoken sentence (max ~12 words) so the picture changes every 2-4 seconds.",
        "font_size": 96,
        "words_per_caption": 3,
    },
    "long": {
        "width": 1920,
        "height": 1080,
        "orientation": "landscape",
        "words": "900 to 1100 words (about 7-8 minutes)",
        "scenes": "60 to 75",
        "scene_rule": ("Each scene is 1-2 spoken sentences (about 14-18 words, never more than 25) so the picture "
                       "changes every 5-8 seconds. Count the words: the total MUST reach the target."),
        "font_size": 58,
        "words_per_caption": 6,
    },
    "jaap": {"width": 1920, "height": 1080},  # long mantra-jaap videos (ytauto/jaap.py)
}

# Test (10 Dec 2026): the fastest-growing Hindi fact channels post 2-2.5 min "kaise bana?" build stories.
# Channels with short_length "long" make 90-120 s Shorts; the rest stay ~35 s. Compare watch time after 2 weeks.
SHORT_MIN_WORDS = 90
if _profile.get("short_length") == "long":
    FORMATS["short"].update({
        "words": "320 to 380 words — never more than 400 (about 95-115 seconds)",
        "scenes": "26 to 32",
        "scene_rule": ("Each scene is ONE spoken sentence (max ~14 words) so the picture changes every 3-5 seconds. "
                       "Tell it step by step, each step ending with a reason to see the next one."),
    })
    SHORT_MIN_WORDS = 280
