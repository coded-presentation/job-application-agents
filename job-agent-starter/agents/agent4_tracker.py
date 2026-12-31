"""Agent 4: track applications, remind when to follow up (5-7 days)."""
import csv, datetime, pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).parent))
from common import BASE
def run():
    path = BASE/"applications.csv"
    if not path.exists():
        print("No applications.csv yet."); return
    today = datetime.date.today()
    due=[]
    for row in csv.DictReader(open(path, encoding="utf-8")):
        try: d = datetime.date.fromisoformat(row["date"])
        except Exception: continue
        age = (today-d).days
        if row.get("status","").startswith("submitted") and age>=5:
            due.append((age,row))
    if not due:
        print("No follow-ups due today."); return
    for age,row in sorted(due, reverse=True):
        print(f"⏰ FOLLOW UP ({age} days): {row['title']} at {row['company']} - {row['url']}")
if __name__ == "__main__":
    run()
