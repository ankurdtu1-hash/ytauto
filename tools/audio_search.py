"""python tools/audio_search.py  --  what commercially usable mantra / devotional audio exists (Openverse:
Freesound, Jamendo, Wikimedia Commons, ccMixter). Read-only research for the devotional channel; prints title,
length, licence, source and the page to check. Only licences that allow commercial use and modification."""
import sys
import time

import requests

sys.stdout.reconfigure(encoding="utf-8")
QUERIES = ["om namah shivaya", "shiva mantra", "hanuman chalisa", "hanuman", "gayatri mantra", "ganesh mantra",
           "ganesha", "vishnu mantra", "om namo narayanaya", "lakshmi", "durga", "shani", "surya mantra",
           "krishna", "hare krishna", "ram mantra", "mantra chant", "om chant", "vedic chant", "sanskrit chant",
           "bhajan", "aarti", "kirtan", "temple bells", "tanpura", "indian devotional", "meditation om"]
for q in sys.argv[1:] if sys.argv[1:] and not sys.argv[1].endswith(".json") else QUERIES:
    try:
        r = requests.get("https://api.openverse.org/v1/audio/", timeout=30, headers={"User-Agent": "ytauto-research"},
                         params={"q": q, "license_type": "commercial,modification", "page_size": 20})
        d = r.json()
    except Exception as e:
        print(f"== {q}: failed {str(e)[:100]}")
        continue
    print(f"== {q}: {d.get('result_count')} results")
    for x in d.get("results", []):
        print(f"  {round((x.get('duration') or 0) / 1000):5}s {x.get('license', ''):8} {x.get('source', ''):12} "
              f"{(x.get('title') or '')[:60]} | {(x.get('creator') or '')[:20]} | {x.get('foreign_landing_url', '')}")
    time.sleep(2)
