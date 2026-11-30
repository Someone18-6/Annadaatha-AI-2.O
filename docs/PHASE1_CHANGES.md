# Phase 1: language selection, silence handling, Romanised aliases

## What changed
| Area | Behaviour now |
|---|---|
| Manual selection | `lang.resolve_language()` is the single rule. A selected language always decides the reply language (and Whisper's `language`, and the voice). Speech or script detection can never change it. |
| Typed text in another language | The reply stays in the selected language; the response carries `language_mismatch`; the UI asks "Switch to X / Keep Y". Nothing switches by itself (the old auto-switch and its `language_conflict` field were removed). |
| Language display | Chat page shows **Selected**, **Auto-detected** (or "not used, you chose X" when a language was forced), **Heard in** (language Whisper was told) and **Answer and voice**. API: `selected_language`, `detected_language`, `response_language` (chat) and `selected_language`, `detected_language` (transcribe). |
| Silence / empty audio | `/api/transcribe` returns HTTP 200 with `text:""`, `reason` (`empty`, `too_short`, `silence`, `no_speech`) and a friendly `message`. Whisper is not called for empty/too-short/near-silent audio (peak < `SILENCE_PEAK`, default 0.01; `MIN_AUDIO_SECONDS`, default 0.3). The model's `max() arg is an empty sequence` error is treated as "no speech". Other errors still return 503. |
| Romanised names | `kb.ROMAN_CROPS` / `ROMAN_SYMPTOMS` (10 crops, 4 symptoms, plus Romanised "why" words). `retrieval.match` supports a trailing `$` = whole word only. "bhattada" -> paddy, "haladi" -> yellow. These spellings are AI-written and unreviewed by native speakers. |

## Files changed
`backend/app/speech.py`, `backend/app/lang.py`, `backend/app/main.py`, `backend/app/kb.py`, `backend/app/retrieval.py`, `frontend/src/App.tsx`, `backend/test_app.py`,
new: `backend/test_phase1_logic.py`, `backend/pytest.ini`, `backend/tests_real/*`, `docs/PHASE1_CHANGES.md`; `audio_samples/README.txt`, `.gitignore` (audio ignored).

## Rebuild and test (PowerShell, project folder)
```powershell
docker compose up -d --build
docker compose logs -f backend            # wait for the whisper_warmup line, then Ctrl+C
# mocked + logic tests (mount the backend folder; the image only contains app/):
docker compose run --rm --no-deps -v "${PWD}\backend:/work" -w /work backend sh -c "pip install -q pytest httpx==0.27.2 && python -m pytest -q"
# real-audio tests (needs your recordings, see audio_samples/README.txt):
docker compose run --rm --no-deps -v "${PWD}\audio_samples:/srv/audio_samples:ro" -v "${PWD}\backend\tests_real:/srv/tests_real:ro" -v "${PWD}\backend\pytest.ini:/srv/pytest.ini:ro" backend sh -c "pip install -q pytest && python -m pytest tests_real -v -s -o addopts=''"
```

## Manual test (Chrome, http://localhost:8080)
1. Select **Telugu**, tap the mic, speak Telugu. Expect: Selected Telugu; Auto-detected "not used (you chose Telugu)"; Heard in Telugu; Answer and voice Telugu.
2. Keep Telugu selected, type a Tamil sentence (e.g. `என் நெல் இலைகள் மஞ்சளாகின்றன`). Expect a Telugu answer plus a card "That looks like Tamil, but you selected Telugu" with **Switch to Tamil** / **Keep Telugu**. The selector must not change until you press Switch.
3. Select **Auto-detect**, speak Telugu. Expect Auto-detected Telugu (or the "which language did you speak?" buttons if unsure; never a silent Tamil).
4. Tap the mic and stay silent for 8 s, or tap and stop at once. Expect a friendly message, no error card with "unavailable", no 503 in `docker compose logs backend`.
5. Select Kannada, type `Nanna bhattada elegalu haladi bannakke tiruguttive. Idakke kaaranavenu?`. Expect a Kannada paddy-yellowing answer with sources, not "which crop?".
6. Repeat 1 for Hindi, Tamil, Kannada, Malayalam and English.
