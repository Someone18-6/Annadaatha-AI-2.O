# Post-Stage-1 fixes

This revision makes three targeted changes. The original uploaded ZIP is left untouched.

## 1. Auto-detection uses original Whisper probabilities

Previously, supported-language probabilities were renormalized after dropping unsupported languages. Example:

- Urdu: 0.70
- Telugu: 0.20
- Hindi: 0.05
- Other supported languages: 0.05

After dropping Urdu, Telugu could look like roughly 0.67 confidence. That is misleading. The new code keeps Telugu at 0.20, so it is uncertain and the frontend must not auto-submit it as a clear transcription.

If no supported language has any probability, the transcript is now withheld rather than passing through an unsupported-language transcript.

## 2. Script validation checks the whole writing system

The previous validator used a limited list of foreign Unicode blocks. It could allow scripts not included in that list. The new validator checks Unicode letter names and accepts only Latin plus the selected supported Indic script. It still permits Latin crop names inside Indic-language speech, such as `tomato`.

## 3. New conversations do not reuse a stale ID

The home-page microphone and example buttons can start a new conversation and send the first turn in the same click handler. React state updates are asynchronous, so the send function could still close over the previous conversation ID. Those entry points now explicitly send a null conversation ID for the first turn.

## Files changed

- `backend/app/speech.py`
- `backend/app/lang.py`
- `backend/test_app.py`
- `frontend/src/App.tsx`
- `TEST_REPORT.md`
- `EVAL_REPORT.md` (refreshed by `eval/run_eval.py`)
- `docs/POST_STAGE1_FIXES.md`

## Verification

- Backend: 184 passed, 1 skipped.
- Voice helper tests: 14 passed.
- Offline evaluation: 48/48 passed.
- Real speech, Docker, and a fresh frontend production build remain unverified in this environment. See `TEST_REPORT.md`.
