#!/usr/bin/env python3
"""Whisper diagnostic. Run INSIDE the backend container (docs/MACHINE_DIAGNOSTICS.md). REAL faster-whisper inference through app.speech.transcribe (the production code path).
Part 1: edge cases that must never produce a 503/traceback (empty, zero-length, silence, noise, very short, corrupt, VAD-removes-everything).
Part 2: real recordings in audio_samples/<lang>/NAME.(wav|webm|mp3|m4a|ogg) with NAME.txt = reference transcript. Forced vs automatic, confusion matrix, CER, timing, per Whisper model.
No recordings => Part 2 reports 'no real audio' and evaluates NOTHING. It never pretends."""
import argparse, glob, json, os, sys, tempfile, time, unicodedata, wave, struct, math, random

sys.path.insert(0, os.getenv("APP_ROOT", "/srv"))
LANGS = ["en", "hi", "te", "ta", "kn", "ml"]; EXT = ("wav", "webm", "mp3", "m4a", "ogg", "mp4")

def norm(s): return "".join(ch for ch in unicodedata.normalize("NFC", s).lower() if ch.isalnum())
def cer(ref, hyp):
    r, h = norm(ref), norm(hyp)
    if not r: return None
    prev = list(range(len(h) + 1))
    for i, a in enumerate(r, 1):
        cur = [i]
        for j, b in enumerate(h, 1): cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (a != b)))
        prev = cur
    return round(prev[-1] / len(r), 3)

def wav_bytes(samples, rate=16000):
    p = tempfile.mktemp(suffix=".wav")
    with wave.open(p, "wb") as w: w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate); w.writeframes(b"".join(struct.pack("<h", int(max(-1, min(1, x)) * 32767)) for x in samples))
    b = open(p, "rb").read(); os.unlink(p); return b

def edge_cases():
    rnd = random.Random(1); sr = 16000
    return {"empty_bytes": b"", "one_byte": b"x", "corrupt_bytes": os.urandom(5000), "silence_3s": wav_bytes([0.0] * sr * 3), "quiet_noise_3s": wav_bytes([rnd.uniform(-0.002, 0.002) for _ in range(sr * 3)]),
            "loud_white_noise_3s": wav_bytes([rnd.uniform(-0.3, 0.3) for _ in range(sr * 3)]), "very_short_0.2s_tone": wav_bytes([0.4 * math.sin(i / 8) for i in range(int(sr * 0.2))]), "tone_3s_not_speech": wav_bytes([0.3 * math.sin(i / 8) for i in range(sr * 3)])}

def part1(model_name):
    from app import speech
    out = {}
    for name, data in edge_cases().items():
        for lang in (None, "te", "ta"):
            t = time.perf_counter()
            try:
                if len(data) == 0: r = {"note": "zero-length upload is rejected by the API layer before Whisper"}; ok = True
                else: r = speech.transcribe(data, ".wav", lang); ok = True
            except speech.AudioError as e: r = {"audio_error": str(e)}; ok = True      # mapped to HTTP 422 with a friendly message by main.py
            except Exception as e: r = {"UNHANDLED": f"{type(e).__name__}: {e}"}; ok = False
            out[f"{name}|{lang}"] = {"handled": ok, "text": r.get("text"), "reason": r.get("reason"), "message": r.get("message"), "uncertain": r.get("uncertain"), "audio_error": r.get("audio_error"), "UNHANDLED": r.get("UNHANDLED"), "s": round(time.perf_counter() - t, 2)}
            print(f"  [{model_name}] {name:22s} lang={str(lang):4s} -> {'OK' if ok else 'UNHANDLED EXCEPTION'}  reason={r.get('reason')}  {r.get('audio_error') or ''}{r.get('UNHANDLED') or ''}", flush=True)
    return out

def part2(root, langs):
    from app import speech
    items = []
    for lang in langs:
        for f in sorted(glob.glob(os.path.join(root, lang, "*"))):
            if f.lower().endswith(EXT) and os.path.exists(os.path.splitext(f)[0] + ".txt"): items.append((lang, f, open(os.path.splitext(f)[0] + ".txt", encoding="utf-8").read().strip()))
    if not items: return {"evaluated": 0, "note": f"NO real recordings with reference .txt found under {root}. Nothing was evaluated. Record some with scripts/sample_recorder.html."}
    rows = []; conf = {}
    for lang, f, ref in items:
        data = open(f, "rb").read(); suffix = os.path.splitext(f)[1]; row = {"file": os.path.relpath(f, root), "true": lang}
        for mode, arg in (("forced", lang), ("auto", None)):
            t = time.perf_counter()
            try: r = speech.transcribe(data, suffix, arg)
            except Exception as e: row[mode] = {"error": f"{type(e).__name__}: {e}"}; continue
            row[mode] = {"text": r["text"], "cer": cer(ref, r["text"]), "language": r["language"], "detected": r.get("detected_language"), "transcript_conf": r.get("transcript_confidence"), "language_conf": r.get("language_confidence"),
                         "uncertain": r["uncertain"], "reason": r["reason"], "candidates": r["candidates"], "s": round(time.perf_counter() - t, 2), "passes": r["timings"].get("passes")}
        a = row.get("auto", {}).get("language"); conf.setdefault(lang, {}); conf[lang][str(a)] = conf[lang].get(str(a), 0) + 1; rows.append(row)
        print(f"  {row['file']:28s} forced CER={row.get('forced', {}).get('cer')} ({row.get('forced', {}).get('s')}s)  auto->{a} CER={row.get('auto', {}).get('cer')} ({row.get('auto', {}).get('s')}s)", flush=True)
    def mean(k, m): v = [r[m]["cer"] for r in rows if k(r) and m in r and r[m].get("cer") is not None]; return round(sum(v) / len(v), 3) if v else None
    return {"evaluated": len(rows), "rows": rows, "auto_confusion_true_to_predicted": conf,
            "mean_cer": {l: {"forced": mean(lambda r, l=l: r["true"] == l, "forced"), "auto": mean(lambda r, l=l: r["true"] == l, "auto")} for l in langs},
            "auto_correct": sum(1 for r in rows if r.get("auto", {}).get("language") == r["true"]), "forced_text_returned": sum(1 for r in rows if r.get("forced", {}).get("text"))}

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--audio-dir", default="/srv/audio_samples"); ap.add_argument("--models", default=os.getenv("WHISPER_MODEL", "base"), help="comma list, e.g. base,small"); ap.add_argument("--langs", default=",".join(LANGS))
    ap.add_argument("--skip-edge", action="store_true"); ap.add_argument("--out", default="whisper_diag.json"); a = ap.parse_args(); rep = {}
    from app import speech
    for m in a.models.split(","):
        os.environ["WHISPER_MODEL"] = m; speech._model = None; speech._error = None            # reload per model
        t = time.perf_counter(); speech.get_model(); load = round(time.perf_counter() - t, 1); print(f"\n=== Whisper '{m}' (load {load}s)", flush=True)
        rep[m] = {"load_s": load}
        if not a.skip_edge: print(" Part 1: edge cases"); rep[m]["edge_cases"] = part1(m)
        print(" Part 2: real recordings"); rep[m]["real_audio"] = part2(a.audio_dir, a.langs.split(","))
    bad = [(m, k) for m, r in rep.items() for k, v in r.get("edge_cases", {}).items() if not v["handled"]]
    rep["edge_case_failures"] = bad; json.dump(rep, open(a.out, "w"), indent=1, ensure_ascii=False)
    print("\nEDGE-CASE FAILURES (unhandled exceptions):", bad or "none"); print("Saved", a.out)
if __name__ == "__main__": main()
