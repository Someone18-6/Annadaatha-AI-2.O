"""Pluggable server-side TTS. TTS_ENGINE=mithi (default) | indicf5. If the engine is not ready the frontend uses the browser voice and labels it a fallback.
Mithi v1 Flash (Oomni/mithi-v1-flash, Apache-2.0): 11 languages incl. en/hi/te/ta/kn/ml, voices satvik/charvi, CPU capable, 24 kHz WAV, API Mithi(dir).synthesize(text, lang=, voice=).
Only v1 was found; a 'v2' folder with the same API can be used by pointing MITHI_DIR at it (unverified).
IndicF5 needs per-language reference clips (see backend/tts_refs/README.md)."""
import array, hashlib, io, os, re, sys, tempfile, threading, time, wave
from collections import OrderedDict
from importlib.util import find_spec
from . import timing

ENGINE = os.getenv("TTS_ENGINE", "mithi")
MITHI_DIR = os.getenv("MITHI_DIR", "/models/mithi"); MITHI_VOICE = os.getenv("MITHI_VOICE", "charvi")
REF_DIR = os.getenv("TTS_REF_DIR", "/srv/tts_refs")
SIX = ["en", "hi", "te", "ta", "kn", "ml"]; INDIC = ["hi", "te", "ta", "kn", "ml"]
MAX_CHARS = 1500
_model = None; _lock = threading.Lock(); _err = None; _init_ms = None
_gen_lock = threading.Lock(); _cache: OrderedDict = OrderedDict(); _CACHE_MAX = int(os.getenv("TTS_CACHE_MAX", "120"))
# --- Phase 2: honest readiness, cancellation, de-duplication ---
MIN_PROBE_SECONDS = 0.15
_cache_lock = threading.Lock(); _inflight: dict = {}; _waiting = 0; _cancelled: OrderedDict = OrderedDict(); _probe: dict = {}
_samples: list = []      # recent REAL (uncached) syntheses as (chars, ms): evidence for the chunking policy

def latency_model() -> dict | None:
    """Least-squares fit ms = fixed + per_char * chars over recent real syntheses; None until there are >=4 samples spanning clearly different lengths.
    The frontend uses it to pick sentence chunks (small fixed cost) or two coarse chunks (large fixed cost)."""
    pts = list(_samples)[-30:]
    if len(pts) < 4 or max(c for c, _ in pts) < 2 * max(min(c for c, _ in pts), 1): return None
    n = len(pts); sx = sum(c for c, _ in pts); sy = sum(m for _, m in pts); sxx = sum(c * c for c, _ in pts); sxy = sum(c * m for c, m in pts)
    den = n * sxx - sx * sx
    if den == 0: return None
    slope = (n * sxy - sx * sy) / den; fixed = (sy - slope * sx) / n
    return {"samples": n, "fixed_ms": round(max(fixed, 0.0)), "ms_per_char": round(max(slope, 0.0), 2)}

class Cancelled(Exception): """The browser cancelled this speech session (farmer spoke again / new answer) before synthesis started."""

def cancel(session: str | None) -> None:
    """Mark a speech session obsolete: chunks of it that have not STARTED generating are dropped. A chunk already inside the model cannot be interrupted."""
    if not session: return
    with _cache_lock:
        _cancelled[session] = time.time()
        while len(_cancelled) > 500: _cancelled.popitem(last=False)

def _check(session) -> None:
    if session and session in _cancelled: raise Cancelled()

def validate_wav(b: bytes, strict: bool = False) -> dict:
    """Is this real audio? strict (used by probes): parseable, long enough and not silent. Non-strict (every request): non-empty WAV."""
    if not b or len(b) < 44: return {"ok": False, "error": "empty audio"}
    if b[:4] != b"RIFF": return {"ok": False, "error": "output is not a WAV file"}
    try:
        with wave.open(io.BytesIO(b)) as w:
            n, rate, width, ch = w.getnframes(), w.getframerate(), w.getsampwidth(), w.getnchannels(); frames = w.readframes(n) if strict else b""
    except Exception as e:                       # e.g. float-PCM WAV that the stdlib cannot parse: only header and size could be checked
        return {"ok": not strict, "error": f"unreadable WAV: {e}" if strict else None, "seconds": None, "note": "format not checked"}
    sec = n / rate if rate else 0.0; out = {"ok": n > 0, "error": None if n > 0 else "zero audio frames", "seconds": round(sec, 2), "rate": rate, "channels": ch}
    if strict and out["ok"]:
        if sec < MIN_PROBE_SECONDS: out.update(ok=False, error=f"audio too short ({sec:.2f}s)")
        elif width == 2:
            peak = max((abs(x) for x in array.array("h", frames[: len(frames) // 2 * 2])), default=0) / 32768
            out["peak"] = round(peak, 3)
            if peak < 0.01: out.update(ok=False, error="audio is silent")
    return out

WARMUP = {"en": "Hello.", "hi": "नमस्ते।", "te": "నమస్తే.", "ta": "வணக்கம்.", "kn": "ನಮಸ್ಕಾರ.", "ml": "നമസ്കാരം."}

def _has_module(n: str) -> bool:
    if n in sys.modules: return True
    try: return find_spec(n) is not None
    except (ImportError, ValueError): return False

def _mithi_problem() -> str:
    if not os.path.isdir(MITHI_DIR): return f"Mithi model folder not found at {MITHI_DIR} (build with WITH_MITHI=true or set MITHI_DIR)"
    if MITHI_DIR not in sys.path: sys.path.insert(0, MITHI_DIR)
    return "" if _has_module("mithi_tts") else "mithi_tts is not importable (its requirements are not installed)"

def _ref(lang: str):
    d = os.path.join(REF_DIR, lang); need = {n: os.path.join(d, n) for n in ("ref.wav", "ref.txt", "LICENSE.txt")}
    missing = [n for n, p in need.items() if not os.path.isfile(p)]
    return (None, missing) if missing else (need, [])

def status() -> dict:
    langs = {}
    if ENGINE == "mithi":
        why = _mithi_problem()
        for l in SIX: langs[l] = {"available": not why, "reason": why}
    else:
        deps = all(_has_module(m) for m in ("torch", "transformers", "soundfile", "numpy"))
        for l in SIX:
            if l == "en": langs[l] = {"available": False, "reason": "IndicF5 does not list English; the device voice is used."}; continue
            _, missing = _ref(l)
            reason = ("missing reference files: " + ", ".join(missing)) if missing else ("" if deps else "IndicF5 dependencies not installed")
            langs[l] = {"available": not missing and deps, "reason": reason}
    for l in SIX:       # `available` = configured and importable. `verified` = a real, validated synthesis has succeeded (probe or earlier request).
        st = _probe.get(l) or {}; langs[l].update(verified=st.get("state", "unverified"), probe={k: st.get(k) for k in ("ms", "audio_s", "error", "peak")})
    torch = sys.modules.get("torch")
    return {"engine": ENGINE, "voice": MITHI_VOICE if ENGINE == "mithi" else None, "model_loaded": _model is not None, "init_ms": _init_ms, "cached_clips": len(_cache), "error": _err,
            "latency": latency_model(), "threads": {"TTS_THREADS": os.getenv("TTS_THREADS"), "torch": torch.get_num_threads() if torch else None, "cpu_count": os.cpu_count()}, "languages": langs}

def _join_wav(parts: list[bytes]) -> bytes:
    if len(parts) == 1: return parts[0]
    out = io.BytesIO(); params = None; frames = []
    for p in parts:
        with wave.open(io.BytesIO(p)) as w:
            params = params or w.getparams(); frames.append(w.readframes(w.getnframes()))
    with wave.open(out, "wb") as w: w.setparams(params); [w.writeframes(f) for f in frames]
    return out.getvalue()

def _mithi(text: str, lang: str, session=None) -> bytes:
    global _model, _err, _init_ms
    with _lock:
        if _model is None:
            try:
                t = time.perf_counter()
                if os.getenv("TTS_THREADS") and _has_module("torch"):
                    import torch; torch.set_num_threads(int(os.environ["TTS_THREADS"]))
                from mithi_tts import Mithi
                _model = Mithi(MITHI_DIR, **({"device": os.environ["MITHI_DEVICE"]} if os.getenv("MITHI_DEVICE") else {})); _err = None; _init_ms = round((time.perf_counter() - t) * 1000)
                timing.emit("mithi_init", ms=_init_ms)
            except Exception as e: _err = str(e); raise
    parts = []
    for chunk in [c.strip() for c in text.split("\n\n") if c.strip()]:
        _check(session)
        with _gen_lock:
            _check(session)               # cancelled while waiting for the model: skip the (expensive) generation
            t = time.perf_counter(); audio = _model.synthesize(chunk, lang=lang, voice=MITHI_VOICE); model_ms = round((time.perf_counter() - t) * 1000)
        t = time.perf_counter()
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f: path = f.name
        try: _model.save(audio, path); parts.append(open(path, "rb").read())
        finally: os.unlink(path)
        timing.emit("tts_chunk", lang=lang, chars=len(chunk), model_ms=model_ms, save_ms=round((time.perf_counter() - t) * 1000))
    return _join_wav(parts)

def _indicf5(text: str, lang: str, session=None) -> bytes:
    global _model, _err
    import numpy as np, soundfile as sf
    refs, _ = _ref(lang); ref_text = open(refs["ref.txt"], encoding="utf-8").read().strip()
    with _lock:
        if _model is None:
            try:
                from transformers import AutoModel
                _model = AutoModel.from_pretrained("ai4bharat/IndicF5", trust_remote_code=True); _err = None
            except Exception as e: _err = str(e); raise
    parts = []
    for chunk in [p.strip() for p in text.split("\n\n") if p.strip()]:
        _check(session)
        a = _model(chunk, ref_audio_path=refs["ref.wav"], ref_text=ref_text)
        if getattr(a, "dtype", None) == np.int16: a = a.astype(np.float32) / 32768.0
        parts.append(np.array(a, dtype=np.float32))
    buf = io.BytesIO(); sf.write(buf, np.concatenate(parts), 24000, format="WAV"); return buf.getvalue()

def wav_seconds(b: bytes) -> float:
    try:
        with wave.open(io.BytesIO(b)) as w: return w.getnframes() / w.getframerate()
    except Exception: return 0.0

def split_for_speech(text: str, first_max: int = 110, max_len: int = 200) -> list[str]:
    """Sentence-aware chunks for incremental playback. Never cuts a word; the FIRST chunk is kept short so audio can start early.
    Mithi streaming support is unverified, so chunking (not model streaming) is what makes the first audio arrive sooner."""
    text = re.sub(r"https?://\S+", "", text)
    sents = [x.strip() for x in re.split(r"(?<=[.!?।॥])\s+|\n+", text) if x.strip()]
    pieces = []
    for sn in sents:
        lim = max_len if pieces else first_max + 30   # the first piece is cut shorter so audio can start early
        while len(sn) > lim:                         # very long sentence: break at a comma/space, never mid-word
            cut = max(sn.rfind(sep, 0, lim) for sep in (", ", "، ", " "))
            cut = cut if cut > 40 else lim; pieces.append(sn[:cut].strip(" ,")); sn = sn[cut:].strip(); lim = max_len
        if sn: pieces.append(sn)
    chunks: list[str] = []
    for pc in pieces:
        if chunks and len(chunks) > 1 and len(chunks[-1]) + 1 + len(pc) <= max_len: chunks[-1] += " " + pc
        elif len(chunks) == 1 and len(chunks[0]) + 1 + len(pc) <= first_max: chunks[0] += " " + pc
        else: chunks.append(pc)
    return chunks or ([text.strip()] if text.strip() else [])

def synthesize(text: str, lang: str, session: str | None = None, warm: bool = False) -> bytes:
    """Return WAV bytes (cached). Raises RuntimeError with a farmer-safe message when unavailable, Cancelled if the session was cancelled.
    Identical concurrent requests share ONE synthesis. `warm` marks start-up/probe work so it never counts as a waiting farmer."""
    global _waiting
    if not status()["languages"].get(lang, {}).get("available"): raise RuntimeError("Natural voice is not set up for this language.")
    if len(text) > MAX_CHARS: raise RuntimeError("Text too long for natural voice.")
    key = hashlib.sha1(f"{ENGINE}|{MITHI_VOICE}|{lang}|{text}".encode()).hexdigest()
    with _cache_lock:
        if key in _cache: _cache.move_to_end(key); timing.emit("tts", cached=True, lang=lang, chars=len(text)); return _cache[key]
        slot = _inflight.get(key); owner = slot is None
        if owner: slot = _inflight[key] = {"event": threading.Event(), "result": None, "error": None}
    if not owner:                                         # a duplicate request: wait for the first one instead of generating again
        slot["event"].wait(timeout=float(os.getenv("TTS_DEDUP_WAIT", "300")))
        if isinstance(slot["error"], Cancelled): return synthesize(text, lang, session, warm)     # the first requester left; this one still wants the audio
        if slot["error"]: raise slot["error"]
        if slot["result"] is None: raise RuntimeError("Natural voice timed out.")
        timing.emit("tts", cached=True, deduplicated=True, lang=lang, chars=len(text)); return slot["result"]
    if not warm:
        with _cache_lock: _waiting += 1
    try:
        t = time.perf_counter(); first = _model is None
        out = _mithi(text, lang, session) if ENGINE == "mithi" else _indicf5(text, lang, session)
        v = validate_wav(out)
        if not v["ok"]: raise RuntimeError("Natural voice produced no audio.")
        ms = round((time.perf_counter() - t) * 1000); sec = wav_seconds(out)
        timing.emit("tts", cached=False, lang=lang, chars=len(text), synth_ms=ms, audio_s=round(sec, 2), rtf=round(ms / 1000 / sec, 2) if sec else None, included_model_init=first)
        with _cache_lock:
            if not first: _samples.append((len(text), ms)); del _samples[:-60]     # skip the cold call: it includes model loading
            _cache[key] = out
            while len(_cache) > _CACHE_MAX: _cache.popitem(last=False)
            if (_probe.get(lang) or {}).get("state") != "verified" and sec >= MIN_PROBE_SECONDS: _probe[lang] = {"state": "verified", "ms": ms, "audio_s": round(sec, 2), "error": None, "via": "request"}
        slot["result"] = out; return out
    except BaseException as e:
        slot["error"] = e; raise
    finally:
        if not warm:
            with _cache_lock: _waiting -= 1
        slot["event"].set()
        with _cache_lock: _inflight.pop(key, None)

def probe(lang: str, force: bool = False) -> dict:
    """GENUINE readiness test: synthesise the warm-up word, then check the audio really is audio (parseable, long enough, not silent). Blocking; can take as long as one synthesis."""
    st = _probe.get(lang)
    if st and st.get("state") == "verified" and not force: return dict(st)
    if not status()["languages"].get(lang, {}).get("available"):
        _probe[lang] = {"state": "failed", "error": status()["languages"].get(lang, {}).get("reason") or "unsupported language"}; return dict(_probe[lang])
    _probe[lang] = {"state": "running", "error": None}
    if force:
        with _cache_lock: _cache.pop(hashlib.sha1(f"{ENGINE}|{MITHI_VOICE}|{lang}|{WARMUP[lang]}".encode()).hexdigest(), None)
    t = time.perf_counter()
    try:
        wav = synthesize(WARMUP[lang], lang, warm=True); v = validate_wav(wav, strict=True); ms = round((time.perf_counter() - t) * 1000)
        _probe[lang] = {"state": "verified" if v["ok"] else "failed", "ms": ms, "audio_s": v.get("seconds"), "peak": v.get("peak"), "error": v.get("error")}
    except Exception as e:
        _probe[lang] = {"state": "failed", "ms": round((time.perf_counter() - t) * 1000), "error": (str(e) or type(e).__name__)[:200]}
    timing.emit("tts_probe", lang=lang, **{k: v for k, v in _probe[lang].items() if k != "error"}, error=_probe[lang].get("error"))
    return dict(_probe[lang])

def start_probe(lang: str) -> dict:
    """Non-blocking probe: returns the current state and starts a background probe if none is running or verified."""
    st = _probe.get(lang) or {}
    if st.get("state") in ("running", "verified"): return dict(st)
    _probe[lang] = {"state": "running", "error": None}
    threading.Thread(target=probe, args=(lang, True), daemon=True).start()
    return dict(_probe[lang])

def _warm_langs() -> list[str]:
    v = os.getenv("TTS_WARMUP", "all").strip().lower()
    return [] if v in ("", "none", "false") else SIX if v in ("all", "true") else [x.strip() for x in v.split(",") if x.strip() in SIX]

def preload() -> None:
    """Load the model and warm/probe the chosen languages. Yields as soon as a REAL request is waiting, so a farmer never queues behind warm-up (one in-flight warm-up synthesis cannot be interrupted)."""
    if ENGINE == "mithi" and not status()["languages"]["en"]["available"]: return
    for lang in _warm_langs():
        if _waiting: timing.emit("tts_warmup_yielded", lang=lang); break
        t = time.perf_counter(); st = probe(lang)
        timing.emit("tts_warmup" if st["state"] == "verified" else "tts_warmup_failed", lang=lang, ms=round((time.perf_counter() - t) * 1000), audio_s=st.get("audio_s"), error=st.get("error"))
