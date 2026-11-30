# Real-audio tests (separate from the mocked tests)

| Suite | File | Uses | Needs |
|---|---|---|---|
| Mocked / logic | `test_app.py`, `test_phase1_logic.py` | our real code, FAKE Whisper/Mithi/Groq where marked | nothing (pytest; `test_app.py` also needs fastapi + httpx) |
| **Real audio** | `tests_real/test_real_audio.py` | the REAL faster-whisper model and YOUR recordings | recordings in `audio_samples/` (see its README.txt) |

The default `pytest` run ignores `tests_real/` (see `pytest.ini`). Tests skip, never silently pass, when recordings are missing.
What the Telugu/Tamil real tests check: forced Telugu/Tamil gives text in the right script; auto-detect is never *confidently* wrong between te and ta (being unsure is allowed because the app then asks the farmer); a manual selection is never overridden by what the clip sounds like; silence/noise never raises.
They do NOT claim an accuracy percentage: `test_real_auto_detect_report_accuracy` prints the real per-clip result.

## Run inside Docker (PowerShell, from the project folder)
```powershell
docker compose build backend
docker compose run --rm --no-deps `
  -v "${PWD}\audio_samples:/srv/audio_samples:ro" `
  -v "${PWD}\backend\tests_real:/srv/tests_real:ro" `
  -v "${PWD}\backend\pytest.ini:/srv/pytest.ini:ro" `
  backend sh -c "pip install -q pytest && python -m pytest tests_real -v -s -o addopts=''"
```
(The Whisper model comes from the existing `model-cache` volume, so nothing is downloaded again. Add `-e WHISPER_MODEL=small` to compare models.)
