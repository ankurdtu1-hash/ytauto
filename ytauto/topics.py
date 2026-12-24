"""Find a trending, fresh topic and gather verified facts for it."""
import html
import json
import logging
import os
import random
import re
import xml.etree.ElementTree as ET
from datetime import date

import requests

from . import config, history, llm

log = logging.getLogger("ytauto")

TRENDS_RSS = "https://trends.google.com/trending/rss?geo=IN"

# Rotating formats keep videos from looking templated (YouTube's "inauthentic content" rule).
FORMATS = {
    "short": [
        "how something in this channel's niche was built or made, step by step",
        "a true story told like a mini film: struggle, turning point, payoff",
        "one surprising fact explained",
        "myth vs fact",
        "3 quick facts",
        "why does this happen?",
        "what would happen if...?",
        "a little-known story from history or science",
    ],
    "long": [
        "deep explainer: how it works",
        "top 10 countdown",
        "story / documentary style",
        "comparison: X vs Y",
        "complete beginner's guide",
        "myths busted",
    ],
}


TRENDING_FORMATS = [
    # Dec 2026 stats: a megastar plus one giant number won (Ronaldo 1000 goals 600 views, Harmanpreet, SRK, Rajini
    # 300+); plain "what happened today" news got 1-10 views. So every format is a star story with a number payoff.
    "the star behind today's trend: their struggle or turning point told like a mini film, ending on today's record",
    "the giant number behind today's trend, and how the star got there",
    "the story behind the trend: what led up to today, in three beats",
]
HT = "{https://trends.google.com/trending/rss}"


def google_trends_india():
    try:
        resp = requests.get(TRENDS_RSS, timeout=20)
        resp.raise_for_status()
        return [item.findtext("title") for item in ET.fromstring(resp.content).iter("item")][:25]
    except (requests.RequestException, ET.ParseError):
        return []


def pick_format(kind):
    formats = TRENDING_FORMATS if config.TOPIC_MODE == "trending" else FORMATS[kind]
    if kind == "short" and config.PROFILES[config.PROFILE].get("formats"):
        formats = config.PROFILES[config.PROFILE]["formats"]
    from . import performance
    choice = performance.pick_format(kind, formats)  # what actually did well on this channel, with exploration
    if choice:
        return choice
    recent = history.recent_formats(kind, n=3)
    choices = [f for f in formats if f not in recent] or formats
    return random.choice(choices)


def _traffic(text):
    """'2K+' -> 2000, '200+' -> 200."""
    m = re.match(r"([\d.]+)\s*([KM]?)", text or "")
    if not m:
        return 0
    return float(m.group(1)) * {"": 1, "K": 1_000, "M": 1_000_000}[m.group(2)]


def _article_text(url, max_words=120):
    """Readable paragraph text from a news article (free, no API). Empty if the site blocks us."""
    try:
        resp = requests.get(url, timeout=12, headers={"User-Agent": "Mozilla/5.0 (ytauto news reader)"})
        resp.raise_for_status()
    except requests.RequestException:
        return ""
    paras = [html.unescape(re.sub(r"<[^>]+>", " ", p)) for p in re.findall(r"<p[^>]*>(.*?)</p>", resp.text, re.S)]
    words = " ".join(" ".join(p.split()) for p in paras if len(p.split()) > 8).split()
    return " ".join(words[:max_words])


# What our viewers watch most (channel stats, Nov 2026): cricket/IPL and big film stars get 5-15x the views
# of other topics. Trends matching these are moved to the front of the list.
HOT = re.compile(r"\b(cricket|ipl|ind(ia)? vs|vs ind|t20|odi|test match|bcci|icc|wicket|century|innings|auction|"
                 r"kohli|rohit|dhoni|bumrah|gill|pant|hardik|arshdeep|jadeja|surya|"
                 r"bollywood|box office|trailer|teaser|film|movie|actor|actress|ott|netflix|prime video|hotstar|"
                 r"release|ramayan|salman|shah ?rukh|srk|aamir|ranbir|alia|deepika|prabhas|yash|allu arjun|"
                 r"ronaldo|messi)\b", re.I)


def insights():
    """What the weekly self-review (tools/learn.py) learned from this channel's stats and web research."""
    try:
        return json.loads((config.DATA_DIR / "insights.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def insights_block():
    ins = insights()
    if not ins:
        return ""
    parts = [f"\n\nLearned from this channel's own analytics (review of {ins.get('updated', '?')}); follow these, "
             "but the rules above always win:"]
    sections = [("do_more", "Do more"), ("avoid", "Avoid"), ("hook_tips", "Hooks"), ("title_tips", "Titles"),
                ("search_phrases", "What people search on YouTube (use the matching ones naturally in title, "
                                   "description and tags)"),
                ("best_formats", "Formats winning in this niche now (shape the script like one when it fits)")]
    if config.TOPIC_MODE != "trending":
        sections.append(("topic_ideas", "Topic ideas from this week's research (pick one if it is not covered yet "
                                        "and you are sure of the facts)"))
        sections.append(("gaps", "Gaps viewers ask for that competitors never cover (great topics)"))
    for key, label in sections:
        if ins.get(key):
            parts += [f"{label}:"] + [f"  - {x}" for x in ins[key]]
    return "\n".join(parts)


def _hot(item):
    text = item["query"] + " " + " ".join(n["title"] for n in item["news"])
    learned = [k for k in insights().get("hot_keywords", []) if k]
    return bool(HOT.search(text)) or any(re.search(rf"\b{re.escape(k)}\b", text, re.I) for k in learned)


def trending_items(limit=8):
    """Top Google Trends India searches right now, each with its news headlines and one article excerpt.
    Cricket and film trends (what this channel's viewers watch most) come first."""
    resp = requests.get(TRENDS_RSS, timeout=20)
    resp.raise_for_status()
    items = []
    for item in ET.fromstring(resp.content).iter("item"):
        news = [{"title": n.findtext(f"{HT}news_item_title") or "", "url": n.findtext(f"{HT}news_item_url") or "",
                 "source": n.findtext(f"{HT}news_item_source") or ""} for n in item.iter(f"{HT}news_item")]
        items.append({"query": item.findtext("title"), "traffic": item.findtext(f"{HT}approx_traffic"), "news": news})
    items.sort(key=lambda i: _traffic(i["traffic"]), reverse=True)
    items = items[:20]
    items = ([i for i in items if _hot(i)] + [i for i in items if not _hot(i)])[:limit]
    for it in items:
        it["excerpt"] = next((t for t in (_article_text(n["url"]) for n in it["news"][:2] if n["url"]) if len(t.split()) > 60), "")
    return items


def trending_brief(video_format):
    """Brief for the trending channel: today's real trends plus article excerpts, no paid web search."""
    past = "\n".join(f"- {t}" for t in history.recent_titles()) or "(none yet)"
    blocks = []
    for n, it in enumerate(trending_items(), 1):
        heads = "\n".join(f"    - {x['title']} ({x['source']}) {x['url']}" for x in it["news"][:3])
        blocks.append(f"{n}. Search: \"{it['query']}\" ({it['traffic']} searches)\n  Headlines:\n{heads}\n"
                      f"  Article excerpt: {it['excerpt'] or '(not available)'}")
    trends = "\n\n".join(blocks)
    return f"""Today is {date.today():%d %B %Y}. These are the top Google Trends searches in India right now, with news
headlines and an excerpt from one article for each:

{trends}

Pick the ONE trend that will make the most viewers stop scrolling, and tell it in the format "{video_format}".
It must be about a household-name star (Kohli, Rohit, Dhoni, Bumrah, Sachin, Shubman Gill, Smriti Mandhana,
Harmanpreet, SRK, Salman, Aamir, Ranbir, Allu Arjun, Prabhas, Rajinikanth, Ronaldo, Messi or similar fame) or a
record-breaking number. Minor matches, league eliminators, squad lists, quotes and government schemes flopped
(1-10 views): skip them even if they trend higher.

What this channel's viewers watch (real stats): cricket and IPL Shorts (records, trades, auctions, star
players) and big film stars or film releases get 5-15 times more views than anything else. Gold prices,
stocks, cars and foreign news flopped. So pick in this order:
  1. cricket / IPL with a famous Indian player or a record, 2. big Bollywood/South film stars, releases,
  box office, trailers, OTT, 3. global megastars (Ronaldo, Messi), 4. only if none of these is in the list,
  the most surprising other allowed trend.
Hooks that worked: a star's name plus a shocking number or record ("No. 11 par chhakka!", "13 baar bike!").

Rules:
- Allowed: cricket and sports, movies, OTT and music releases, tech and gadget launches, science and space,
  festivals, exams and results, viral internet trends, weather (when nobody was hurt).
- Never pick: politics or elections, government schemes or rules, religion or communal topics, crime, deaths, accidents, disasters, war,
  celebrity gossip or personal lives, medical or financial advice. If a trend touches these, skip it.
- Do not repeat a trend already covered:
{past}
- Facts come ONLY from the headlines and excerpt above. If a detail is not there, leave it out; never guess
  scores, dates, prices or quotes. You may add widely known background facts you are certain of.
- Write it in your own words; never copy sentences from the articles.
- Say "आज" / "अभी" naturally so it feels current, and explain WHY everyone is searching it.
- In the description's "Sources:" line, list the article URLs you used."""


def _context():
    trends = "\n".join(f"- {t}" for t in google_trends_india()) or "(unavailable today)"
    past = "\n".join(f"- {t}" for t in history.recent_titles()) or "(none yet)"
    return trends, past


PAID_RESEARCH = os.getenv("PAID_RESEARCH", "") == "1"  # Claude web search costs ~$0.25 a video: off by default


def devotional_day():
    """(date, deity line, festival note) for the day this channel's next Short goes live (India time)."""
    from datetime import datetime, timedelta, timezone
    slot = history.next_slot()
    when = (datetime.strptime(slot, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc) if slot
            else datetime.now(timezone.utc)).astimezone(timezone(timedelta(hours=5, minutes=30))).date()
    festival = llm.research(
        f"Which Hindu festival, vrat or special tithi falls on {when:%d %B %Y} in India (for example Ekadashi, "
        "Pradosh, Purnima, Amavasya, Sankashti Chaturthi, Masik Shivratri, a major festival)? Check a panchang. "
        "Answer in one or two lines with the deity it is dedicated to, or just 'none' if nothing notable.",
        paid_fallback=False) or "unknown"
    return when, config.DAY_DEITY[when.weekday()], festival.strip()[:400]


def devotional_brief(video_format):
    when, deity, festival = devotional_day()
    past = "\n".join(f"- {t}" for t in history.recent_titles()) or "(none yet)"
    return f"""No web research for this Short. Choose ONE topic yourself, in the format "{video_format}".

- This Short goes live at dawn on {when:%A, %d %B %Y}. The day belongs to {deity}.
  Festival / vrat / tithi that day (from a web search; ignore it if unsure): {festival}
  If there is a notable festival or vrat, make the Short about it; otherwise about the deity of the day.
  Mention the day naturally in the opening or title (e.g. "Somvar special", "आज शनिवार है").
- {config.PROFILES[config.PROFILE].get("angle", "")}
- Pick a story or fact that is widely known from the scriptures and tradition, that you are certain of,
  and that would move or surprise a devout Indian viewer. Never invent a story, a verse or a "benefit".
- Be specific: name the exact temple (with its town), the exact katha and its scripture, or the exact mantra.
  Every sentence must add a concrete fact or story beat; no filler like "इतिहास कहता है", "वैज्ञानिक हैरान हैं",
  "पूरा सच जानकर दंग रह जाएंगे". The title's claim must be literally true and explained in the script (never
  "this temple floats on water" for a temple that does not). No "scientists are amazed" or mystery-bait claims.
- Visuals: temples, diyas, aarti, bells, flowers, rivers, sunrise and AI devotional paintings of the deity.
- Do not repeat or closely resemble any past video:
{past}
- In the description's "Sources:" line, name the scripture or tradition (e.g. Shiv Puran, Ramcharitmanas)."""


def short_brief(video_format):
    """Shorts skip paid web search: Claude picks an evergreen, well-documented fact itself."""
    if config.DEVOTIONAL:
        return devotional_brief(video_format)
    trends, past = _context()
    return f"""No web research for this Short. Choose ONE topic yourself, in the format "{video_format}".

- Pick a fact about {config.CHANNEL_NICHE} that is well established and widely documented,
  that you are certain is correct, and that would surprise an Indian viewer. {config.PROFILES[config.PROFILE].get("angle", "")}
- The topic MUST belong to this channel's niche ({config.CHANNEL_NICHE}). A viewer who subscribed for that
  niche must recognise it at once; never borrow another niche's topic (bridges, dams or ships on a money
  channel, machines on an animal channel) just because it is visual.
- Visual first, within the niche: pick a topic whose key moments can be SHOWN with real footage of the thing in action
  (machines, vehicles, factories, construction, animals, nature, space launches, everyday objects in use).
  Avoid topics that are mostly abstract ideas, history without footage, or talking. Explain how it works
  with big, specific numbers (tonnes, km/h, crore, metres), like a short documentary, not a story.
- If a Google Trends India item below fits the niche and you know solid facts about it, you may use it:
{trends}
- Skip politics, religion, tragedies, crime, celebrity gossip, medical or financial advice, and anything
  that may have changed recently (prices, rankings, "latest" records) since you cannot check it.
- Do not repeat or closely resemble any past video:
{past}
- In the description's "Sources:" line, name the kind of source (e.g. NASA, ISRO, IEEE) instead of URLs."""


def research_topic(kind, video_format):
    trends_text, past = _context()
    length = "a 60-second YouTube Short" if kind == "short" else "a 7-8 minute YouTube video"

    prompt = f"""Today is {date.today():%d %B %Y}. You are the researcher for a Hindi YouTube channel called "{config.CHANNEL_NAME}".
Channel niche: {config.CHANNEL_NICHE}.

Pick ONE topic for {length} in the format "{video_format}".

Choose a topic Indian viewers are curious about right now. Use web search to check what is trending in India
(news, tech launches, science discoveries, viral questions). Google Trends India today:
{trends_text}

Rules:
- Stay inside the channel niche. Skip politics, religion, tragedies, crime, celebrity gossip, medical or financial advice.
- Do not repeat or closely resemble any past video:
{past}
- Only use facts you have verified from reliable sources in your searches.

Reply in English with:
TOPIC: <one line>
WHY NOW: <one line on why it is timely or evergreen>
FACTS: <8-15 verified bullet points with numbers, names and dates where relevant>
SOURCES: <the URLs you relied on>"""
    found = llm.research(prompt, paid_fallback=PAID_RESEARCH)
    if found:
        return found
    log.info("Free web research unavailable; choosing an evergreen topic from well-established facts")
    return short_brief(video_format).replace("for this Short", "for this long video")
