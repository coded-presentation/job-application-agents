"""Master orchestrator: runs all 5 agents in order.
  python orchestrate.py            # full daily run
  python orchestrate.py --meetups  # include meetup check (once)
Order: 4 Tracker reminders -> 1 Selector -> 2 Cover letters (approval)
       -> 5 Recruiters (approval) -> 3 Meetups (optional, once)
"""
import json, pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).parent/"agents"))
BASE = pathlib.Path(__file__).parent

print("=== Agent 4: Follow-up tracker ===")
import agent4_tracker; agent4_tracker.run()

jobs_path = BASE/"jobs.json"
if jobs_path.exists():
    jobs = json.loads(jobs_path.read_text(encoding="utf-8"))
    print(f"\n=== Agent 1: Selector ({len(jobs)} jobs) ===")
    import agent1_selector
    selected = agent1_selector.run(jobs)
    import agent2_cover_letter, agent5_recruiters
    for job in selected:
        if '"fit": true' in job["verdict"] or '"fit":true' in job["verdict"]:
            print(f"\n=== Agent 2: Cover letter - {job['title']} ===")
            if agent2_cover_letter.run(job):
                print(f"\n=== Agent 5: Recruiter outreach - {job['title']} ===")
                agent5_recruiters.run(job)
else:
    print("\nNo jobs.json yet - run agent.py first to collect jobs.")

if "--meetups" in sys.argv:
    print("\n=== Agent 3: Meetups (one check) ===")
    import agent3_meetups
    seen_path = BASE/"meetups_seen.json"
    seen = set(json.loads(seen_path.read_text())) if seen_path.exists() else set()
    for ev in agent3_meetups.fetch():
        if ev["title"] not in seen:
            seen.add(ev["title"]); print(f"🔔 NEW MEETUP: {ev['title']} - {ev['source']}")
    seen_path.write_text(json.dumps(sorted(seen)))
print("\nDone. Daily: run agent.py (collect+apply), then python orchestrate.py --meetups")
