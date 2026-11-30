#!/usr/bin/env python3
"""Mithi TTS diagnostic + benchmark. Run it INSIDE the backend container (see docs/MACHINE_DIAGNOSTICS.md). It performs REAL Mithi inference and prints/saves measurements.
It answers, with data: is the ~37 s fixed cost per call a cold start, thread oversubscription, a bf16-on-CPU problem, per-call overhead, or Whisper contention?
Nothing here is mocked. (backend/test_phase2.py exercises the harness functions with a fake model only to prove the arithmetic.)"""
import argparse, gc, json, os, platform, signal, statistics, sys, tempfile, threading, time, wave

sys.path.insert(0, os.getenv("APP_ROOT", "/srv"))
MITHI_DIR = os.getenv("MITHI_DIR", "/models/mithi"); VOICE = os.getenv("MITHI_VOICE", "charvi")
SENT = {"en": "my paddy leaves are turning yellow", "hi": "मेरे धान के पत्ते पीले हो रहे हैं", "te": "నా వరి ఆకులు పసుపు రంగులోకి మారుతున్నాయి",
        "ta": "என் நெல் இலைகள் மஞ்சளாகின்றன", "kn": "ನನ್ನ ಭತ್ತದ ಎಲೆಗಳು ಹಳದಿ ಆಗುತ್ತಿವೆ", "ml": "എന്റെ നെല്ലിന്റെ ഇലകൾ മഞ്ഞയാകുന്നു"}
SHORT = {"en": "Hello.", "hi": "नमस्ते।", "te": "నమస్తే.", "ta": "வணக்கம்.", "kn": "ನಮಸ್ಕಾರ.", "ml": "നമസ്കാരം."}

def texts_for(lang):     # four lengths of the SAME content (timing only; quality is judged by ear from --save-wav)
    s = SENT[lang]; end = "." if lang == "en" else ("।" if lang == "hi" else ".")
    one = s + end
    return {"short": SHORT[lang], "sentence": one, "medium": " ".join([one] * 3), "long": " ".join([one] * 8)}

# ---------------- pure helpers (unit-tested with a fake model) ----------------
def fit_cost(points):
    """points: [(chars, seconds)] -> (fixed_s, s_per_char) by least squares, or None."""
    if len(points) < 3 or len({c for c, _ in points}) < 2: return None
    n = len(points); sx = sum(c for c, _ in points); sy = sum(t for _, t in points); sxx = sum(c * c for c, _ in points); sxy = sum(c * t for c, t in points)
    den = n * sxx - sx * sx
    if den == 0: return None
    m = (n * sxy - sx * sy) / den; return round((sy - m * sx) / n, 3), round(m, 5)

def split_sentences(text):
    try:
        from app.tts import split_for_speech; return split_for_speech(text)
    except Exception:
        import re; return [x.strip() for x in re.split(r"(?<=[.!?।])\s+", text) if x.strip()]

def wav_seconds(path):
    try:
        with wave.open(path) as w: return w.getnframes() / w.getframerate()
    except Exception: return None

class Timeout(Exception): pass
def with_timeout(seconds, fn):
    """SIGALRM timeout (Linux main thread). Falls back to no timeout elsewhere."""
    if not hasattr(signal, "SIGALRM") or threading.current_thread() is not threading.main_thread(): return fn()
    def h(*_): raise Timeout(f"exceeded {seconds}s")
    old = signal.signal(signal.SIGALRM, h); signal.alarm(int(seconds))
    try: return fn()
    finally: signal.alarm(0); signal.signal(signal.SIGALRM, old)

def synth_once(model, text, lang, timeout=300, save=None):
    """One REAL synthesis. Returns dict(ok, gen_s (model.synthesize), save_s, audio_s, rtf, chars, error)."""
    r = {"chars": len(text), "ok": False}
    try:
        t = time.perf_counter(); audio = with_timeout(timeout, lambda: model.synthesize(text, lang=lang, voice=VOICE)); r["gen_s"] = round(time.perf_counter() - t, 3)
        p = save or tempfile.mktemp(suffix=".wav"); t = time.perf_counter(); model.save(audio, p); r["save_s"] = round(time.perf_counter() - t, 3)
        r["audio_s"] = wav_seconds(p); r["rtf"] = round(r["gen_s"] / r["audio_s"], 2) if r["audio_s"] else None; r["ok"] = bool(r["audio_s"])
        if not save and os.path.exists(p): os.unlink(p)
    except BaseException as e: r["error"] = f"{type(e).__name__}: {str(e)[:160]}"
    return r

def rss_mb():
    try:
        import resource; return round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1)     # peak, MB on Linux
    except Exception: return None

def read(path):
    try: return open(path).read().strip()
    except Exception: return None

def env_report():
    flags = ""
    for line in (read("/proc/cpuinfo") or "").splitlines():
        if line.startswith("flags"): flags = line; break
    name = next((l.split(":", 1)[1].strip() for l in (read("/proc/cpuinfo") or "").splitlines() if l.startswith("model name")), None)
    r = {"python": sys.version.split()[0], "platform": platform.platform(), "cpu_model": name, "cpu_count": os.cpu_count(), "affinity": len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else None,
         "cgroup_cpu_max": read("/sys/fs/cgroup/cpu.max") or (read("/sys/fs/cgroup/cpu/cpu.cfs_quota_us"), read("/sys/fs/cgroup/cpu/cpu.cfs_period_us")),
         "cgroup_mem_max": read("/sys/fs/cgroup/memory.max") or read("/sys/fs/cgroup/memory/memory.limit_in_bytes"),
         "cpu_flags": {f: (f" {f} " in flags + " ") for f in ("avx2", "avx512f", "avx512_bf16", "amx_bf16", "avx_vnni")},
         "env": {k: os.getenv(k) for k in ("TTS_THREADS", "WHISPER_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS", "MITHI_DEVICE", "TTS_PRELOAD", "WHISPER_MODEL")}}
    try:
        import torch; r["torch"] = {"version": torch.__version__, "threads": torch.get_num_threads(), "interop_threads": torch.get_num_interop_threads(), "cuda": torch.cuda.is_available(), "mkldnn": torch.backends.mkldnn.is_available()}
    except Exception as e: r["torch"] = {"error": str(e)[:100]}
    return r

def dtype_report(model):
    """Which tensor dtypes does the loaded model use? bf16 on a CPU without avx512_bf16/amx_bf16 is a classic cause of 10x slowdowns."""
    out = {}
    try:
        import torch
        for k, v in vars(model).items():
            if isinstance(v, torch.nn.Module):
                d = {}
                for p in v.parameters(): d[str(p.dtype)] = d.get(str(p.dtype), 0) + p.numel()
                out[k] = d
    except Exception as e: out["error"] = str(e)[:100]
    return out

def try_fp32(model):
    done = []
    try:
        import torch
        for k, v in vars(model).items():
            if isinstance(v, torch.nn.Module): v.float(); done.append(k)
    except Exception as e: return {"converted": done, "error": str(e)[:100]}
    return {"converted": done}

def bench(model, lang, repeats, timeout, save_dir=None):
    """short/sentence/medium/long x repeats, same text each time (repeat 1 = cold for that text). Returns rows + fixed/per-char fit over the warm repeats."""
    rows = []
    for name, text in texts_for(lang).items():
        for i in range(repeats):
            save = os.path.join(save_dir, f"{lang}_{name}_{i + 1}.wav") if save_dir and i == 0 else None
            r = synth_once(model, text, lang, timeout, save); r.update(lang=lang, text=name, repeat=i + 1, rss_mb=rss_mb()); rows.append(r)
            print(f"  {lang} {name:8s} #{i + 1}  chars={r['chars']:4d}  gen={r.get('gen_s', '-')}s  audio={r.get('audio_s')}s  rtf={r.get('rtf')}  {'ERR ' + r['error'] if r.get('error') else ''}", flush=True)
            if r.get("error", "").startswith("Timeout"): break
    warm = [(r["chars"], r["gen_s"]) for r in rows if r.get("ok") and r["repeat"] > 1] or [(r["chars"], r["gen_s"]) for r in rows if r.get("ok")]
    return rows, fit_cost(warm)

def chunk_experiment(model, lang, timeout):
    """The real chunking question: one call for the whole text vs one call per sentence. Reports first-audio time and total time for each."""
    text = texts_for(lang)["long"]; parts = split_sentences(text)
    whole = synth_once(model, text, lang, timeout)
    per = [synth_once(model, p, lang, timeout) for p in parts]
    gen = [p.get("gen_s", 0) for p in per]
    return {"chars": len(text), "n_chunks": len(parts), "whole_s": whole.get("gen_s"), "whole_audio_s": whole.get("audio_s"), "first_chunk_s": gen[0] if gen else None, "chunks_total_s": round(sum(gen), 3),
            "chunk_gen_s": gen, "verdict": ("chunking increases TOTAL time (per-call overhead)" if gen and whole.get("gen_s") and sum(gen) > 1.15 * whole["gen_s"] else "chunking total ~ whole") + (" but first audio arrives sooner" if gen and whole.get("gen_s") and gen[0] < whole["gen_s"] else "")}

def contention(model, lang, whisper_model, timeout):
    """Mithi while Whisper transcribes in a background thread (the real situation when a farmer speaks and an answer is being voiced)."""
    try:
        from faster_whisper import WhisperModel
        import numpy as np
    except Exception as e: return {"error": f"faster-whisper unavailable: {e}"}
    wm = WhisperModel(whisper_model, device="cpu", compute_type="int8"); stop = threading.Event(); n = {"runs": 0}
    audio = (np.sin(np.linspace(0, 2000, 16000 * 8)) * 0.3).astype("float32")
    def loop():
        while not stop.is_set(): list(wm.transcribe(audio, language=lang if lang in ("en", "hi", "te", "ta", "kn", "ml") else "en", vad_filter=False)[0]); n["runs"] += 1
    idle = synth_once(model, texts_for(lang)["sentence"], lang, timeout); th = threading.Thread(target=loop, daemon=True); th.start(); time.sleep(1)
    busy = synth_once(model, texts_for(lang)["sentence"], lang, timeout); stop.set(); th.join(timeout=60)
    return {"idle_gen_s": idle.get("gen_s"), "with_whisper_gen_s": busy.get("gen_s"), "slowdown": round(busy["gen_s"] / idle["gen_s"], 2) if idle.get("gen_s") and busy.get("gen_s") else None, "whisper_runs_during": n["runs"]}

def verdicts(rep):
    v = []; fl = rep["env"]["cpu_flags"]; dt = rep.get("dtypes", {})
    if any("bfloat16" in k for d in dt.values() if isinstance(d, dict) for k in d) and not (fl.get("avx512_bf16") or fl.get("amx_bf16")): v.append("Model uses bfloat16 but this CPU has no avx512_bf16/amx_bf16: bf16 math is emulated and slow. Try --try-fp32.")
    cg = rep["env"]["cgroup_cpu_max"]; cc = rep["env"]["cpu_count"]; th = (rep["env"]["torch"] or {}).get("threads")
    if cc and th and th >= cc and cg and str(cg).split()[0] not in ("max", "None", "-1"): v.append(f"torch uses {th} threads but the container has a CPU quota ({cg}): thread oversubscription is likely. Set TTS_THREADS lower.")
    for lang, b in rep.get("bench", {}).items():
        rows = b["rows"]; cold = next((r for r in rows if r["text"] == "short" and r["repeat"] == 1), None); warm = next((r for r in rows if r["text"] == "short" and r["repeat"] == 2), None)
        if cold and warm and cold.get("gen_s") and warm.get("gen_s") and cold["gen_s"] > 3 * warm["gen_s"]: v.append(f"[{lang}] first call {cold['gen_s']}s vs repeat {warm['gen_s']}s: a COLD-START cost. Warm-up (TTS_PRELOAD) would help.")
        elif warm and warm.get("gen_s", 0) > 10: v.append(f"[{lang}] even a repeated tiny text takes {warm['gen_s']}s: the cost is PER CALL, not cold start. Do not chunk into many requests; investigate threads/bf16/CPU limits.")
        if b.get("fit") and b["fit"][0] > 8: v.append(f"[{lang}] fitted fixed cost {b['fit'][0]}s per call.")
    return v or ["No obvious cause flagged; read the raw numbers."]

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--langs", default="hi,te,ta,kn,ml,en"); ap.add_argument("--threads", default="", help="comma list, e.g. 1,2,4 (thread sweep on --sweep-lang)"); ap.add_argument("--sweep-lang", default="hi")
    ap.add_argument("--repeats", type=int, default=3); ap.add_argument("--timeout", type=int, default=300); ap.add_argument("--quick", action="store_true", help="one language, fewer repeats")
    ap.add_argument("--try-fp32", action="store_true"); ap.add_argument("--with-whisper", default="", help="whisper model name, e.g. base: measure contention"); ap.add_argument("--chunks", action="store_true", help="whole vs per-sentence experiment")
    ap.add_argument("--save-wav", default="", help="directory for listening tests"); ap.add_argument("--out", default="tts_diag.json"); a = ap.parse_args()
    langs = a.langs.split(",")[:1] if a.quick else a.langs.split(","); rep = {"env": env_report(), "args": vars(a)}
    print("ENV:", json.dumps(rep["env"], indent=1, ensure_ascii=False), flush=True)
    if a.threads and not os.getenv("TTS_THREADS"): pass
    import torch
    t = time.perf_counter()
    try: from mithi_tts import Mithi
    except Exception as e: rep["fatal"] = f"cannot import mithi_tts: {e}"; json.dump(rep, open(a.out, "w"), indent=1); sys.exit(rep["fatal"])
    rep["import_s"] = round(time.perf_counter() - t, 2); t = time.perf_counter()
    kw = {"device": os.environ["MITHI_DEVICE"]} if os.getenv("MITHI_DEVICE") else {}
    model = Mithi(MITHI_DIR, **kw); rep["init_s"] = round(time.perf_counter() - t, 2); rep["rss_after_init_mb"] = rss_mb(); rep["dtypes"] = dtype_report(model); gc.collect()
    print(f"import {rep['import_s']}s, init {rep['init_s']}s, rss {rep['rss_after_init_mb']} MB, dtypes {rep['dtypes']}", flush=True)
    if a.save_wav: os.makedirs(a.save_wav, exist_ok=True)
    rep["bench"] = {}
    for lang in langs:
        print(f"== {lang}", flush=True); rows, fit = bench(model, lang, 2 if a.quick else a.repeats, a.timeout, a.save_wav or None); rep["bench"][lang] = {"rows": rows, "fit": fit, "fit_note": "(fixed seconds per call, seconds per char), warm repeats"}
    if a.threads:
        rep["threads"] = {}
        for n in [int(x) for x in a.threads.split(",")]:
            torch.set_num_threads(n); synth_once(model, texts_for(a.sweep_lang)["short"], a.sweep_lang, a.timeout)       # warm for this setting
            rs = [synth_once(model, texts_for(a.sweep_lang)["sentence"], a.sweep_lang, a.timeout) for _ in range(2)]
            rep["threads"][str(n)] = {"gen_s": [r.get("gen_s") for r in rs], "rtf": [r.get("rtf") for r in rs], "errors": [r.get("error") for r in rs if r.get("error")]}; print(f"  threads={n}: {rep['threads'][str(n)]}", flush=True)
    if a.chunks: rep["chunking"] = {l: chunk_experiment(model, l, a.timeout) for l in langs[:2]}; print("chunking:", json.dumps(rep["chunking"], ensure_ascii=False), flush=True)
    if a.with_whisper: rep["contention"] = contention(model, langs[0], a.with_whisper, a.timeout); print("contention:", rep["contention"], flush=True)
    if a.try_fp32:
        rep["fp32"] = try_fp32(model); rows, fit = bench(model, langs[0], 2, a.timeout); rep["fp32"].update(rows=[{k: r.get(k) for k in ("text", "repeat", "gen_s", "rtf")} for r in rows], fit=fit); print("fp32:", rep["fp32"], flush=True)
    rep["peak_rss_mb"] = rss_mb(); rep["verdicts"] = verdicts(rep)
    json.dump(rep, open(a.out, "w"), indent=1, ensure_ascii=False); print("\nVERDICTS:"); [print(" -", x) for x in rep["verdicts"]]; print("\nSaved", a.out)

if __name__ == "__main__": main()
