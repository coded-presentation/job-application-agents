# Local Job Application Agent (starter)

Runs on your machine: 8GB VRAM + 64GB RAM is enough.

## Setup (once)
1. Install Python 3.12 and Ollama (ollama.com).
2. Put your 3 CV PDFs in the `cvs/` folder with the exact names in `profile.json`.
3. In PowerShell, inside this folder: `.\run.ps1`
   (first run installs everything and downloads the qwen3:8b model, ~5GB)

## Daily use
1. Paste job URLs into `jobs.txt` (one per line).
2. Run: `.venv\Scripts\activate` then `python agent.py`
3. First time, log in to Indeed/NaukriGulf/Dubizzle in the browser window that opens. The login is saved in `browser-profile/` - no passwords in code.
4. For each job: skip rules + local model verdict are shown. Press `y` to apply.
5. Agent clicks Apply, fills name/email/phone/salary, uploads the matching CV.
6. You answer screening questions, submit, press Enter. It logs to `applications.csv` and never repeats a URL in `applied.txt`.

## Rules built in
- Skips: female-only, Arabic mandatory, UAE-national only, driving licence mandatory, commission-only.
- Location Dubai, expected salary AED 8000, immediate joining (edit in profile.json).
- Nothing submits without you. Keep pacing human-like, especially LinkedIn (max ~20-30/day).

## Next upgrades
- Site-specific form filling per platform (Indeed questions, NaukriGulf, Dubizzle).
- Auto-collect job URLs from saved searches instead of pasting.
- Append rows directly into your Excel tracker.
- Bigger model (14B Q4) once the flow works; it will use RAM + VRAM, slower.
