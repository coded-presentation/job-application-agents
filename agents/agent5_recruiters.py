"""Agent 5: find recruiters behind jobs, draft cold outreach (approval before sending)."""
import pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).parent))
from common import BASE, PROFILE, ask_llm
OUT = BASE/"outreach_drafts"; OUT.mkdir(exist_ok=True)
def run(job):
    leads = ask_llm(f"""Job: {job['title']} at {job.get('company','')} ({job.get('url','')})
List where to find the recruiter/HR for this company: likely LinkedIn search terms, careers email patterns (careers@, hr@, jobs@ domain), and the exact LinkedIn people-search query to use. Do not invent a person's name or email.""", 500)
    draft = ask_llm(f"""Write a cold outreach message (90 words) from {PROFILE['name']} to a recruiter about: {job['title']} at {job.get('company','')}.
Background: {PROFILE['summary']}
Mention CV attached, available immediately, based in Dubai. No invented experience.""", 400)
    path = OUT/(job.get('company','company').replace('/','-')[:50]+".txt")
    path.write_text("WHERE TO FIND RECRUITER:\n"+leads+"\n\nDRAFT:\n"+draft, encoding="utf-8")
    print(f"\nSaved {path}\n{leads}\n\n{draft}\n")
    ok = input("Approve sending this outreach (you send it manually)? [y/N] ").strip().lower()
    print("APPROVED - send from LinkedIn/email with CV attached." if ok=="y" else "Held.")
    return ok=="y"
