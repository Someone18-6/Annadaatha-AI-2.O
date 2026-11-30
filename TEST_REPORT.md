# Annadata AI — verification after Stage 1 language fixes

## Changes in this revision

- `backend/app/speech.py`: automatic language candidates now retain Whisper's **original** probabilities. They are not renormalized after unsupported languages are removed. If no supported language has a probability, the transcript is withheld and the API returns a language-uncertain message. If Whisper's overall top prediction is unsupported, a supported-language re-decode remains marked uncertain.
- `backend/app/lang.py`: script validation now accepts Latin plus the selected supported Indic script and rejects letters from any other script, rather than relying on a partial blacklist of known foreign scripts.
- `frontend/src/App.tsx`: starting a new chat from the home microphone or an example explicitly sends `conversation_id: null`, preventing a stale conversation ID from accidentally attaching the new first turn to the previous conversation.
- `backend/test_app.py`: regression tests cover unsupported-language probability dominance, no supported-language probability, and rejection of Sinhala/Hebrew/Bengali scripts.

## Automated checks run in this environment

| Check | Result | Scope |
|---|---:|---|
| `pytest -q` | **184 passed, 1 skipped** | Backend logic and FastAPI tests; the skipped real-audio suite needs recordings and the real Whisper model |
| `python eval/run_eval.py` | **48/48 passed** | Offline single-turn routing/language/safety regression set; not agronomic accuracy or speech accuracy |
| `node --test tests/voice.test.mjs` | **14 passed** | Browser voice selection and queue logic using the project's mock voice list |
| TypeScript transpile syntax check | **App.tsx and voice.ts passed** | Syntax only; not a substitute for the full Vite type-check/build |

## Not verified here

- Real Whisper accuracy on farmer recordings in English, Hindi, Telugu, Tamil, Kannada or Malayalam. The `audio_samples/<language>/` folders in this ZIP contain only `.gitkeep` files.
- Real Groq responses, because this environment does not contain the user's `.env` or API key.
- Browser microphone recording and actual speech playback.
- Docker image build/startup.
- A fresh Vite/TypeScript production build: frontend dependencies are not installed in this environment and npm's offline cache does not contain them. The previous Stage 1 build passed before the small new-chat-ID change; please run the build below after extracting this revision.

## Run on the project owner's Windows machine

From the project root:

```powershell
docker compose up -d --build
cd frontend
npm install
npm run test:voice
npm run build
cd ..
```

Then test one manually selected language at a time, starting with a short, clear recording. Check the displayed transcript before judging the LLM answer. The browser's missing Telugu/Tamil/Kannada/Malayalam device voices affect spoken output only; they do not establish whether Whisper can understand those languages.

## Important limits

A passing mocked test proves that our code handles the tested conditions; it does not prove that the installed Whisper model accurately understands real speech. `WHISPER_MODEL=base` is still a likely accuracy bottleneck for the Dravidian languages. Compare `base` and `small` using the same recorded clips and their exact reference transcripts before changing the default. Do not claim language accuracy until that evaluation exists.

---
# Phase 2 test report (this sandbox: Python 3.12, Node 22, faster-whisper 1.0.3 package, NO model weights, NO Docker/Chrome/mic/Groq)

| Category | What ran | Result |
|---|---|---|
| Backend unit + MOCKED (original) | `pytest` (184 original tests; 4 lines of helper isolation changed) | 184 passed |
| Backend MOCKED (new) | `backend/test_phase2.py`: language routing for all six languages, Telugu-vs-wrong-Tamil, confidence honesty, script rejection, code-switching, TTS verified/probe/cancel/dedup/chunk/thread/preload tests, diagnostic-harness arithmetic | 59 passed (total **243 passed**, 3 consecutive runs, no flakes) |
| Backend REAL-LIB | real faster-whisper 1.0.3 Silero VAD on silence / white noise / tone (all yield zero speech segments); real PyAV decoder: corrupt bytes -> HTTP 422, valid WAV decoded, silence/short -> friendly 200 | passed (part of the 243) |
| Backend mutation check | 7 re-introduced bugs (fake confidence 1.0, Whisper guessing in manual mode, detection overriding selection, wrong script accepted, cancel ignored, no de-dup, status claiming verified) | each caught by >=1 test |
| Frontend unit/MOCKED | `npm test` (vitest + jsdom): speech core, API contract, Home language routing/review, App default | 31 passed |
| Frontend mutation check | 7 re-introduced bugs ('auto' sent, detected language used for chat, review loses language, autoSpeak=false, awaiting speech, any-voice fallback, no server cancel) | each caught |
| Frontend static | `tsc --noEmit`; `vite build`; clean `npm ci` + build from the lockfile | OK |
| **Real model tests** | Whisper / Mithi inference | **NOT RUN** (no weights/network). Use scripts/diag_whisper.py, scripts/diag_tts.py |
| **Real audio tests** | Telugu/Tamil recordings | **NOT RUN**: `audio_samples/` contains no recordings |
| **Real browser tests** | Chrome voices, autoplay, microphone | **NOT RUN** |
| **Docker tests** | image build, compose up | **NOT RUN** (no Docker here); compose YAML parsed and env keys checked only |
