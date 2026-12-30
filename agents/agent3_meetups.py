"""Agent 3: find meetups/networking events in Dubai, notify on new ones."""
import json, pathlib, sys, time
import requests
sys.path.insert(0, str(pathlib.Path(__file__).parent))
from common import BASE
SEEN = BASE/"meetups_seen.json"
def fetch():
    # Public Eventbrite/Meetup search pages (no key). Replace with APIs if you get keys.
    urls = ["https://www.meetup.com/find/?location=Dubai&source=EVENTS",
            "https://www.eventbrite.com/d/united-arab-emirates--dubai/networking/"]
    found=[]
    for u in urls:
        try:
            html = requests.get(u, headers={"User-Agent":"Mozilla/5.0"}, timeout=30).text
            import re
            for title in re.findall(r'"name":"([^"]{10,90})"', html)[:40]:
                found.append({"title":title, "source":u})
        except Exception as e:
            print(u, e)
    return found
def run(check_every_hours=6):
    seen = set(json.loads(SEEN.read_text())) if SEEN.exists() else set()
    while True:
        for ev in fetch():
            if ev["title"] not in seen:
                seen.add(ev["title"])
                print(f"\n🔔 NEW MEETUP: {ev['title']}\n   {ev['source']}")
        SEEN.write_text(json.dumps(sorted(seen)))
        print(f"Checked. Next check in {check_every_hours}h. Ctrl+C to stop.")
        time.sleep(check_every_hours*3600)
if __name__ == "__main__":
    run()
