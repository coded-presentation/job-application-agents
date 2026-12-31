# Run from PowerShell inside the job-agent-starter folder
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
playwright install chromium
python agent.py
