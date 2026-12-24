"""Turn a research brief into a Hindi script plus YouTube metadata."""
import logging
import re

from . import config, history, llm, performance

log = logging.getLogger("ytauto")

# Ten opening-line types for Shorts (from DecodingYT's Shorts hook skill, Dec 2026). Rotated so the channel does
# not open every Short the same way; history records which one each Short used, for the analytics to compare.
HOOK_TYPES = ["shock_number", "contrarian", "curiosity_gap", "fear_warning", "listicle", "scroll_interrupt",
              "outcome", "time_sensitive", "story_moment", "what_if"]
HOOK_HELP = """  shock_number: the biggest number first ("सौ टन का पत्थर, बिना क्रेन के!")
  contrarian: overturns what everyone believes ("गिरगिट छुपने के लिए रंग नहीं बदलता।")
  curiosity_gap: a question the viewer cannot answer yet ("ये पुल पानी में डूबा क्यों नहीं?")
  fear_warning: a real risk or loss ("ये गलती की तो फ़ोन की बैटरी खत्म।")
  listicle: a small count promised ("तीन बातें जो इस मशीन को खास बनाती हैं।")
  scroll_interrupt: speaks to a specific viewer ("अगर आप क्रिकेट फैन हो, तो रुको।")
  outcome: the result first, then how ("दो रुपये से दो हज़ार करोड़ तक।")
  time_sensitive: why it matters now ("दो हज़ार छब्बीस का सबसे बड़ा रिकॉर्ड।")
  story_moment: drops into the dramatic moment of a true story ("आखिरी गेंद, पाँच रन चाहिए थे।")
  what_if: an imagined scenario ("अगर ये केबल टूट जाए तो?")"""
# Phrases that make narration sound machine-written or slow (Thinkverse AI course, Dec 2026, adapted to Hindi).
BANNED = ["दोस्तों", "आज हम बात करेंगे", "इस वीडियो में", "क्या आप जानते हैं", "तो चलिए शुरू करते हैं",
          "आइए जानते हैं", "बने रहिए", "वीडियो को अंत तक देखें", "आपको जानकर हैरानी होगी"]

SCHEMA = {
    "type": "object",
    "properties": {
        "title_options": {"type": "array", "items": {"type": "string"}},
        "title": {"type": "string"},
        "description": {"type": "string"},
        "tags": {"type": "array", "items": {"type": "string"}},
        "hashtags": {"type": "array", "items": {"type": "string"}},
        "hook_type": {"type": "string", "enum": HOOK_TYPES},
        "thumbnail_text": {"type": "string"},
        "cover_prompt": {"type": "string"},
        "cover_tagline": {"type": "string"},
        "scenes": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "narration": {"type": "string"},
                    "footage_queries": {"type": "array", "items": {"type": "string"}},
                    "image_prompt": {"type": "string"},
                },
                "required": ["narration", "footage_queries", "image_prompt"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["title_options", "title", "description", "tags", "hashtags", "hook_type", "thumbnail_text", "cover_prompt", "cover_tagline", "scenes"],
    "additionalProperties": False,
}

# Built on the channel's reference prompts ("refer prompt" folder): elite strategist/producer,
# optimise click-through rate and audience retention, hooks, storytelling structure, CTA.
SYSTEM = f"""You are an elite YouTube content strategist and video producer for "{config.CHANNEL_NAME}",
a faceless Hindi channel ({config.CHANNEL_NICHE}). Every script you write is engineered for two numbers:
click-through rate (the title and thumbnail make people tap) and audience retention (they watch to the end).

Retention craft you always apply:
- Hook in the first 2 seconds: a shocking fact, a bold claim or a "what if" that opens a curiosity gap.
- Never slow down: one idea per sentence, short punchy sentences, no filler, no greetings. Never use these
  stock phrases (they sound machine-written and make people swipe): {", ".join(BANNED)}.
- Keep an open loop running ("लेकिन असली वजह इससे भी अजीब है...") and pay it off near the end.
- Pattern interrupt every few sentences: a surprising number, a comparison, a direct question to the viewer.
- End on the strongest payoff, then one short call to action.

Voice: a fast, excited, friendly narrator talking to a friend in everyday Hindi (Devanagari), keeping common
English words (phone, internet, AI, battery) in English the way people actually speak.

Accuracy is non-negotiable: every claim comes from the research brief or, when there is no research, is a
well-established fact you are certain of. Never invent numbers. Curiosity, yes; clickbait lies, never."""

VISUALS = """- footage_queries: 3 English stock-footage searches for THIS sentence, most specific first, e.g.
  ["tv remote infrared light", "remote control closeup", "living room television"].
  Describe what should literally be ON SCREEN while this sentence is spoken: concrete, filmable nouns
  (objects, places, actions), 1-3 words each. Best is the real thing IN ACTION, the way stock video is
  tagged: thing + action, e.g. "excavator digging rock", "bullet train passing", "ship launching sea",
  "tiger running", "molten steel pouring". Moving footage of the actual subject keeps viewers watching. The visual must match the words being spoken, so a viewer
  with the sound off still follows. No abstract ideas, no brand logos.
  When the sentence is about a real, named person (actor, cricketer, scientist), place or event, the FIRST
  query must be just that exact full name in English, e.g. ["Ranbir Kapoor", "film shooting set", "cinema audience"].
  Those are searched in freely licensed photo libraries (Wikimedia Commons); the other two stay generic as a backup.
  Never ask for movie posters, film stills, trailers, match broadcasts or news photos: they are copyrighted.
- image_prompt: one English sentence (max 35 words) describing an illustration that shows THIS sentence,
  for an AI image generator. Concrete scene, subject, setting, mood. Generic people only: never a real
  person's name or likeness, no text, letters, numbers, logos, flags or religious symbols in the image."""
if config.DEVOTIONAL:  # the devotional channel shows the deities themselves, respectfully, as traditional art
    VISUALS = VISUALS.replace("Generic people only", "Hindu deities may be shown as respectful traditional "
                              "devotional art (correct form, vahan and colours); otherwise generic people only").replace(
        "logos, flags or religious symbols in the image", "logos or flags in the image") + (
        "\n- Devotional channel: stock footage cannot find a specific deity, so footage_queries stay generic "
        "(\"temple aarti diya\", \"temple bells\", \"sunrise river ghat\", \"marigold flowers\") and never name a deity; "
        "the deity is shown by image_prompt, which must name the deity and their traditional form exactly "
        "(e.g. \"Lord Hanuman, orange-red body, mace, devotional painting\"). Scene 1's image_prompt is always the deity.")


def write_script(kind, video_format, brief):
    fmt = config.FORMATS[kind]
    min_words = config.SHORT_MIN_WORDS if kind == "short" else MIN_WORDS[kind]
    if kind == "short":
        recent_hooks = [i.get("hook_type") for i in history.load() if i.get("kind") == kind and i.get("hook_type")][-3:]
        best_hooks = performance.preferred_hooks(kind, HOOK_TYPES, recent_hooks)
        structure = (
            "Choose the hook_type that fits this story best from these (do not reuse "
            f"{', '.join(recent_hooks) or 'none'}, used by the last Shorts), and write scene 1 in that style"
            + (f" (on this channel {', '.join(best_hooks)} have worked best: prefer them when they fit)" if best_hooks else "")
            + ":\n"
            f"{HOOK_HELP}\n  "
            "Scene 1 is the hook and decides everything (most viewers swipe within 2 seconds): max 8 words, built "
            "on the most surprising part of the video, said straight away, no build-up, no 'kya aap "
            "jaante hain'. Its footage query is the most dramatic moving shot of the subject. Middle scenes deliver "
            "fast facts with an open loop and ONE twist the viewer does not expect. Cut every word that does not add "
            "a new fact: the whole Short must be watched to the end. Last scene: the payoff, ending "
            "with a half-sentence that flows straight back into scene 1's first words, so when the Short replays it "
            "sounds like one continuous sentence (viewers rewatch without noticing). Put a one-line question that "
            "makes people comment as the FIRST line of the description instead. No 'like and subscribe'."
        )
    else:
        structure = (
            "Open with a 10-second hook and a one-line promise of what the viewer will get. Build the body as a "
            "story in clear sections, each ending with a mini cliffhanger into the next. Put a strong curiosity "
            "hook at the midpoint. End with the biggest payoff, a 2-line recap and a natural call to subscribe."
        )

    prompt = f"""Write a Hindi YouTube {kind} in the format "{video_format}" based on this brief:

{brief}

Script rules:
- Total narration: {fmt['words']}, split into {fmt['scenes']} scenes. {fmt['scene_rule']}
- {structure}
- Narration is written exactly as it should be spoken by a Hindi text-to-speech voice: Devanagari only,
  numbers written as words where natural, no emojis, no stage directions, no brackets.
{VISUALS}

Metadata rules (optimise click-through rate):
- title_options: first brainstorm 5 different titles, each built on a different trigger: curiosity gap,
  shock number, "forbidden"/little-known knowledge, comparison/status, fear of missing out. All follow the
  title rules below and stay honest.
- title: the strongest of title_options (the one a scrolling Indian viewer would tap first). Hinglish in Roman (English) letters, never Devanagari; 45-75 characters. Formula used by the biggest
  Hindi fact channels: ONE fitting emoji first, then a specific big number from the facts (tonnes, km/h, crore,
  years, records) when there is one, then a "kaise/kyu/kya" question or a bold claim, ending with "😱" or "?",
  e.g. "🚄 350 km/h ki train! 2.5 ghante ka safar 68 minute mein 😱", "🐦 Kauwa aapki shakal 5 saal yaad rakhta hai? 😱".
  Front-load the most surprising part. Stay honest. Never promise photos, videos, leaks, "exclusive" or "unseen" footage: the video only
  shows stock visuals.
- description: first line repeats the hook; then 3-4 Hindi lines summarising the video (name the key things,
  numbers and places, since search reads them); then a blank line and "Keywords:" followed by 15-20 search
  phrases, one per line (Hindi, Hinglish and English mix, specific to this video first, then the niche); then a
  "Sources:" line;
  then this disclosure on its own line: "इस वीडियो में AI voice, AI images और stock footage (Pixabay, Pexels, NASA, Openverse, Wikimedia Commons) का इस्तेमाल किया गया है।"
- tags: 15-20 specific search phrases people actually type (names of the exact things in the video first, then
  broader niche phrases), in Hindi, Hinglish and English; together under 450 characters.
- hashtags: 10-15 hashtags starting with #, the first three the most important (YouTube shows them above the
  title), specific to the video and the niche,{' and include #Shorts' if kind == 'short' else ''}.
- thumbnail_text: the big headline shown on the video's first frame, in Hindi (Devanagari), 2-5 words (max 24
  characters), like the top Hindi channels: a shocking number, a bold claim or a "kaise?" question that teases the
  payoff without giving it away, e.g. "21 छक्के!", "ज़हर से बचा कैसे?", "दो रुपये से करोड़ों तक!".
  English words people use stay in Devanagari spelling (मेट्रो, ट्रेन). Honest: it must match what the video says.
  It sits right next to the title, so it must ADD something the title does not say (a different number, the
  twist, the stakes): never repeat the title's words.
- cover_tagline: the attractive hook line on a yellow ribbon at the bottom of the cover: 3-6 Hindi words in
  Devanagari, emotional and curious, ending in "!" or "?", that makes people NEED to watch and does not
  repeat thumbnail_text, e.g. "सच जानकर हिल जाओगे!", "ये किसी ने सोचा भी नहीं था!". Honest: no promise the
  video does not keep. (Only the YouTube title stays in Roman letters.)
- cover_prompt: one English sentence (max 40 words) for an AI image generator: the scroll-stopping cover
  image of this video. One big, clear subject filling the frame, close-up, dramatic lighting, bold
  saturated colours, strong contrast, a sense of drama or wonder; a generic person with a strong
  emotion (shocked, amazed) when it fits. Generic people only: never a real person's name or likeness.
  If the video is about a real, named person, show NO person who could be mistaken for them: show the
  setting or objects instead (stadium under floodlights, cricket ball and bat, trophy, film camera, phone).
  No text, letters, numbers, brand logos, flags or religious symbols anywhere, including on clothing."""
    if config.DEVOTIONAL:
        prompt = prompt.replace("No text, letters, numbers, brand logos, flags or religious symbols anywhere",
                                "The deity of the video as a majestic, respectful traditional devotional painting. "
                                "No text, letters, numbers, brand logos or flags anywhere")
    effort = "low" if kind == "short" else "medium"
    script = llm.structured(prompt, SCHEMA, system=SYSTEM, effort=effort)
    def roman(script):  # the channel's titles are Hinglish in Roman letters; also the repeat check reads Roman words
        if re.search(r"[ऀ-ॿ]", script["title"]):
            log.warning("Title is in Devanagari; asking for a Roman-letter title")
            fixed = llm.structured(f"Rewrite this YouTube title in Hinglish using Roman (English) letters only, keeping "
                                   f"the emoji, numbers and meaning, 45-75 characters: {script['title']}",
                                   {"type": "object", "properties": {"title": {"type": "string"}}, "required": ["title"],
                                    "additionalProperties": False}, effort="low")
            if fixed.get("title") and not re.search(r"[ऀ-ॿ]", fixed["title"]):
                script["title"] = fixed["title"]
        return script

    script = roman(script)
    rejected = []
    for _ in range(3):  # hard check: never the same topic twice (checked on the final Roman title)
        repeat = history.similar_title(script["title"])
        if not repeat:
            break
        log.warning("Topic repeats a past video (%s); asking for a different topic", repeat)
        rejected.append(f'"{script["title"]}" (repeats "{repeat}")')
        script = roman(llm.structured(prompt + "\n\nIMPORTANT: these topics were already covered, so choose a completely "
                                      "different subject (a different place, animal, brand, person or machine):\n"
                                      + "\n".join(rejected), SCHEMA, system=SYSTEM, effort=effort))
    else:
        if history.similar_title(script["title"]):
            raise RuntimeError("Could not find a topic that is not a repeat; skipping today rather than duplicating")
    words = sum(len(s["narration"].split()) for s in script["scenes"])
    if words < min_words:
        log.warning("Script has only %d words; asking for a longer one", words)
        longer = llm.structured(prompt + f"\n\nIMPORTANT: your last draft had only {words} words of narration. "
                                f"Write {fmt['words']}, in {fmt['scenes']} scenes. Keep exactly the same topic and this title: "
                                f"{script['title']}", SCHEMA, system=SYSTEM, effort=effort)
        longer["title"] = script["title"]  # the redraft must not slip in a new (unchecked) topic
        if sum(len(s["narration"].split()) for s in longer["scenes"]) > words:
            script = longer
    return script


MIN_WORDS = {"short": 65, "long": 800}
