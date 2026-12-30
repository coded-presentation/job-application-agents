import json, pathlib, requests
BASE = pathlib.Path(__file__).resolve().parent.parent
PROFILE = json.loads((BASE/"profile.json").read_text(encoding="utf-8"))
LLM = "http://localhost:8081/v1/chat/completions"
def ask_llm(prompt, max_tokens=800):
    try:
        r = requests.post(LLM, json={"messages":[{"role":"user","content":prompt}],
            "temperature":0.3, "max_tokens":max_tokens}, timeout=180)
        return r.json()["choices"][0]["message"]["content"].strip()
    except Exception as e:
        return f"[LLM unavailable: {e}]"
