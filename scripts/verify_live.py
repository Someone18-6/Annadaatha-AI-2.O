"""ONE-COMMAND LIVE VERIFICATION against the running stack (docker compose up). Needs only Python 3 (standard library).
    python scripts/verify_live.py --base http://localhost:8080
Per language (en hi te ta kn ml) it checks, for real:
  1. Groq reasoning through /api/chat with the language SELECTED (3 turns: question, 'why', 'repeat');
  2. Mithi synthesis: time for the WHOLE reply (the old behaviour: first audio only after all of it) vs the FIRST CHUNK (the new behaviour), and the real-time factor;
  3. a Whisper round trip on the synthesised question, in AUTO mode and with the language SELECTED: detected language, foreign (Urdu/Arabic) script, character error rate.
Round-trip audio is SYNTHETIC speech: it does not replace human recordings or listening to pronunciation.  Output: LIVE_VERIFY_REPORT.md + live_audio/*.wav"""
import argparse, io, json, os, statistics, sys, time, urllib.error, urllib.request, uuid, wave
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path[:0] = [os.path.join(ROOT, "backend"), os.path.join(ROOT, "eval")]
from app.lang import detect_text, has_foreign_script, script_ok
from dataset import SCENARIOS
ap = argparse.ArgumentParser(); ap.add_argument("--base", default="http://localhost:8080"); BASE = ap.parse_args().base.rstrip("/")
WHY = {"en": "why is this happening", "hi": "ऐसा क्यों हो रहा है", "te": "ఇది ఎందుకు జరుగుతోంది", "ta": "இது ஏன் நடக்கிறது", "kn": "ಇದು ಯಾಕೆ ಆಗುತ್ತಿದೆ", "ml": "ഇത് എന്തുകൊണ്ട് സംഭവിക്കുന്നു"}
REPEAT = {"en": "please repeat that", "hi": "फिर से बताइए", "te": "మళ్లీ చెప్పండి", "ta": "மீண்டும் சொல்லுங்கள்", "kn": "ಮತ್ತೆ ಹೇಳಿ", "ml": "വീണ്ടും പറയൂ"}

def call(path, body=None, raw=None, ctype="application/json", timeout=180):
    data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
    r = urllib.request.Request(BASE + path, data=data, headers={"Content-Type": ctype} if data is not None else {}, method="POST" if data is not None else "GET")
    t = time.perf_counter()
    try:
        with urllib.request.urlopen(r, timeout=timeout) as resp: return resp.status, resp.read(), round((time.perf_counter() - t) * 1000)
    except urllib.error.HTTPError as e: return e.code, e.read(), round((time.perf_counter() - t) * 1000)
    except Exception as e: return 0, str(e).encode(), round((time.perf_counter() - t) * 1000)

def js(path, body=None):
    s, b, ms = call(path, body)
    try: return s, json.loads(b), ms
    except Exception: return s, {"detail": b[:200].decode("utf-8", "ignore")}, ms

def cer(a, b):
    a, b = a.strip().lower(), b.strip().lower(); d = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        p, d[0] = d[0], i
        for j, y in enumerate(b, 1): p, d[j] = d[j], min(d[j] + 1, d[j - 1] + 1, p + (x != y))
    return d[len(b)] / max(len(a), 1)

def tts(text, lang):
    s, b, ms = call("/api/tts", {"text": text[:1400], "language": lang})
    if s != 200: return None, ms, f"HTTP {s}: {b[:120].decode('utf-8', 'ignore')}"
    try:
        with wave.open(io.BytesIO(b)) as w: dur = w.getnframes() / w.getframerate()
    except Exception as e: return None, ms, f"not a valid WAV ({e})"
    return (b, dur), ms, ""

def stt(wav, language=None):
    bd = "----" + uuid.uuid4().hex; parts = b""
    if language: parts += f'--{bd}\r\nContent-Disposition: form-data; name="language"\r\n\r\n{language}\r\n'.encode()
    parts += f'--{bd}\r\nContent-Disposition: form-data; name="audio"; filename="q.wav"\r\nContent-Type: audio/wav\r\n\r\n'.encode() + wav + f"\r\n--{bd}--\r\n".encode()
    s, b, ms = call("/api/transcribe", raw=parts, ctype=f"multipart/form-data; boundary={bd}")
    try: return json.loads(b), ms
    except Exception: return {"detail": b[:120].decode("utf-8", "ignore")}, ms

os.makedirs(os.path.join(ROOT, "live_audio"), exist_ok=True)
_, health, _ = js("/api/health"); _, check, _ = js("/api/llm/check"); _, tstat, _ = js("/api/tts/status")
print("health:", health.get("status"), "| llm check:", check, "| tts engine:", tstat.get("engine"), "| model loaded:", tstat.get("model_loaded"))
rows = []
for lang, sentence in SCENARIOS["paddy_yellow"][2].items():
    row = {"lang": lang}
    _, r1, ms1 = js("/api/chat", {"text": sentence, "language": lang}); cid = r1.get("conversation_id")
    _, r2, ms2 = js("/api/chat", {"text": WHY[lang], "conversation_id": cid, "language": lang})
    _, r3, ms3 = js("/api/chat", {"text": REPEAT[lang], "conversation_id": cid, "language": lang})
    row.update(mode=r1.get("mode"), why=r1.get("fallback_reason") or r1.get("llm_error"), chat_ms=[ms1, ms2, ms3], llm_ms=(r1.get("timings") or {}).get("llm_total_ms"),
               llm_first_token_ms=(r1.get("timings") or {}).get("llm_first_token_ms"), reply_lang_ok=[detect_text(x.get("reply", ""))[0] == lang for x in (r1, r2, r3)],
               sources=len(r1.get("sources", [])), repeat_ok=r3.get("reply") == r2.get("reply"), reply=r1.get("reply", r1.get("detail", ""))[:160])
    a, old_ms, err = tts(r1.get("reply", ""), lang)                      # OLD behaviour: whole reply before any audio
    row["tts"] = "ok" if a else err; row["first_audio_old_ms"] = old_ms
    if a: open(os.path.join(ROOT, "live_audio", f"{lang}_reply.wav"), "wb").write(a[0])
    chunks = r1.get("speech_chunks") or [r1.get("reply", "")]
    a1, new_ms, err1 = tts(chunks[0] + " ", lang)                         # NEW behaviour: first chunk only (second call is not cached: text differs by a space)
    row.update(first_audio_new_ms=new_ms, chunks=len(chunks), rtf=round(new_ms / 1000 / a1[1], 2) if a1 and a1[1] else None)
    q, _, errq = tts(sentence, lang)
    if q:
        open(os.path.join(ROOT, "live_audio", f"{lang}_question.wav"), "wb").write(q[0])
        w, wms = stt(q[0]); wf, wfms = stt(q[0], lang)
        row.update(whisper_lang=w.get("language"), whisper_ok=w.get("language") == lang, auto_foreign_script=has_foreign_script(w.get("text", "")), auto_cer=round(cer(sentence, w.get("text", "")), 2) if "text" in w else None,
                   auto_ms=wms, heard_auto=w.get("text", w.get("detail", ""))[:80], forced_ok=bool(wf.get("text")) and script_ok(wf.get("text", ""), lang),
                   forced_cer=round(cer(sentence, wf.get("text", "")), 2) if "text" in wf else None, forced_ms=wfms, heard_forced=wf.get("text", wf.get("detail", ""))[:80])
    else: row.update(whisper_ok=False, heard_auto="(no audio to transcribe: " + errq + ")")
    rows.append(row); print(lang, {k: v for k, v in row.items() if k != "reply"})
llm_rows = [r for r in rows if r["mode"] == "llm"]
L = [f"# Live verification ({time.strftime('%Y-%m-%d %H:%M')}) against {BASE}", "", f"- LLM check: `{json.dumps(check)}`",
     f"- TTS engine: `{tstat.get('engine')}`, voice `{tstat.get('voice')}`, model loaded: {tstat.get('model_loaded')}, init ms: {tstat.get('init_ms')}", f"- Whisper: `{json.dumps(health.get('speech'))}`", "",
     "| lang | chat mode | reply lang ok (3 turns) | repeat = previous | sources | Groq total / first-token ms | TTS whole reply ms (OLD first audio) | TTS first chunk ms (NEW first audio) | chunks | RTF | Whisper AUTO: lang / foreign script / CER | Whisper SELECTED: script ok / CER |",
     "|---|---|---|---|---|---|---|---|---|---|---|---|"]
for r in rows:
    L.append(f"| {r['lang']} | {r['mode']} {r.get('why') or ''} | {r['reply_lang_ok']} | {r['repeat_ok']} | {r['sources']} | {r['llm_ms']} / {r['llm_first_token_ms']} | {r['tts']} {r['first_audio_old_ms']} | "
             f"{r['first_audio_new_ms']} | {r['chunks']} | {r['rtf']} | {r.get('whisper_lang')} ({'ok' if r.get('whisper_ok') else 'WRONG'}) / {r.get('auto_foreign_script')} / {r.get('auto_cer')} | {r.get('forced_ok')} / {r.get('forced_cer')} |")
L += ["", f"Answered by Groq in {len(llm_rows)}/{len(rows)} languages.", "RTF below 1.0 means the voice is generated faster than it plays, so chunks after the first arrive before they are needed.",
      "", "## What the farmer heard first (read them: automatic checks cannot judge language quality or agronomy)", ""] + [f"- **{r['lang']}**: {r['reply']}" for r in rows]
L += ["", "## Transcripts of the synthetic question (should be in the language's own script, never Urdu/Arabic)", ""] + [f"- **{r['lang']}** auto: {r.get('heard_auto')} | selected: {r.get('heard_forced')}" for r in rows]
L += ["", "## Still needs a human", "- Listen to live_audio/*.wav: pronunciation and naturalness per language.", "- Have a native speaker rate the replies; an agronomist or KVK officer must rate correctness.",
      "- Real-browser run with a real voice: docs/BROWSER_TEST_CHECKLIST.md (synthetic speech is not a farmer's accent)."]
open(os.path.join(ROOT, "LIVE_VERIFY_REPORT.md"), "w", encoding="utf-8").write("\n".join(L) + "\n"); print("\nwrote LIVE_VERIFY_REPORT.md")
