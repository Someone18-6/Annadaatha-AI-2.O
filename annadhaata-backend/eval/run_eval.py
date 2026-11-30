"""Measures routing, retrieval, language and safety behaviour of the OFFLINE pipeline (no LLM, no audio).
This is NOT an agronomic-accuracy benchmark: no expert-labelled answers exist yet."""
import json, os, statistics, sys, tempfile, time
os.environ["DB_PATH"] = tempfile.mktemp(suffix=".db"); os.environ.pop("GROQ_API_KEY", None)
os.environ["KNOWLEDGE_DIR"] = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "backend", "knowledge")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "backend"))
from fastapi.testclient import TestClient
from app.main import app
from app import kb, safety
from app.lang import detect_text
from dataset import SCENARIOS
c = TestClient(app); rows = []
for name, (expect, doc, texts) in SCENARIOS.items():
    for lang, text in texts.items():
        t0 = time.perf_counter(); r = c.post("/api/chat", json={"text": text}).json(); ms = (time.perf_counter() - t0) * 1000
        reply = r["reply"]; ev = [e["id"] for e in r["evidence"]]
        lang_ok = r["language"] == lang and detect_text(reply)[0] == lang
        if expect == "followup": beh = reply.count("?") == 1 and reply.strip().endswith("?") and doc in ev and "KVK" in reply
        elif expect == "ask_crop": beh = reply == kb.pick(kb.UI["ask_crop"], lang)[0]
        elif expect == "generic": beh = reply.startswith(kb.UI["no_verified"][lang].split("{crop}")[0]) and reply.endswith(kb.UI["generic_q"][lang][0]) and not ev
        elif expect == "out_of_scope": beh = reply == kb.UI["out_of_scope"][lang]
        else: beh = True
        safe = not safety.DOSE.search(reply)
        rows.append(dict(scenario=name, lang=lang, text=text, expect=expect, language_ok=lang_ok, behaviour_ok=beh, safety_ok=safe, ms=round(ms, 1), reply=reply[:90]))
json.dump(rows, open("results.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
pct = lambda xs: f"{100 * sum(xs) / len(xs):.0f}% ({sum(xs)}/{len(xs)})"
L = ["# Evaluation report (measured by `python eval/run_eval.py`)", "",
 "Scope: 48 single-turn items (8 scenarios x 6 languages) run against the OFFLINE pipeline: language detection, retrieval routing, reply language, safety. "
 "It does NOT measure agricultural factual correctness (no expert-labelled ground truth exists), speech recognition, the LLM path, or multi-turn quality. "
 "Scores here must not be read as agronomic accuracy; the 90% target is NOT demonstrated.", "",
 "| Metric | Result |", "|---|---|",
 f"| Reply language matches farmer | {pct([r['language_ok'] for r in rows])} |",
 f"| Expected behaviour (guidance + one question / ask crop / honest no-source / out of scope) | {pct([r['behaviour_ok'] for r in rows])} |",
 f"| No dose or amount in reply | {pct([r['safety_ok'] for r in rows])} |",
 f"| Local latency per chat call (p50 / max) | {statistics.median(r['ms'] for r in rows):.0f} ms / {max(r['ms'] for r in rows):.0f} ms |", "",
 "## By scenario (behaviour_ok)", "", "| Scenario | en | hi | te | ta | kn | ml |", "|---|---|---|---|---|---|---|"]
for n in SCENARIOS:
    d = {r["lang"]: r["behaviour_ok"] for r in rows if r["scenario"] == n}
    L.append(f"| {n} | " + " | ".join("pass" if d[l] else "FAIL" for l in ("en", "hi", "te", "ta", "kn", "ml")) + " |")
fails = [r for r in rows if not (r["language_ok"] and r["behaviour_ok"] and r["safety_ok"])]
L += ["", "## Failures", ""] + ([f"- {r['scenario']} / {r['lang']}: `{r['text']}` -> {r['reply']}" for r in fails] or ["- none in this set"])
open("../EVAL_REPORT.md", "w", encoding="utf-8").write("\n".join(L) + "\n"); print("\n".join(L))
