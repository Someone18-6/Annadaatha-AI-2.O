"""REAL-AUDIO tests: the real faster-whisper model on YOUR recordings. No fake model, no text-to-speech audio.
They skip (never fake-pass) when faster-whisper or the recordings are missing. Run them as described in tests_real/README.md.
Whisper model = $WHISPER_MODEL (default base, the same as Docker). Results depend on that model: a failure means the model/thresholds need work, not that the test is wrong."""
import os, wave
import numpy as np, pytest
from conftest import clips
pytest.importorskip("faster_whisper", reason="faster-whisper not installed (run inside the backend container)")
from app import speech
from app.lang import LANGUAGES, detect_text
pytestmark = pytest.mark.real_audio
SIX = list(LANGUAGES)

def _run(path, language=None):
    return speech.transcribe(open(path, "rb").read(), os.path.splitext(path)[1], language)
def _need(lang, n=1):
    c = clips(lang)
    if len(c) < n: pytest.skip(f"no recordings for '{lang}' in audio_samples/{lang}/ (need {n}); see audio_samples/README.txt")
    return c
def _all(lang): return [pytest.param(p, t, id=os.path.basename(p)) for p, t in clips(lang)] or [pytest.param(None, None, id="no-recordings")]

@pytest.mark.parametrize("path,text", _all("te"))
def test_real_telugu_forced_telugu_is_transcribed_in_telugu(path, text):
    if not path: _need("te")
    r = _run(path, "te"); assert r["text"] and detect_text(r["text"])[0] == "te", r
@pytest.mark.parametrize("path,text", _all("ta"))
def test_real_tamil_forced_tamil_is_transcribed_in_tamil(path, text):
    if not path: _need("ta")
    r = _run(path, "ta"); assert r["text"] and detect_text(r["text"])[0] == "ta", r

@pytest.mark.parametrize("lang,other", [("te", "ta"), ("ta", "te")])
def test_real_auto_detect_is_never_confidently_wrong_between_telugu_and_tamil(lang, other):
    """Auto mode may be unsure (that is allowed: the app then asks), but it must never be CERTAIN of the wrong one."""
    wrong = []
    for path, _ in _need(lang):
        r = _run(path)
        if r["language"] == other and not r["uncertain"]: wrong.append((os.path.basename(path), r["language"], r["confidence"], r["candidates"]))
    assert not wrong, f"confidently {other} for {lang} speech: {wrong}"
@pytest.mark.parametrize("lang", ["te", "ta"])
def test_real_auto_detect_report_accuracy(lang, capsys):
    """Not a pass/fail accuracy claim: prints what auto-detect really did on your clips (read with `pytest -s`)."""
    cs = _need(lang); rows = [(os.path.basename(p), (r := _run(p))["language"], r["confidence"], r["uncertain"], r["timings"]["whisper_ms"]) for p, _ in cs]
    ok = sum(1 for _, l, _, u, _ in rows if l == lang)
    with capsys.disabled(): print(f"\n[{lang}] auto-detect correct {ok}/{len(rows)}; " + "; ".join(f"{n}: {l} {c:.2f}{' UNSURE' if u else ''} {ms}ms" for n, l, c, u, ms in rows))

@pytest.mark.parametrize("lang", ["te", "ta"])
def test_real_manual_selection_overrides_wrong_language_clip(lang):
    """A Tamil clip with Telugu forced (and vice versa) must NOT come back as the other language's confident text: it is either empty/flagged or in the selected script."""
    other = "ta" if lang == "te" else "te"
    for path, _ in _need(other):
        r = _run(path, lang)
        assert r["forced"] and r["language"] == lang and r["selected_language"] == lang
        assert (not r["text"]) or detect_text(r["text"])[0] in (lang, "en"), r

@pytest.mark.parametrize("lang", SIX)
def test_real_all_six_languages_forced_transcription_uses_own_script(lang):
    for path, _ in _need(lang):
        r = _run(path, lang); assert r["text"], r
        assert detect_text(r["text"])[0] in (lang, "en") and r["selected_language"] == lang and r["detected_language"] is None

# ---------- silence / empty / noise through the REAL model (no fake): the 'max() arg is an empty sequence' bug ----------
def _wav(tmp_path, samples, name="x.wav"):
    p = tmp_path / name
    with wave.open(str(p), "wb") as w: w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000); w.writeframes((np.clip(samples, -1, 1) * 32767).astype("<i2").tobytes())
    return str(p)
@pytest.mark.parametrize("lang", [None, "te", "ta", "en"])
@pytest.mark.parametrize("kind", ["digital_silence", "very_quiet_noise", "room_noise", "half_second_click"])
def test_real_model_never_raises_on_silence_or_noise(tmp_path, kind, lang):
    n = 16000 * 3; rng = np.random.default_rng(0)
    s = {"digital_silence": np.zeros(n), "very_quiet_noise": rng.normal(0, 0.0005, n), "room_noise": rng.normal(0, 0.02, n),
         "half_second_click": np.concatenate([np.zeros(n // 2), np.hanning(800) * 0.5, np.zeros(n)])}[kind]
    r = _run(_wav(tmp_path, s), lang)               # must return, never raise
    assert r["text"] == "" or isinstance(r["text"], str)
    if kind in ("digital_silence", "very_quiet_noise"): assert r["text"] == "" and r["reason"] in ("silence", "no_speech") and r["message"]
