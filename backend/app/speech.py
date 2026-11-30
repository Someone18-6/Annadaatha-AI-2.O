"""faster-whisper wrapper. ROOT-CAUSE FIX: the language is now passed to Whisper explicitly when the farmer chose one, and in auto mode detection is
restricted to the six supported languages (Urdu/Arabic and other languages can no longer win). A transcript in a foreign script is never returned."""
import math, os, tempfile, threading, time
from .lang import SUPPORTED, has_foreign_script, script_ok
from . import timing

ENGINE = os.getenv("STT_ENGINE", "whisper")
BEAM = int(os.getenv("WHISPER_BEAM", "5"))
AUTO_MIN = float(os.getenv("WHISPER_AUTO_MIN", "0.6")); AUTO_MARGIN = float(os.getenv("WHISPER_AUTO_MARGIN", "0.2"))
# --- Phase 2: genuine transcript-quality signals (NOT language confidence). Defaults are UNCALIBRATED starting points: tune them with real Telugu/Tamil recordings (scripts/diag_whisper.py). ---
MIN_TRANSCRIPT_CONF = float(os.getenv("WHISPER_MIN_TRANSCRIPT_CONF", "0.40"))   # exp(mean segment avg_logprob); below this the farmer reviews the text
MAX_NO_SPEECH = float(os.getenv("WHISPER_MAX_NO_SPEECH", "0.6"))               # max segment no_speech_prob above which the text is treated as doubtful
DIAG_DETECT = os.getenv("WHISPER_DIAG_DETECT", "false").lower() == "true"       # forced mode only: ALSO ask Whisper which language it hears (diagnostic, never overrides the selection)
DIAG_MISMATCH_P = float(os.getenv("WHISPER_DIAG_MISMATCH_P", "0.7"))
_model = None; _lock = threading.Lock(); _error = None; _load_ms = None; _tl = threading.local()

def get_model():
    global _model, _error, _load_ms
    with _lock:
        if _model is None:
            try:
                t = time.perf_counter()
                from faster_whisper import WhisperModel
                _model = WhisperModel(os.getenv("WHISPER_MODEL", "base"), device="cpu", compute_type="int8", cpu_threads=int(os.getenv("WHISPER_THREADS", "0")))   # 0 = library default; set WHISPER_THREADS to stop Whisper and Mithi fighting for cores
                _load_ms = round((time.perf_counter() - t) * 1000); _error = None
                timing.emit("whisper_load", ms=_load_ms, model=os.getenv("WHISPER_MODEL", "base"))
            except Exception as e:  # missing model, download failure, no network
                _error = str(e); raise
    return _model

def status(): return {"loaded": _model is not None, "error": _error, "model": os.getenv("WHISPER_MODEL", "base"), "load_ms": _load_ms}

def preload() -> None:
    """Load once at startup and run one dummy decode so the first farmer request is not a cold start."""
    try:
        import numpy as np
        m = get_model(); t = time.perf_counter()
        list(m.transcribe(np.zeros(16000, dtype="float32"), language="en")[0]); timing.emit("whisper_warmup", ms=round((time.perf_counter() - t) * 1000))
    except Exception as e: timing.emit("whisper_preload_failed", error=str(e)[:200])

def _decode(path: str):
    from faster_whisper.audio import decode_audio
    return decode_audio(path, sampling_rate=16000)   # decoded ONCE and reused for every pass

def _run(model, audio, language):
    segs, info = model.transcribe(audio, language=language, task="transcribe", vad_filter=True, beam_size=BEAM, condition_on_previous_text=False)
    segs = list(segs)                                   # the generator is consumed HERE, so errors raised lazily by the model surface inside _run_guarded
    _tl.stats = segment_stats(segs)
    return " ".join(s.text.strip() for s in segs).strip(), info

def segment_stats(segs) -> dict:
    """Real Whisper signals per transcript. Missing attributes (older builds, test doubles) give None, never an invented number."""
    num = lambda name: [v for v in (getattr(s, name, None) for s in segs) if isinstance(v, (int, float))]
    lp, ns = num("avg_logprob"), num("no_speech_prob")
    return {"avg_logprob": round(sum(lp) / len(lp), 3) if lp else None, "no_speech_prob": round(max(ns), 3) if ns else None, "segments": len(segs)}

def transcript_confidence(stats: dict) -> float | None:
    """exp(mean avg_logprob) in 0..1: how likely Whisper thought its OWN words were. This says nothing about which language was spoken."""
    lp = stats.get("avg_logprob")
    return None if lp is None else round(math.exp(min(0.0, lp)), 3)

def doubtful(stats: dict) -> bool:
    tc, ns = transcript_confidence(stats), stats.get("no_speech_prob")
    return (tc is not None and tc < MIN_TRANSCRIPT_CONF) or (ns is not None and ns > MAX_NO_SPEECH)

def _language_probs(model, audio):
    """[(lang, p)] over ALL Whisper languages. faster-whisper 1.0.3 has no public WhisperModel.detect_language, so this repeats the exact calls transcribe() makes
    (features -> first 30 s window -> encoder -> language head). Newer releases with a public detect_language are used when present."""
    if hasattr(model, "detect_language"):
        res = model.detect_language(audio); allp = res[-1] if isinstance(res, (list, tuple)) and res else None
        if isinstance(allp, dict): allp = list(allp.items())
        return [(str(l), float(p)) for l, p in allp] if allp else ([(res[0], float(res[1]))] if res and res[0] else [])
    feats = model.feature_extractor(audio)
    enc = model.encode(feats[:, : model.feature_extractor.nb_max_frames])
    return [(tok[2:-2], float(p)) for tok, p in model.model.detect_language(enc)[0]]

def diag_detect(model, audio) -> tuple[str | None, float | None]:
    """DIAGNOSTIC ONLY: Whisper's own guess (best SUPPORTED language and its ORIGINAL probability). Used to warn, never to switch. (None, None) if unavailable."""
    try:
        allp = dict(_language_probs(model, audio))
        if not allp: return None, None
        best = max(SUPPORTED, key=lambda l: allp.get(l, 0.0))
        return (best, round(allp[best], 3)) if allp.get(best, 0.0) > 0 else (None, None)
    except Exception as e:
        timing.emit("diag_detect_failed", error=str(e)[:120]); return None, None

def ranked(info) -> list:
    """Return ORIGINAL Whisper probabilities for supported languages, highest first.

    Never renormalise after excluding unsupported languages: doing so can turn a
    0.20 Telugu probability into an apparent 0.67 confidence when Urdu had 0.70.
    """
    allp = dict(getattr(info, "all_language_probs", None) or [])
    if not allp:
        if info.language not in SUPPORTED:
            return []
        probability = float(getattr(info, "language_probability", 0.0) or 0.0)
        return [(info.language, probability)]
    sub = [(lang, float(allp.get(lang, 0.0) or 0.0)) for lang in SUPPORTED]
    if not any(probability > 0 for _, probability in sub):
        return []
    return sorted(sub, key=lambda item: -item[1])

class AudioError(Exception): pass

# ---- Phase 1: empty / silent recordings are a normal event, never a server error ----
SILENCE_PEAK = float(os.getenv("SILENCE_PEAK", "0.01"))        # peak amplitude (0..1) below which a recording is treated as silence
MIN_SECONDS = float(os.getenv("MIN_AUDIO_SECONDS", "0.3"))
MESSAGES = {"empty": "I did not receive any sound. Please tap the microphone and speak again.",
            "too_short": "That recording was too short. Please tap the microphone and speak again.",
            "silence": "I could not hear any speech. Please check your microphone, tap it and speak again, or type your question.",
            "no_speech": "I could not hear any words in that recording. Please try again, or type your question.",
            "wrong_script": "I could not write down your speech in the language you selected, so I did not use it. Your language has not been changed. Please speak again a little slower, or type your question.",
            "language_uncertain": "I could not identify a supported language clearly. Please choose the language you spoke, or try again."}

def _fields(sel, detected=None, forced=False, tconf=None, lconf=None, mismatch=None, stats=None) -> dict:
    """The separate language concepts. `confidence` is kept for older clients: transcript confidence when forced, language confidence in auto mode."""
    stats = stats or {}
    return {"selected_language": sel, "detected_language": detected, "language_forced": forced, "transcript_confidence": tconf, "language_confidence": lconf,
            "language_mismatch": mismatch, "avg_logprob": stats.get("avg_logprob"), "no_speech_prob": stats.get("no_speech_prob")}

def empty_result(reason: str, language: str | None = None, **timings) -> dict:
    """The friendly 'nothing to transcribe' result (HTTP 200). text is empty, `message` is shown to the farmer. The selected language is preserved."""
    forced = language in SUPPORTED
    return {"text": "", "language": language, "confidence": 0.0, "uncertain": True, "forced": forced, "candidates": [], "reason": reason,
            "message": MESSAGES.get(reason, MESSAGES["no_speech"]), "timings": timings, **_fields(language, forced=forced, tconf=None, lconf=None)}

def _audio_problem(audio) -> str | None:
    if not hasattr(audio, "shape"): return None                 # (tests substitute non-array stand-ins)
    if audio.size == 0: return "empty"
    if audio.size < MIN_SECONDS * 16000: return "too_short"
    return "silence" if float(abs(audio).max()) < SILENCE_PEAK else None

def _run_guarded(model, audio, language):
    """faster-whisper raises 'max() arg is an empty sequence' when voice-activity filtering leaves no audio (seen in auto mode). That means no speech, not a crash."""
    try: return _run(model, audio, language)
    except ValueError as e:
        if "empty sequence" in str(e): return None
        raise

def transcribe(data: bytes, suffix: str = ".webm", language: str | None = None) -> dict:
    t0 = time.perf_counter(); model = get_model(); t_model = round((time.perf_counter() - t0) * 1000)
    with tempfile.NamedTemporaryFile(suffix=suffix or ".webm", delete=False) as f: f.write(data); p = f.name
    try:
        t = time.perf_counter()
        try: audio = _decode(p)
        except Exception as e: raise AudioError(str(e)[:120])
        t_decode = round((time.perf_counter() - t) * 1000)
        sel = language if language in SUPPORTED else None
        problem = _audio_problem(audio)
        if problem: timing.emit("transcribe", language=sel, forced=bool(sel), empty=problem); return empty_result(problem, sel, decode_ms=t_decode)
        t = time.perf_counter(); passes = 1; reason = None; mismatch = None; _tl.stats = {}
        if sel:                        # the farmer chose the language: Whisper is told, it does not guess, and nothing here may change it
            out = _run_guarded(model, audio, sel)
            if out is None: return empty_result("no_speech", sel, decode_ms=t_decode)
            text, info = out; stats = dict(getattr(_tl, "stats", {}) or {}); lang, forced = sel, True
            tconf, lconf = transcript_confidence(stats), None          # NO fabricated 1.0: the selection is not a measurement of recognition quality
            detected, dprob = diag_detect(model, audio) if DIAG_DETECT and text else (None, None)
            if detected and detected != sel and (dprob or 0) >= DIAG_MISMATCH_P: mismatch = detected      # a hint for the UI; the language stays `sel`
            conf, cands = tconf, []
            if text and not script_ok(text, sel): text, reason = "", "wrong_script"      # e.g. Tamil or Urdu script for Telugu speech: never shown, never silently accepted
            uncertain = (not text) or doubtful(stats)
        else:                          # auto: Whisper detects broadly; only six supported languages may be accepted (not reachable from the current UI)
            out = _run_guarded(model, audio, None)
            if out is None: return empty_result("no_speech", None, decode_ms=t_decode)
            text, info = out; whisper_detected = info.language; rk = ranked(info); forced = False
            if not rk:
                # No supported language has any probability. Never leak the
                # original unsupported-language transcript to the frontend.
                lang, conf, cands, text = None, 0.0, [], ""
                reason = "language_uncertain"
            else:
                lang, conf = rk[0]
                second = rk[1][1] if len(rk) > 1 else 0.0
                cands = [{"language": l, "p": round(p, 3)} for l, p in rk[:3] if p > 0]
                if info.language != lang or not script_ok(text, lang, strict=True):
                    out = _run_guarded(model, audio, lang); passes = 2
                    if out is None: return empty_result("no_speech", None, decode_ms=t_decode)
                    text, info = out
                if text and not script_ok(text, lang): text, reason = "", "wrong_script"
            stats = dict(getattr(_tl, "stats", {}) or {}); tconf, lconf = transcript_confidence(stats), conf
            unsupported_won = bool(rk) and whisper_detected not in SUPPORTED
            uncertain = (lang is None or not text or conf < AUTO_MIN or
                         (len(rk) > 1 and conf - second < AUTO_MARGIN) or unsupported_won or doubtful(stats))
            detected, mismatch = lang, None
        if not text and not reason: reason = "no_speech"
        t_whisper = round((time.perf_counter() - t) * 1000)
    finally:
        os.unlink(p)
    timings = {"model_ms": t_model, "decode_ms": t_decode, "whisper_ms": t_whisper, "passes": passes, "total_ms": round((time.perf_counter() - t0) * 1000)}
    timing.emit("transcribe", language=lang, forced=forced, confidence=conf, transcript_confidence=tconf, avg_logprob=stats.get("avg_logprob"), no_speech_prob=stats.get("no_speech_prob"), uncertain=uncertain, **timings)
    return {"text": text, "language": lang, "confidence": None if conf is None else round(conf, 3), "uncertain": uncertain, "forced": forced,
            "candidates": cands, "reason": reason, "message": MESSAGES.get(reason) if reason else None, "timings": timings,
            **_fields(sel, detected=detected, forced=forced, tconf=tconf, lconf=lconf, mismatch=mismatch, stats=stats)}
