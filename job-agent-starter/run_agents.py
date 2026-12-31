"""Run the 5 agents. Usage:
  python run_agents.py tracker
  python run_agents.py meetups
  python run_agents.py pipeline jobs.json   # selector -> cover letter -> recruiter
jobs.json: [{"title": "...", "company": "...", "url": "...", "description": "..."}]
"""
import json, pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).parent/"agents"))
cmd = sys.argv[1] if len(sys.argv)>1 else "help"
if cmd=="tracker":
    import agent4_tracker; agent4_tracker.run()
elif cmd=="meetups":
    import agent3_meetups; agent3_meetups.run()
elif cmd=="pipeline":
    jobs = json.loads(pathlib.Path(sys.argv[2]).read_text(encoding="utf-8"))
    import agent1_selector, agent2_cover_letter, agent5_recruiters
    selected = agent1_selector.run(jobs)
    for job in selected:
        if '"fit": true' in job["verdict"] or '"fit":true' in job["verdict"]:
            if agent2_cover_letter.run(job):
                agent5_recruiters.run(job)
else:
    print(__doc__)
