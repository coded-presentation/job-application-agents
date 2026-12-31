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


def hard_skip(text):
    low = text.lower()
    for kw in PROFILE["skip_keywords"]:
        if kw in low:
            return kw
    return None


def classify(title, text):
    """Ask the local model. Returns dict or None if Ollama is unreachable."""
    prompt = f"""You screen jobs for this candidate. Return ONLY valid JSON, no markdown.
Candidate profile: {json.dumps(PROFILE)}
Job title: {title}
Job description (truncated): {text[:4000]}
JSON shape: {{"fit": true/false, "category": "admin"|"sales"|"soc"|"other",
"company": "...", "reason": "one short line"}}
fit=false if female-only, Arabic mandatory, UAE-national only, driving licence
mandatory, commission-only, or clearly senior/mismatched."""
    try:
        r = requests.post(LLAMA_URL, json={
            "model": MODEL, "temperature": 0.1,
            "response_format": {"type": "json_object"},
            "messages": [{"role": "user", "content": prompt}],
        }, timeout=180)
        return json.loads(r.json()["choices"][0]["message"]["content"])
    except Exception as e:
        print(f"  llama.cpp server not reachable ({e}). Start llama-server first.")
        return None


def log_application(url, title, company, category, status):
    f = BASE / "applications.csv"
    new = not f.exists()
    with f.open("a", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        if new:
            w.writerow(["date", "platform", "title", "company", "category", "status", "url"])
        platform = re.sub(r"https?://(www\.)?", "", url).split("/")[0]
        w.writerow([date.today().isoformat(), platform, title, company, category, status, url])


def try_fill(page, category):
    """Best-effort generic fill. Site-specific selectors get added per platform."""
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
    """Collect job URLs from Indeed search results (multiple pages)."""
    found = []
    for pg in range(pages):
        start = pg * 10
        url = (f"https://ae.indeed.com/jobs?q={query.replace(' ', '+')}"
               f"&l={location.replace(' ', '+')}&start={start}")
        print(f"Collecting page {pg+1}: {url}")
        page.goto(url, wait_until="commit", timeout=60000)
        page.wait_for_timeout(5000)
        page.keyboard.press("Escape")
        hrefs = page.eval_on_selector_all(
            "a[href*='jk=']", "els => els.map(e => e.href)")
        for h in hrefs:
            m = re.search(r"jk=([a-f0-9]{16})", h)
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


def make_cover_letter(title, company, description, profile):
    """Personalized cover letter via local LLM, honest, no invented experience."""
    prompt = f"""Write a personalized cover letter (160-200 words) for {profile['name']}.
Background: Executive Assistant to an SVP at SAP Mumbai until October 2026, about 7 years across data analysis and executive support - calendar/meeting management, travel and ticket booking, executive reporting, correspondence, confidential documentation, MS Office. Based in Dubai, available immediately.
Role: {title} at {company or 'the company'}
Job description: {description[:2500]}
Tailor it to this role's duties. Honest, no invented experience, no salary mention.
Sign off: {profile['name']}, {profile['phone']}, {profile['email']}"""
    try:
        r = requests.post(LLAMA_URL, json={"messages":[{"role":"user","content":prompt}],
            "temperature":0.4, "max_tokens":600}, timeout=180)
        return r.json()["choices"][0]["message"]["content"].strip()
    except Exception as e:
        print(f"  cover letter LLM failed: {e}")
        return (f"Dear Hiring Team, I am applying for {title}. As Executive Assistant to an SVP at SAP "
                f"until October 2026, with about 7 years in data analysis and executive support, I bring "
                f"calendar and meeting management, travel booking, executive reporting and confidential "
                f"documentation. Based in Dubai and available immediately. Regards, {profile['name']}")

def fill_cover_letter(page, title, company, description, profile):
    """Find 'Add cover letter' text field and fill personalized letter."""
    # click Add cover letter / Write cover letter if present
    for label in ["Add cover letter", "Write cover letter", "Cover letter"]:
        try:
            page.get_by_text(label, exact=False).first.click(timeout=1000)
            page.wait_for_timeout(1000); break
        except Exception:
            continue
    areas = page.locator("textarea")
    for i in range(areas.count()):
        try:
            el = areas.nth(i)
            if not el.is_visible() or el.input_value():
                continue
            label = el.evaluate("""e => (e.getAttribute('aria-label')||'') + ' ' +
                (e.placeholder||'') + ' ' + (e.closest('div,fieldset')?.innerText||'').slice(0,300)""")
            if "cover" in label.lower() or areas.count()==1:
                letter = make_cover_letter(title, company, description, profile)
                el.fill(letter)
                print(f"  Personalized cover letter filled ({len(letter)} chars).")
                return True
        except Exception:
            continue
    return False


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
            if any(fake in url for fake in ["abcdef0123456789", "456789abcdef0123", "0123456789abcdef", "fedcba9876543210", "9876543210fedcba"]):
                print(f"\n=== {url}\n  SKIP (example/fake job id)")
                continue
            print(f"\n=== {url}")
            try:
                page.goto(url, wait_until="commit", timeout=60000)
            except Exception as e:
                print(f"  goto error: {e}")
            print(f"  landed on: {page.url}")
            page.wait_for_timeout(5000)
            page.keyboard.press("Escape")
            for label in ["Close", "Dismiss", "No thanks"]:
                try:
                    page.get_by_role("button", name=label).first.click(timeout=800)
                except Exception:
                    pass
            page.wait_for_timeout(1500)
            if "sign in" in page.inner_text("body")[:2000].lower():
                input("  Login page dikh raha hai - browser me login karke Enter dabao...")
                page.wait_for_timeout(3000)
            title = page.title()
            text = page.inner_text("body")[:8000]
            if "can't find this page" in text.lower() or "job not found" in text.lower():
                print("  SKIP (job page not found / closed)")
                log_application(url, title, "", "", "skipped: not found")
                continue

            skip = hard_skip(text)
            if skip:
                print(f"  SKIP (rule: {skip})")
                log_application(url, title, "", "", f"skipped: {skip}")
                continue

            verdict = classify(title, text)
            if verdict is None:
                break
            print(f"  Model: fit={verdict.get('fit')} category={verdict.get('category')} "
                  f"company={verdict.get('company')} - {verdict.get('reason')}")
            if not verdict.get("fit"):
                log_application(url, title, verdict.get("company", ""),
                                verdict.get("category", ""), "skipped: model")
                continue

            ans = input("  Apply to this one? [y/N] ").strip().lower()
            if ans != "y":
                log_application(url, title, verdict.get("company", ""),
                                verdict.get("category", ""), "skipped: user")
                continue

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
                # JS fallback: find any element whose text is Apply now / Easily apply
                try:
                    result = page.evaluate("""() => {
                        const els = [...document.querySelectorAll('a,button,div[role=button]')];
                        const el = els.find(e => /apply now|easily apply|easy apply/i.test(e.innerText||''));
                        if (el) { el.scrollIntoView(); el.click(); return el.innerText.slice(0,60); }
                        return null; }""")
                    print(f"  JS apply click: {result}")
                    page.wait_for_timeout(4000)
                    clicked = bool(result)
                except Exception as e:
                    print(f"  JS apply failed: {e}")
            if not clicked:
                print("  Apply button not found/clicked - click it manually in browser.")
            page.wait_for_timeout(3000)
            try_fill(page, verdict.get("category", "admin"))

            input("  Check the form, answer screening questions, then press Enter "
                  "AFTER you submit (or Ctrl+C to stop)...")
            with (BASE / "applied.txt").open("a", encoding="utf-8") as fh:
                fh.write(url + "\n")
            log_application(url, title, verdict.get("company", ""),
                            verdict.get("category", ""), "applied")
            print("  Logged.")
            time.sleep(3)  # human-like pacing; do not remove
        ctx.close()
    print("\nDone. See applications.csv")


if __name__ == "__main__":
    sys.exit(main())
