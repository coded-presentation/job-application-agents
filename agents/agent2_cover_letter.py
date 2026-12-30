"""Agent 2: write cover letter per role, suggest CV tweaks, wait for approval."""
import pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).parent))
from common import BASE, PROFILE, ask_llm
OUT = BASE/"cover_letters"; OUT.mkdir(exist_ok=True)
def run(job):
    letter = ask_llm(f"""Write a short cover letter (180 words) for {PROFILE['name']}.
Background: {PROFILE['summary']}
Role: {job['title']} at {job.get('company','')}
Job description: {job.get('description','')[:3000]}
Honest, no invented experience. Sign: {PROFILE['name']}, {PROFILE['phone']}, {PROFILE['email']}""")
    tweaks = ask_llm(f"""CV tweak suggestions (max 5 bullets) to match this job, only rewording existing experience, nothing invented.
Background: {PROFILE['summary']}
Job: {job['title']}: {job.get('description','')[:2000]}""", 400)
    path = OUT/(job['title'].replace('/','-')[:60]+".txt")
    path.write_text(letter+"\n\n--- CV TWEAKS (approval needed) ---\n"+tweaks, encoding="utf-8")
    print(f"\nSaved {path}\n{letter}\n")
    ok = input("Approve this cover letter + CV tweaks? [y/N] ").strip().lower()
    print("APPROVED" if ok=="y" else "Not approved - edit the file and re-run.")
    return ok=="y"
