"""REAL Whisper test on YOUR recordings.  Put files in audio_samples/<lang>/<name>.<wav|mp3|webm|m4a> with the exact spoken sentence in <name>.txt,
then run:  python scripts/whisper_audio_eval.py   (first run downloads the model; WHISPER_MODEL=tiny|base|small).
Reports detected language, confidence, character error rate (CER) and time per clip -> WHISPER_REPORT.md."""
import glob, os, statistics, sys, time
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, os.path.join(ROOT, "backend"))
from app import speech
def cer(a: str, b: str) -> float:
    a, b = a.strip().lower(), b.strip().lower(); d = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        p, d[0] = d[0], i
        for j, y in enumerate(b, 1): p, d[j] = d[j], min(d[j] + 1, d[j - 1] + 1, p + (x != y))
    return d[len(b)] / max(len(a), 1)
rows = []
for f in sorted(glob.glob(os.path.join(ROOT, "audio_samples", "*", "*"))):
    if f.endswith(".txt"): continue
    lang = os.path.basename(os.path.dirname(f)); ref = open(os.path.splitext(f)[0] + ".txt", encoding="utf-8").read()
    t = time.perf_counter(); r = speech.transcribe(open(f, "rb").read(), os.path.splitext(f)[1]); s = time.perf_counter() - t
    rows.append((lang, os.path.basename(f), r["language"], round(r["confidence"], 2), r["uncertain"], round(cer(ref, r["text"]), 2), round(s, 1), r["text"]))
if not rows: sys.exit("no audio found in audio_samples/<lang>/")
L = [f"# Whisper audio report (model {speech.status()['model']})", "", "| lang | file | detected | conf | uncertain | CER | sec | transcript |", "|---|---|---|---|---|---|---|---|"]
L += ["| " + " | ".join(map(str, r)) + " |" for r in rows]
for lang in sorted({r[0] for r in rows}):
    xs = [r for r in rows if r[0] == lang]
    L.append(f"\n{lang}: language detected correctly {sum(r[2] == lang for r in xs)}/{len(xs)}, median CER {statistics.median(r[5] for r in xs):.2f}")
open(os.path.join(ROOT, "WHISPER_REPORT.md"), "w", encoding="utf-8").write("\n".join(L) + "\n"); print("\n".join(L))
