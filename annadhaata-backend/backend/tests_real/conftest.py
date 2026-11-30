import glob, os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))      # make `app` importable
SAMPLES = os.environ.get("AUDIO_SAMPLES_DIR") or next((p for p in ("/srv/audio_samples", os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "audio_samples")) if os.path.isdir(p)), "")
EXTS = (".wav", ".webm", ".m4a", ".mp3", ".ogg")

def clips(lang: str):
    """[(path, expected_text)] for audio_samples/<lang>/*.<audio> that also has a same-named .txt"""
    out = []
    for f in sorted(glob.glob(os.path.join(SAMPLES, lang, "*"))):
        base, ext = os.path.splitext(f)
        if ext.lower() in EXTS and os.path.isfile(base + ".txt"): out.append((f, open(base + ".txt", encoding="utf-8").read().strip()))
    return out
