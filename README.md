# Annadaatha AI: Backend
 
FastAPI service behind Annadaatha AI, a voice-first crop-problem assistant for Indian farmers. It supports English, Hindi, Telugu, Tamil, Kannada and Malayalam.
 
The backend turns a farmer's speech into text, finds relevant passages in a small knowledge base, asks an LLM to write a short answer from those passages only, checks the reply for safety, and can synthesise the answer as speech.
 
> Prototype status: this is a hackathon prototype. The knowledge base is 17 pages (mostly TNAU, some ICAR/HPAU/IIWBR) and has not been expert-reviewed. Replies never contain dosages or amounts. See `TEST_REPORT.md` and `EVAL_REPORT.md` for what was and was not tested.
 
## How an answer is made
 
```
audio ──► Whisper (faster-whisper) ──► transcript + language
                                           │
text ──────────────────────────────────────┤
                                           ▼
                  language resolution (manual selection always wins)
                                           ▼
              retrieval over knowledge/*.json (with provenance)
                                           ▼
            Groq LLM writes a short reply from those passages only
                                           ▼
     safety validator (blocks doses/amounts, links, wrong language, over-long)
                                           ▼
                      reply + sources  ──► optional TTS (Mithi)
```
 
If the LLM fails (rate limit, bad key, timeout, blocked reply), a rule-based fallback answers. The API and UI label it as a fallback and it does not pretend to be AI.
 
## Folder layout
 
```
annadata-backend/
├── backend/
│   ├── app/            # the FastAPI application
│   │   ├── main.py       # routes and start-up preload
│   │   ├── engine.py     # retrieval -> LLM -> safety -> reply
│   │   ├── llm.py        # Groq client
│   │   ├── speech.py     # faster-whisper STT and transcript-quality checks
│   │   ├── tts.py        # Mithi TTS (and optional IndicF5)
│   │   ├── lang.py       # language detection and routing
│   │   ├── retrieval.py  # knowledge loading and search
│   │   ├── safety.py     # output validator
│   │   ├── kb.py         # built-in UI strings and prototype notes
│   │   ├── db.py         # SQLite conversation storage
│   │   └── timing.py     # per-request timing logs
│   ├── knowledge/      # source pages as JSON (see knowledge/README.md)
│   ├── tts_refs/       # reference clips for IndicF5 (optional)
│   ├── tests_real/     # tests with the real Whisper model and your own recordings
│   ├── test_app.py, test_phase1_logic.py, test_phase2.py
│   ├── requirements.txt, requirements-tts.txt, pytest.ini
│   ├── Dockerfile
│   └── .dockerignore
├── scripts/            # live checks and diagnostics
├── eval/               # offline evaluation (dataset.py, run_eval.py)
├── audio_samples/      # your recordings per language (not committed)
├── docs/               # design notes and test notes
├── .env.example
├── EVAL_REPORT.md
└── TEST_REPORT.md
```
 
`scripts/` and `eval/` find the backend through `../backend`, and `tests_real/` finds recordings in `../../audio_samples`. Keep these folders side by side as shown.
 
## Requirements
 
- Python 3.11
- A Groq API key (`GROQ_API_KEY`)
- For Docker: Docker Desktop
- Optional: a Hugging Face token (`HF_TOKEN`) for model downloads
## Configuration
 
Copy `.env.example` to `.env` and fill in your values.
 
```powershell
copy .env.example .env
```
 
Never commit `.env` and never paste your key into `.env.example`.
 
| Variable | Default | What it does |
|---|---|---|
| `GROQ_API_KEY` | none | Key for the LLM. Without it the fallback answers. |
| `GROQ_MODEL` | `llama-3.3-70b-versatile` | LLM model name. `docker-compose.yml` in the main project sets `openai/gpt-oss-120b`. |
| `LLM_REASONING_EFFORT` | `low` | For gpt-oss models only: `low`, `medium` or `high`. |
| `LLM_MAX_TOKENS` | `1200` | Maximum reply length. |
| `LLM_TIMEOUT` | `30` | Seconds before the LLM call is abandoned. |
| `LLM_STREAM` | `true` | Stream the LLM response. |
| `WHISPER_MODEL` | `base` | `tiny`, `base` or `small`. `small` is better for Telugu, Tamil, Kannada and Malayalam but slower. |
| `WHISPER_PRELOAD` | `true` | Load Whisper at start-up in the background. |
| `WHISPER_THREADS` | `0` | CTranslate2 threads (0 = library default). |
| `WHISPER_MIN_TRANSCRIPT_CONF` | `0.40` | Below this, the farmer is asked to check the transcript. Uncalibrated starting value. |
| `WHISPER_DIAG_DETECT` | `false` | Also log Whisper's own language guess in manual mode (diagnostic only). |
| `TTS_ENGINE` | `mithi` | Speech engine. |
| `MITHI_VOICE` | `charvi` | `charvi` (female) or `satvik` (male). |
| `TTS_PRELOAD` | `false` | Pre-warm Mithi at start-up. It competes with Whisper for CPU. |
| `TTS_WARMUP` | `all` | `none`, `en`, `all` or a list such as `te,ta`. Only used when `TTS_PRELOAD=true`. |
| `TTS_THREADS` | unset | Torch threads for Mithi. Keep `TTS_THREADS + WHISPER_THREADS` at or below the cores Docker can use. |
| `DB_PATH` | `/data/annadata.db` | SQLite file. |
| `KNOWLEDGE_DIR` | `/srv/knowledge` | Folder of knowledge JSON files. |
| `LOG_LEVEL` | `INFO` | Logging level. |
 
## Run
 
### With Docker (recommended)
 
The backend image is built from `backend/Dockerfile`. The full stack (backend and frontend) is started with `docker-compose.yml` from the main project (`main` branch):
 
```powershell
docker compose up -d --build
docker compose logs -f backend
```
 
Do not use `--no-cache` or `docker system prune` unless you want every model downloaded again.
 
### Locally without Docker
 
```powershell
cd backend
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
 
$env:DB_PATH = ".\annadata.db"
$env:KNOWLEDGE_DIR = ".\knowledge"
$env:GROQ_API_KEY = "<your key>"
uvicorn app.main:app --host 0.0.0.0 --port 8000
```
 
The API is then at http://localhost:8000. Mithi speech needs its own model and requirements (see `Dockerfile`); without it, the browser's own voices can be used by the frontend.
 
Whisper and Mithi load in the background at start-up. This takes a minute or two on CPU. `/api/health` and `/api/tts/status` show when they are ready.
 
## API
 
| Method | Path | Purpose |
|---|---|---|
| GET | `/api/health` | Status of speech, LLM configuration and knowledge base (including rejected files). |
| GET | `/api/llm/check` | Makes one real LLM request to confirm the key works. Never returns the key. |
| GET | `/api/languages` | Supported languages. |
| POST | `/api/transcribe` | Upload audio (`audio`, optional `language`) and get a transcript. |
| POST | `/api/chat` | Send text and get a reply with sources. |
| GET | `/api/conversations` | List saved conversations. |
| GET / DELETE | `/api/conversations/{cid}` | Read or delete one conversation. |
| GET | `/api/tts/status` | Speech engine status. |
| POST | `/api/tts/probe`, `/api/tts/plan`, `/api/tts/cancel` | Speech diagnostics, planning and cancelling. |
| POST | `/api/tts` | Synthesise a reply as audio. |
| POST | `/api/metrics` | Receive timings from the browser. |
 
FastAPI also serves interactive docs at `/docs` when the server is running.
 
## Knowledge base
 
Each file in `knowledge/` is one source page with its URL, publisher, date, crop and region. Files missing any provenance field are rejected and listed in `/api/health` under `knowledge.rejected`. To add a source, see `knowledge/README.md`. Only add text you have read from the cited source, and have translations reviewed by a speaker before use.
 
## Tests
 
```powershell
cd backend
pip install -r requirements.txt pytest httpx==0.27.2
python -m pytest -q
```
 
This runs the logic tests, with fake Whisper, Mithi and Groq where marked. It does not run `tests_real/`.
 
Real-audio tests use the real Whisper model and your own recordings in `audio_samples/<lang>/`. They skip, and never silently pass, when recordings are missing. See `backend/tests_real/README.md` for how to run them.
 
Other checks, from the project root:
 
```powershell
python eval/run_eval.py                                       # offline scenario evaluation
python scripts/verify_live.py --base http://localhost:8080    # per-language live check
python scripts/whisper_audio_eval.py                          # Whisper on your recordings
python scripts/diag_tts.py                                    # Mithi speed diagnostics
python scripts/latency_report.py backend.log                  # summarise timing logs
```
 
## Known issues
 
- Telugu can be detected as Tamil in auto-detect mode. Manual language selection always wins.
- Mithi speech is slow on CPU and in Docker (tens of seconds per reply).
- Kannada transliterated crop names (for example "paddy") are not always recognised.
- Crops and symptoms are recognised from word lists (10 crops).
- Transcript confidence thresholds are uncalibrated starting values.
## Docs
 
- `docs/PHASE1_CHANGES.md`, `docs/PHASE2_CHANGES.md`, `docs/POST_STAGE1_FIXES.md`: what changed and why
- `docs/STT_TTS_EVALUATION.md`: speech engine evaluation
- `docs/PERFORMANCE.md`: latency notes
- `docs/MACHINE_DIAGNOSTICS.md`: PowerShell rebuild and Whisper/Mithi diagnostics
 
# Annadaatha AI — Frontend

React 18 + TypeScript + Vite + Tailwind. No extra runtime dependencies.

## Setup
    npm install
    cp .env.example .env     # set VITE_API_BASE_URL to your FastAPI server
    npm run dev              # http://localhost:5173
    npm run build            # typecheck + production build

Microphone access needs HTTPS or localhost. The backend must allow CORS from the frontend origin.

## Structure
- `src/api.ts` — ALL backend calls and response adapters (the only file to edit if schemas differ)
- `src/hooks/useVoice.ts` — recording + real voice-activity detection (RMS energy, calibrated noise floor, 1.5 s silence ends recording, empty recordings are never submitted)
- `src/hooks/useChat.ts`, `useSpeaker.ts` — conversation state, TTS playback
- `src/pages/` — Home (voice + chat), History, About

## Features completed
Voice capture with automatic end-of-speech, auto-transcribe, auto-send (no Send button in the voice flow), timer, cancel, retry, permission and error messages, editable transcript when the backend flags low confidence, typed input with Send, follow-up chips, sources, per-message Listen/Stop, auto-speak toggle, new conversation, History (open/delete with confirmation/empty state), About, six-script fonts, responsive layout, large touch targets, ARIA live regions.

## Assumptions to verify (not checked against the real backend)
- `/api/chat`: JSON `{message, conversation_id}` → text in `response|answer|reply`, plus `language`, `conversation_id`, `sources`, `follow_up_questions`
- `/api/transcribe`: multipart field `audio` → `text|transcript`; optional `confidence` (<0.6) or `low_confidence` triggers the correction step
- `/api/speak`: JSON `{text, language}` → audio bytes
- `/api/conversations[/id]`: list items with `id`, `title`, `created_at|updated_at`; detail with `messages[{role, content}]`

## Backend dependencies still required
Confidence from `/api/transcribe` (otherwise no correction step ever appears), audio returned from `/api/speak`, CORS, and `/api/tts/status` reporting availability.

## Not yet tested
Live microphone, backend calls, audio playback and phone layouts were not exercised here (no backend or browser available); only typecheck and production build were run.

