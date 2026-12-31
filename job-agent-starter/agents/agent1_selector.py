"""Agent 1: select jobs that fit the CV, log to Google Sheet (via CSV import / Sheets API stub)."""
import csv, pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).parent))
from common import BASE, PROFILE, ask_llm
OUT = BASE/"selected_jobs.csv"
def run(jobs):
    """jobs: list of dicts {title, company, url, description}"""
    rows=[]
    for j in jobs:
        verdict = ask_llm(f"""Candidate: {PROFILE['name']}, {PROFILE['summary']}
Job: {j['title']} at {j.get('company','')}
Description: {j.get('description','')[:3000]}
Reply ONLY JSON: {{"fit": true/false, "score": 0-100, "category": "admin|sales|soc", "reason": "one line"}}""", 200)
        print(j['title'], "->", verdict)
        rows.append({**j, "verdict": verdict})
    with open(OUT, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["title","company","url","verdict"])
        if f.tell()==0: w.writeheader()
        for r in rows: w.writerow({k:r.get(k,"") for k in ["title","company","url","verdict"]})
    print(f"Logged {len(rows)} to {OUT} (import this CSV into Google Sheets, or wire Sheets API with a service account).")
    return rows
if __name__ == "__main__":
    print("Import run(jobs) from orchestrator, or feed jobs.json")
