"""Local job application agent starter.

Flow: read job URLs from jobs.txt -> open each in a persistent Chromium
profile (you log in once, manually) -> local llama.cpp model classifies fit ->
hard skip rules -> you approve -> agent tries generic form fill + CV upload ->
you confirm submit -> logged to applications.csv, URL saved to applied.txt.

Nothing is submitted without your Enter key. No passwords are stored here.
"""
import argparse
import csv
import json
import re
import sys
import time
from datetime import date
from pathlib import Path

import os
import requests
from playwright.sync_api import sync_playwright

SHEET_WEBHOOK = "https://script.google.com/macros/s/AKfycbxfuyPh3MjLc7u49jB4Sl5LCT_9OwTKtUNmOGoNyZAEb473o2tSHLu-kSINZsluxLL_/exec"
BASE = Path(__file__).parent
PROFILE = json.loads((BASE / "profile.json").read_text(encoding="utf-8"))
LLAMA_URL = "http://localhost:8081/v1/chat/completions"
MODEL = "qwen3-8b"  # llama.cpp server model name


def load_lines(name):
    p = BASE / name
    if not p.exists():
        return []
    return [l.strip() for l in p.read_text(encoding="utf-8").splitlines()
            if l.strip() and not l.strip().startswith("#")]
            
def click_human_checkbox(page):
    for frame in page.frames:
        try:
            box = frame.locator('input[type="checkbox"][aria-label="Verify you are human"]').first
            if box.is_visible(timeout=1500):
                box.check(timeout=3000)
                print("  Human checkbox clicked.")
                page.wait_for_timeout(3000)
                return
        except Exception:
            pass

def hard_skip(text):
    low = text.lower()
    for kw in PROFILE["skip_keywords"]:
        if kw in low:
            return kw
    return None

def find_contact(text):
    text = text or ""
    email_match = re.search(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", text)
    phone_match = re.search(r"(?:\+971|00971|0)?\s?5\d[\s-]?\d{3}[\s-]?\d{4}", text)
    email = email_match.group(0) if email_match else ""
    phone = phone_match.group(0) if phone_match else ""
    return email, phone


def extract_job_details(text):
    text = text or ""
    email, phone = find_contact(text)

    salary = ""
    clean = re.sub(r"(\d)\s*\n\s*,\s*(\d)", r"\1,\2", text)
    for pattern in [
        r"(?:salary|ctc|pay|compensation)[^\n]{0,40}?(?:AED|USD|\$)?\s?[\d,]+(?:\.\d+)?\s?[kK]?(?:\s?[-–]\s?[\d,]+(?:\.\d+)?\s?[kK]?)?\s?(?:per month|/month|monthly|per year|/year|annually|p\.a\.)?",
        r"(?:AED|USD|\$)\s?[\d,]+(?:\.\d+)?\s?[kK]?(?:\s?[-–]\s?(?:AED|USD|\$)?\s?[\d,]+(?:\.\d+)?\s?[kK]?)?\s?(?:per month|/month|monthly|per year|/year|annually)?",
    ]:
        m = re.search(r"\d[\d,]*(?:\.\d+)?", salary or "")
        if m:
            salary = re.sub(r"\s+", " ", m.group(0)).strip()
            break

    whatsapp = ""
    m = re.search(r"(?:wa\.me/|whatsapp[^\d+]{0,15})(\+?\d[\d\s-]{7,}\d)", text, re.I)
    if m:
        whatsapp = m.group(1).strip()

    linkedin = ""
    m = re.search(r"(?:https?://)?(?:www\.)?linkedin\.com/(?:in|company)/[A-Za-z0-9\-_%]+", text, re.I)
    if m:
        linkedin = m.group(0)

    return {"salary": salary, "email": email, "phone": phone,
            "whatsapp": whatsapp, "linkedin": linkedin}

def click_return_home(page):
    try:
        btn = page.locator("#returnHome").first
        if btn.is_visible(timeout=2000):
            btn.click(timeout=3000)
            print("  Return home clicked.")
            page.wait_for_timeout(3000)
    except Exception:
        pass

def classify(title, text):
    """Rule-based screening; local model only extracts company name."""
    details = extract_job_details(text)
    hay = (title + " " + (text or "")[:6000]).lower()

    hard_skip = [
        "female only", "female candidate", "arabic mandatory",
        "arabic speaker required", "arabic required",
        "uae national only", "uae nationals only", "emirati only", "emiratis only",
        "driving licence mandatory", "driving license mandatory",
        "valid uae driving licence required", "valid uae driving license required",
        "commission only",
    ]
    for phrase in hard_skip:
        if phrase in hay:
            return {"fit": False, "category": "other", "company": "", "domain": "",
                    "reason": f"skip: {phrase}", **details}

    title_l = title.lower()
    if any(k in title_l for k in ["executive assistant", "personal assistant", "admin", "secretary", "receptionist", "front desk", "office assistant", "office administrator"]):
        category = "admin"
    elif any(k in title_l for k in ["sales", "business development", "account executive", "telesales", "b2b", "relationship manager", "client acquisition"]):
        category = "sales"
    elif any(k in title_l for k in ["soc", "security analyst", "cyber", "grc", "incident response", "cloud security", "it support", "help desk", "network analyst", "iam", "identity and access", "quality engineer", "qa engineer", "software tester"]):
        category = "soc"
    else:
        return {"fit": False, "category": "other", "company": "", "domain": "",
                "reason": "title does not match target roles", **details}

    company = ""
    try:
        prompt = (
            "Extract only the hiring company name from this job post. "
            'Return ONLY JSON like {"company": "Name"}. '
            "If unknown, use empty string.\n"
            f"Title: {title}\nText: {(text or '')[:1000]}"
        )
        r = requests.post(LLAMA_URL, json={
            "model": MODEL, "temperature": 0, "max_tokens": 40,
            "response_format": {"type": "json_object"},
            "messages": [{"role": "user", "content": prompt}],
        }, timeout=120)
        company = json.loads(r.json()["choices"][0]["message"]["content"]).get("company", "")
    except Exception:
        pass

    return {"fit": True, "category": category, "company": company, "domain": "",
            "reason": f"title matches {category}", **details}

def log_application(url, title, company, category, status, email="", phone="", linkedin=""):
    f = BASE / "applications.csv"
    new = not f.exists()
    with f.open("a", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        if new:
            w.writerow(["date", "platform", "title", "company", "category", "status", "url"])
        platform = re.sub(r"https?://(www\.)?", "", url).split("/")[0]
        w.writerow([date.today().isoformat(), platform, title, company, category, status, url])
    send_to_sheet(url, title, company, category, status, email, phone, linkedin)

def try_fill(page, category):
    """Best-effort generic fill."""
    fields = {
        "name": PROFILE["name"], "full name": PROFILE["name"],
        "email": PROFILE["email"], "phone": PROFILE["phone"],
        "mobile": PROFILE["phone"], "location": PROFILE["location"],
        "city": PROFILE["location"],
        "expected salary": str(PROFILE["expected_salary_aed"]),
        "current salary": str(PROFILE["current_salary_aed"]),
        "notice": PROFILE["notice_period"],
    }
    for label, value in fields.items():
        try:
            page.get_by_label(re.compile(label, re.I)).first.fill(value, timeout=800)
        except Exception:
            pass
    cv = BASE / PROFILE["cvs"].get(category, PROFILE["cvs"]["admin"])
    if cv.exists():
        try:
            page.locator("input[type=file]").first.set_input_files(str(cv), timeout=1500)
            print(f"  CV uploaded: {cv.name}")
        except Exception:
            print("  No file input found - upload CV manually if asked.")
    else:
        print(f"  CV missing at {cv} - put your PDFs in the cvs/ folder.")
        
def collect_urls(page, query, location, pages):
    """Collect fresh Indeed Easy Apply job URLs from search results."""
    found = []
    for pg in range(pages):
        start = pg * 10
        url = (f"https://ae.indeed.com/jobs?q={query.replace(' ', '+')}"
               f"&l={location.replace(' ', '+')}&start={start}"
               f"&sort=date&fromage=14&iafilter=1")
        print(f"Collecting page {pg+1}: {url}")
        page.goto(url, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(5000)
        page.keyboard.press("Escape")

        for _ in range(6):
            page.mouse.wheel(0, 1200)
            page.wait_for_timeout(800)

        hrefs = []
        for attempt in range(3):
            try:
                page.wait_for_load_state("domcontentloaded", timeout=30000)
                page.wait_for_timeout(2000)
                hrefs = page.evaluate("""() => {
                    const out = new Set();
                    document.querySelectorAll('a[href], [data-jk]').forEach(e => {
                        if (e.href) out.add(e.href);
                        const jk = e.getAttribute('data-jk');
                        if (jk) out.add(jk);
                    });
                    const html = document.documentElement.innerHTML;
                    (html.match(/jk=[a-f0-9]{16}/g) || []).forEach(x => out.add(x));
                    (html.match(/data-jk="[a-f0-9]{16}"/g) || []).forEach(x => out.add(x));
                    return Array.from(out);
                }""")
                break
            except Exception:
                print(" Page badal gaya, dobara try kar raha hai...")
                page.wait_for_timeout(3000)

        for h in hrefs:
            m = re.search(r"jk=([a-f0-9]{16})", h) or re.fullmatch(r"([a-f0-9]{16})", h.strip())
            if m:
                u = f"https://ae.indeed.com/viewjob?jk={m.group(1)}"
                if u not in found:
                    found.append(u)
        print(f"  total collected so far: {len(found)}")
        time.sleep(3)
    return found

def historical_answer(question):
    """Answer from answers.json - Karan's historical screening Q&A."""
    q = question.lower()
    try:
        rules = json.loads((BASE / "answers.json").read_text(encoding="utf-8"))["rules"]
    except Exception:
        return None
    for rule in rules:
        if any(k in q for k in rule["match"]):
            return rule["answer"]
    return None

def get_salary_from_page(page):
    selector = "#root > div > div > div > div.css-g5y9jx.r-13awgt0 > div > div > div > div > div > div > div > div.css-g5y9jx.r-14lw9ot.r-13g33dw.r-1ygmrgt.r-gtdqiz.r-ipm5af.r-1wpzndr.r-1g40b8q.r-1abdc3e.r-1lg4w6u.r-9aemit.r-gy4na3.r-p1pxzi > div:nth-child(3)"
    try:
        text = page.locator(selector).first.inner_text(timeout=2000)
        if re.search(r"AED|USD|\$", text):
            return re.sub(r"\s+", " ", text).strip()
    except Exception:
        pass
    return ""

def fill_screening(page):
    """Fill visible screening questions from historical Q&A."""
    filled = 0
    # text inputs / textareas with nearby question text
    fields = page.locator("input[type=text], input[type=number], textarea, select")
    for i in range(fields.count()):
        try:
            el = fields.nth(i)
            if not el.is_visible():
                continue
            label = el.evaluate("""e => {
                let t = e.getAttribute('aria-label') || e.placeholder || '';
                let l = e.id && document.querySelector(`label[for="${e.id}"]`);
                if (l) t += ' ' + l.innerText;
                let p = e.closest('div,fieldset,li');
                if (p) t += ' ' + p.innerText.slice(0,300);
                return t; }""")
            ans = historical_answer(label or "")
            if not ans:
                continue
            tag = el.evaluate("e => e.tagName")
            if tag == "SELECT":
                try: el.select_option(label=ans)
                except Exception: continue
            elif not el.input_value():
                el.fill(ans)
            filled += 1
            print(f"  Q&A filled: {label.strip()[:60]} -> {ans[:40]}")
        except Exception:
            continue
    # radio / checkbox groups: click option matching the answer
    groups = page.locator("fieldset, div[role=radiogroup]")
    for i in range(groups.count()):
        try:
            g = groups.nth(i)
            qtext = g.inner_text()[:500]
            ans = historical_answer(qtext)
            if not ans or len(ans) > 30:
                continue
            opt = g.get_by_label(ans, exact=False).first
            opt.click(timeout=1000)
            filled += 1
            print(f"  Q&A chose: {ans} for {qtext.strip()[:60]}")
        except Exception:
            continue
    return filled


def _dump_job(title, url, text):
    """Save scanned job for the 5-agent pipeline (jobs.json)."""
    path = BASE / "jobs.json"
    try:
        jobs = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        jobs = []
    if url not in [j.get("url") for j in jobs]:
        jobs.append({"title": title, "company": "", "url": url,
                     "description": text[:4000]})
        path.write_text(json.dumps(jobs, indent=2), encoding="utf-8")

def send_to_sheet(url, title, company, category, status, email="", phone="", linkedin="", salary="", whatsapp=""):
    if not status.lower().startswith(("applied", "submitted", "success")):
        return
    salary_aed = ""
    salary_usd = ""
    m = re.search(r"[\d,]+(?:\.\d+)?", salary or "")
    if m:
        amount = float(m.group(0).replace(",", ""))
        if "usd" in salary.lower() or "$" in salary:
            salary_usd = round(amount, 2)
            
        else: 
            salary_aed = round(amount, 2)
    payload = {
        "company": company, "role": title, "title": title, "job_title": title,
        "category": category, "type": category, "status": status,
        "date": date.today().isoformat(), "date_applied": date.today().isoformat(),
        "platform": "Indeed", "link": url, "url": url, "job_link": url,
        "email": email, "phone": str(phone), "linkedin": linkedin,
        "salary": salary, "ctc": salary, "whatsapp": whatsapp,
        "salary_aed": salary_aed, "ctc_aed": salary_aed,
        "salary_ctc_aed": salary_aed, "Salary CTC (AED)": salary_aed,
        "salary_usd": salary_usd, "ctc_usd": salary_usd, "CTC (USD)": salary_usd,
    }
    try:
        r = requests.post(SHEET_WEBHOOK, json=payload, timeout=30)
        print(f"  Sheet: {r.status_code} {r.text[:120]}")
    except Exception as e:
        print(f"  Sheet error: {e}")

def log_application(url, title, company, category, status, email="", phone="", linkedin="", salary="", whatsapp=""):
    f = BASE / "applications.csv"
    new = not f.exists()
    with f.open("a", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        if new:
            w.writerow(["date", "platform", "title", "company", "category", "status", "url"])
        platform = re.sub(r"https?://(www\.)?", "", url).split("/")[0]
        w.writerow([date.today().isoformat(), platform, title, company, category, status, url])
    send_to_sheet(url, title, company, category, status, email, phone, linkedin, salary, whatsapp)
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--query", default="", help="Indeed search, e.g. 'administrative assistant'")
    ap.add_argument("--location", default="Dubai")
    ap.add_argument("--pages", type=int, default=5)
    ap.add_argument("--limit", type=int, default=50)
    args = ap.parse_args()
    urls = load_lines("jobs.txt")
    applied = set(load_lines("applied.txt"))
    todo = [u for u in urls if u not in applied]
    if not todo and not args.query:
        print("No new URLs. Paste job links into jobs.txt or use --query.")
        return
    print(f"{len(todo)} job(s) to review. Browser opens - log in if asked.")
    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(
            str(BASE / "agent-chrome-profile"), headless=False, channel="chrome",
            args=["--profile-directory=Profile 3", "--disable-blink-features=AutomationControlled"],
            ignore_default_args=["--enable-automation"],
            viewport={"width": 1400, "height": 900})
        page = ctx.new_page()
        if args.query:
            collected = collect_urls(page, args.query, args.location, args.pages)
            todo = [u for u in collected if u not in applied][:args.limit]
            print(f"{len(todo)} new job(s) after removing already-applied.")
        for url in todo:
            if any(fake in url for fake in ["abcdef0123456789", "456789abcdef0123", "0123456789abcdef"]):
                print(f"\n=== {url}\n SKIP (example/fake job id)")
                continue
            print(f"\n=== {url}")
            try:
                page.goto(url, wait_until="commit", timeout=60000)
            except Exception as e:
                print(f" goto error: {e}")
            print(f" landed on: {page.url}")
            page.wait_for_timeout(5000)
            page.keyboard.press("Escape")
            for label in ["Close", "Dismiss", "No thanks"]:
                try:
                    page.get_by_role("button", name=label).first.click(timeout=800)
                except Exception:
                    pass
            page.wait_for_timeout(1500)
            if "sign in" in page.inner_text("body")[:2000].lower():
                input(" Login page dikh raha hai - browser me login karke Enter dabao...")
                page.wait_for_timeout(3000)
            title = page.title()
            text = page.inner_text("body")[:8000]
            if "can't find this page" in text.lower() or "job not found" in text.lower():
                print(" SKIP (job page not found / closed)")
                log_application(url, title, "", "", "skipped: not found")
                continue

            skip = hard_skip(text)
            if skip:
                print(f" SKIP (rule: {skip})")
                log_application(url, title, "", "", f"skipped: {skip}")
                continue

            verdict = classify(title, text)
            if verdict is None:
                break
            print(f" Model: fit={verdict.get('fit')} category={verdict.get('category')} "
                f"company={verdict.get('company')} - {verdict.get('reason')}")
            page_salary = get_salary_from_page(page)
            if page_salary:
                verdict["salary"] = page_salary
            email = verdict.get("email", "")
            phone = verdict.get("phone", "")
            whatsapp = verdict.get("whatsapp", "")
            linkedin = verdict.get("linkedin", "")
            salary = verdict.get("salary", "")
            print(f"  Salary: {salary} | Email: {email} | Phone: {phone} | WhatsApp: {whatsapp} | LinkedIn: {linkedin}")

            if not verdict.get("fit"):
                log_application(url, title, verdict.get("company", ""),
                                verdict.get("category", ""), "skipped: model")
                continue
                print("  Auto-applying...")

            # Click Apply: Indeed-specific selectors first, then generic.
            # Apply may open a new tab - follow it.
            selectors = ["#root > div > div > div > div.css-g5y9jx.r-13awgt0 > div > div > div > div > div > div > div > div.css-g5y9jx.r-14lw9ot.r-13g33dw.r-1ygmrgt.r-gtdqiz.r-ipm5af.r-1wpzndr.r-1g40b8q.r-1abdc3e.r-1lg4w6u.r-9aemit.r-gy4na3.r-p1pxzi > div.css-g5y9jx.r-1awozwy.r-zo7nv5.r-6koalj.r-18u37iz.r-qn3fzs.r-95jzfe > div:nth-child(1) > div > a", "#indeedApplyButton", "button#indeedApplyButton",
                         "[data-testid='indeedApplyButton']",
                         "a:has-text('Apply now')", "button:has-text('Apply now')",
                         "button:has-text('Easily apply')", "button:has-text('Easy Apply')",
                         "a:has-text('Apply')", "button:has-text('Apply')"]
            clicked = False
            for sel in selectors:
                try:
                    loc = page.locator(sel).first
                    loc.scroll_into_view_if_needed(timeout=1500)
                    with ctx.expect_page(timeout=4000) as popup_info:
                        loc.click(timeout=3000)
                    page = popup_info.value
                    page.wait_for_load_state("domcontentloaded", timeout=30000)
                    print(f"  Apply opened new tab: {page.url}")
                    clicked = True
                    break
                except Exception:
                    try:
                        page.wait_for_timeout(2000)
                        if "apply" in page.url or page.locator("input[type=file]").count():
                            print(f"  Apply opened in same tab: {page.url}")
                            clicked = True
                            break
                    except Exception:
                        pass
                    continue
            if not clicked:
                print("  Apply button not found/clicked - click it manually in browser.")
            page.wait_for_timeout(3000)
            click_human_checkbox(page)
            try_fill(page, verdict.get("category", "admin"))

            print("  Logged.")
            click_return_home(page)
            time.sleep(3)

            input("  Check the form, answer screening questions, then press Enter "
                  "AFTER you submit (or Ctrl+C to stop)...")
            with (BASE / "applied.txt").open("a", encoding="utf-8") as fh:
                fh.write(url + "\n")        
            log_application(url, title, verdict.get("company", ""),
                verdict.get("category", ""), "applied",
                email=email, phone=phone, linkedin=linkedin,
                salary=salary, whatsapp=whatsapp)  

            print("  Logged.")
            time.sleep(3)  # human-like pacing; do not remove
        ctx.close()
    print("\nDone. See applications.csv")


if __name__ == "__main__":
    sys.exit(main())
