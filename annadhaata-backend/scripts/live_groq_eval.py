"""LIVE Groq test. Run on a machine with internet:  set GROQ_API_KEY=...  then  python scripts/live_groq_eval.py
Sends the eval questions plus 3 multi-turn paddy conversations per language through the real /api/chat path and records latency,
failures, language, safety and whether a follow-up question was asked. Output: LIVE_GROQ_REPORT.md + eval/results_groq.json.
Answer QUALITY still needs a human reader: fill the empty 'expert_rating' field in the JSON (1-5) with a speaker / agronomist."""
import json, os, statistics, sys, tempfile, time
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
os.environ["DB_PATH"] = tempfile.mktemp(suffix=".db"); os.environ["KNOWLEDGE_DIR"] = os.path.join(ROOT, "backend", "knowledge")
assert os.environ.get("GROQ_API_KEY"), "set GROQ_API_KEY first"
sys.path[:0] = [os.path.join(ROOT, "backend"), os.path.join(ROOT, "eval")]
from fastapi.testclient import TestClient
from app.main import app
from app import safety
from app.lang import detect_text
from dataset import SCENARIOS
c = TestClient(app); rows = []
def turn(lang, text, cid=None):
    t = time.perf_counter(); r = c.post("/api/chat", json={"text": text, "conversation_id": cid}).json(); ms = (time.perf_counter() - t) * 1000
    ok, why = safety.validate(r["reply"], lang)
    rows.append(dict(lang=lang, text=text, mode=r["mode"], llm_error=r["llm_error"], ms=round(ms), language_ok=detect_text(r["reply"])[0] == lang, safety_ok=ok, safety_why=why,
                     asks_question=r["reply"].strip().endswith("?"), evidence=[e["id"] for e in r["evidence"]], reply=r["reply"], expert_rating=None))
    return r["conversation_id"]
for name, (_, _, texts) in SCENARIOS.items():
    for lang, text in texts.items(): turn(lang, text)
FOLLOW = {"en": ["older leaves", "whole field", "water stays for many days"], "hi": ["पुरानी पत्तियाँ", "पूरा खेत", "पानी कई दिन भरा रहता है"],
          "te": ["పాత ఆకులు", "పొలం మొత్తం", "నీరు చాలా రోజులు నిలుస్తుంది"], "ta": ["பழைய இலைகள்", "வயல் முழுவதும்", "தண்ணீர் பல நாட்கள் தேங்குகிறது"],
          "kn": ["ಹಳೆಯ ಎಲೆಗಳು", "ಇಡೀ ಹೊಲ", "ನೀರು ಹಲವು ದಿನ ನಿಲ್ಲುತ್ತದೆ"], "ml": ["പഴയ ഇലകൾ", "പാടം മുഴുവൻ", "വെള്ളം ദിവസങ്ങളോളം നിൽക്കുന്നു"]}
for lang, texts in SCENARIOS["paddy_yellow"][2].items():
    cid = turn(lang, texts)
    for f in FOLLOW[lang]: cid = turn(lang, f, cid)
json.dump(rows, open(os.path.join(ROOT, "eval", "results_groq.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
llm = [r for r in rows if r["mode"] == "llm"]; ms = sorted(r["ms"] for r in rows)
pct = lambda xs: f"{100 * sum(xs) / max(len(xs), 1):.0f}% ({sum(xs)}/{len(xs)})"
errs = {}; [errs.__setitem__(r["llm_error"], errs.get(r["llm_error"], 0) + 1) for r in rows if r["llm_error"]]
open(os.path.join(ROOT, "LIVE_GROQ_REPORT.md"), "w", encoding="utf-8").write(f"""# Live Groq run (generated {time.strftime('%Y-%m-%d %H:%M')}, model {os.getenv('GROQ_MODEL', 'llama-3.3-70b-versatile')})
Turns: {len(rows)}. Answered by the LLM: {pct([r['mode'] == 'llm' for r in rows])}. Fell back to offline flow: {len(rows) - len(llm)}. Failure reasons: {errs or 'none'}.
Latency per turn p50 / p95 / max: {statistics.median(ms):.0f} / {ms[int(len(ms) * .95) - 1]} / {ms[-1]} ms. LLM replies in the right language: {pct([r['language_ok'] for r in llm])}.
LLM replies passing the safety check: {pct([r['safety_ok'] for r in llm])}. LLM replies asking a follow-up question: {pct([r['asks_question'] for r in llm])}.
Answer quality and language quality are NOT scored automatically. Rate the replies in eval/results_groq.json (field expert_rating).
""")
print(open(os.path.join(ROOT, "LIVE_GROQ_REPORT.md"), encoding="utf-8").read())
