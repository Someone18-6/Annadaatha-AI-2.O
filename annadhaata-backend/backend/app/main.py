import logging, os, threading, time
from fastapi import FastAPI, UploadFile, File, Form, HTTPException
from pydantic import BaseModel, Field
from fastapi.responses import Response
from . import db, engine, kb, llm, retrieval, speech, timing, tts
from .lang import LANGUAGES, SPEECH_TAGS, resolve_language

logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"), format="%(message)s")   # timing lines are JSON, one per line
log = logging.getLogger("annadata")
app = FastAPI(title="Annadata AI")

@app.on_event("startup")
def _preload():
    """Load Whisper ONCE in the background. Mithi is NOT preloaded unless TTS_PRELOAD=true: this default now matches docker-compose (it was "true" here and "false" there).
    Whether warming Mithi at start-up helps or hurts on a given machine is a measurement (scripts/diag_tts.py), not an assumption."""
    if os.getenv("WHISPER_PRELOAD", "true") != "false": threading.Thread(target=speech.preload, daemon=True).start()
    if os.getenv("TTS_PRELOAD", "false") == "true": threading.Thread(target=tts.preload, daemon=True).start()

class ChatIn(BaseModel):
    text: str = Field(min_length=1, max_length=2000)
    conversation_id: str | None = None
    detected_language: str | None = None  # from /api/transcribe, if the message was spoken
    language: str | None = None           # language the farmer explicitly selected (None / 'auto' = detect)

@app.get("/api/health")
def health(): return {"status": "ok", "speech": speech.status(), "llm": {"configured": llm.configured()}, "knowledge": retrieval.stats()}

@app.get("/api/llm/check")
def llm_check():
    """Makes one tiny REAL request to the configured LLM so the demo setup can be verified. Never returns the key."""
    if not llm.configured(): return {"configured": False, "ok": False, "error": "GROQ_API_KEY is not set"}
    import time as _t; t = _t.perf_counter()
    try:
        out = llm.complete([{"role": "user", "content": "Reply with the single word: ok"}])
        return {"configured": True, "ok": True, "model": llm.model(), "latency_ms": round((_t.perf_counter() - t) * 1000), "sample": out[:40]}
    except Exception as e:
        return {"configured": True, "ok": False, "model": llm.model(), "error": str(e) or type(e).__name__}

@app.get("/api/languages")
def languages():
    return [{"code": k, "name": v, "speech_tag": SPEECH_TAGS[k]} for k, v in LANGUAGES.items()]

@app.post("/api/transcribe")
def transcribe(audio: UploadFile = File(...), language: str | None = Form(None)):
    """Sync on purpose: runs in a worker thread so a slow transcription never blocks other requests (TTS chunks, health)."""
    if language in ("", "auto"): language = None
    if language is not None and language not in LANGUAGES: raise HTTPException(422, "Unsupported language")
    data = audio.file.read()
    if len(data) < 500: return speech.empty_result("empty", language)      # friendly 200, not an error: nothing was recorded
    try:
        return speech.transcribe(data, os.path.splitext(audio.filename or "")[1] or ".webm", language)
    except speech.AudioError:
        raise HTTPException(422, "I could not read that recording. Please try again.")
    except ValueError as e:     # last safety net: an empty-sequence error from the model means "no speech", never a server error
        if "empty sequence" in str(e): return speech.empty_result("no_speech", language)
        log.exception("transcribe failed"); raise HTTPException(503, "Speech model unavailable (download or load failed). Please type your message.")
    except ImportError:
        raise HTTPException(503, "Speech model not installed. Please type your message.")
    except Exception:
        log.exception("transcribe failed")
        raise HTTPException(503, "Speech model unavailable (download or load failed). Please type your message.")

@app.post("/api/chat")
def chat(body: ChatIn):
    text = body.text.strip()
    if not text: raise HTTPException(422, "Empty message")
    if body.language not in (None, "", "auto") and body.language not in LANGUAGES: raise HTTPException(422, "Unsupported language")
    sel = body.language if body.language in LANGUAGES else None
    res = resolve_language(sel, text, body.detected_language); lang, source, conflict, conf = res["language"], res["source"], res["mismatch"], res["confidence"]; T = timing.Watch()
    # Manual selection ALWAYS wins (Phase 1). If the text looks like another language we only report `language_mismatch`; the UI asks, nothing switches by itself.
    c = db.conn()
    try:
        conv = db.get_or_create(c, body.conversation_id, lang or "en")
        if not lang:
            reply = kb.UI["confirm"][conv["lang"] if conv["lang"] in LANGUAGES else "en"]
            return {"conversation_id": conv["id"], "reply": reply, "language": None, "uncertain": True}
        hist = [(r["role"], r["text"]) for r in c.execute("SELECT role,text FROM messages WHERE conv_id=? ORDER BY id", (conv["id"],))]
        ctx = engine.update_context(db.get_context(conv), text)
        out = engine.respond_full(hist, text, lang, conv["asked"], ctx); reply, asked = out["reply"], out["asked"]
        db.set_context(c, conv["id"], ctx)
        db.add(c, conv["id"], "user", text, lang); db.add(c, conv["id"], "assistant", reply, lang)
        c.execute("UPDATE conversations SET lang=?, asked=? WHERE id=?", (lang, asked, conv["id"]))
        c.commit()
        timing.emit("chat", lang=lang, mode=out["mode"], **out.get("timings", {}), total_ms=T.ms())
        return {"conversation_id": conv["id"], "reply": reply, "language": lang, "speech_tag": SPEECH_TAGS[lang],
                "confidence": conf, "uncertain": False, "language_changed": lang != conv["lang"],
                "language_source": source, "selected_language": sel, "detected_language": res["detected"], "response_language": lang, "language_mismatch": conflict, "context": ctx, "speech_chunks": tts.split_for_speech(reply),
                "timings": {**out.get("timings", {}), "total_ms": T.ms()}, "mode": out["mode"], "evidence": out["evidence"], "sources": out["sources"], "llm_error": out["llm_error"], "fallback_reason": out["fallback_reason"]}
    finally:
        c.close()

@app.get("/api/conversations")
def list_conv():
    c = db.conn()
    rows = c.execute("""SELECT c.id,c.lang,c.updated,(SELECT text FROM messages m WHERE m.conv_id=c.id AND role='user' ORDER BY id LIMIT 1) AS preview
        FROM conversations c WHERE EXISTS(SELECT 1 FROM messages m WHERE m.conv_id=c.id) ORDER BY c.updated DESC""").fetchall()
    return [dict(r) for r in rows]

@app.get("/api/conversations/{cid}")
def get_conv(cid: str):
    c = db.conn()
    conv = c.execute("SELECT * FROM conversations WHERE id=?", (cid,)).fetchone()
    if not conv: raise HTTPException(404, "Conversation not found")
    msgs = c.execute("SELECT role,text,lang,ts FROM messages WHERE conv_id=? ORDER BY id", (cid,)).fetchall()
    return {**dict(conv), "messages": [dict(m) for m in msgs]}

@app.delete("/api/conversations/{cid}")
def del_conv(cid: str):
    c = db.conn()
    if not c.execute("SELECT 1 FROM conversations WHERE id=?", (cid,)).fetchone(): raise HTTPException(404, "Conversation not found")
    c.execute("DELETE FROM messages WHERE conv_id=?", (cid,)); c.execute("DELETE FROM conversations WHERE id=?", (cid,)); c.commit()
    return {"deleted": cid}

class TtsIn(BaseModel):
    text: str = Field(min_length=1, max_length=2000)
    language: str
    session: str | None = Field(default=None, max_length=64)   # one id per spoken answer; lets the browser cancel chunks that have not started generating

class ProbeIn(BaseModel):
    language: str
    wait: bool = False          # True: block until the probe finishes (diagnostic scripts). False: start in the background and return the current state.

class CancelIn(BaseModel):
    session: str = Field(min_length=1, max_length=64)

@app.get("/api/tts/status")
def tts_status(): return tts.status()

@app.post("/api/tts/probe")
def tts_probe(body: ProbeIn):
    """Real synthesis test for one language (see tts.probe). `languages[lang].verified` in /api/tts/status turns "verified" only after valid, non-silent audio was produced."""
    if body.language not in LANGUAGES: raise HTTPException(422, "Unsupported language")
    return tts.probe(body.language, force=True) if body.wait else tts.start_probe(body.language)

@app.post("/api/tts/cancel")
def tts_cancel(body: CancelIn):
    tts.cancel(body.session); return {"ok": True}

@app.post("/api/tts/plan")
def tts_plan(body: TtsIn):
    """How the frontend should chunk a reply for incremental playback (first chunk short)."""
    return {"chunks": tts.split_for_speech(body.text)}

@app.post("/api/tts")
def tts_speak(body: TtsIn):
    if body.language not in LANGUAGES: raise HTTPException(422, "Unsupported language")
    t = time.perf_counter()
    try:
        wav = tts.synthesize(body.text, body.language, session=body.session)
        return Response(wav, media_type="audio/wav", headers={"X-TTS-Ms": str(round((time.perf_counter() - t) * 1000)), "X-Audio-Seconds": str(round(tts.wav_seconds(wav), 2))})
    except tts.Cancelled:
        raise HTTPException(409, "cancelled")
    except RuntimeError as e:
        raise HTTPException(503, str(e))
    except Exception:
        log.exception("tts failed")
        raise HTTPException(503, "Natural voice failed. The device voice will be used instead.")

class ClientTimings(BaseModel):
    session: str | None = None; language: str | None = None
    record_end_to_transcript_ms: int | None = None; transcript_to_reply_ms: int | None = None
    reply_to_first_audio_ms: int | None = None; total_ms: int | None = None; voice: str | None = None
    text_visible_ms: int | None = None; tts_generation_ms: int | None = None; playback_ms: int | None = None   # voice = engine used: device | mithi | text

@app.post("/api/metrics")
def client_metrics(m: ClientTimings):
    """Browser-side timings (recording end -> transcript -> reply -> first audible playback), logged next to the server stages."""
    timing.emit("client", **m.model_dump()); return {"ok": True}
