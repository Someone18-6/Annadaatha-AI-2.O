# Annadaatha AI: Your Voice. Your Farm. Your Future.
 
A voice-first crop-problem assistant for Indian farmers. Tap once and speak in English, Hindi, Telugu, Tamil, Kannada or Malayalam. The recording stops by itself, the question is transcribed, answered from retrieved TNAU/ICAR sources, and spoken back in the same language. Typing is only a fallback.
 
> Prototype status: this is a hackathon prototype, not a production platform. The knowledge base is 17 pages and has not been expert-reviewed. Replies never contain dosages or amounts. See [Known limitations](#known-limitations).
 
## How it works
 
```
Farmer speaks ──► Whisper (speech to text) ──► language resolution
                                                     │  (manual selection always wins)
                                                     ▼
                              retrieval over the knowledge base (with sources)
                                                     ▼
                           Groq LLM writes a short reply from those passages only
                                                     ▼
                     safety check (no doses/amounts, no links, correct language)
                                                     ▼
                          reply + sources ──► spoken back (device voice or Mithi)
```
 
- Languages are detected from script for text and from Whisper for speech, cross-checked. If the language is unclear, the app shows the likely languages as buttons and re-transcribes in the one the farmer taps.
- Replies are short (2-4 sentences). The first reply gives useful guidance and asks at most one follow-up question.
- If the LLM fails (rate limit, bad key, timeout, blocked reply), an offline fallback answers, and the app says it is a fallback.
## Tech stack
 
| Part | Technology |
|---|---|
| Frontend | React, TypeScript, Vite, Tailwind CSS, served by nginx |
| Backend | FastAPI (Python 3.11) |
| Speech to text | faster-whisper |
| LLM | Groq |
| Text to speech | Browser voices, with Mithi as an optional natural voice |
| Storage | SQLite |
| Deployment | Docker Compose |
 
## Repository layout
 
```
.
├── backend/            # FastAPI app, knowledge base, backend tests, Dockerfile
├── frontend/           # React app, nginx config, frontend tests, Dockerfile
├── scripts/            # live checks and diagnostics
├── eval/               # offline evaluation
├── audio_samples/      # your recordings per language (not committed)
├── docs/               # design notes and test notes
├── docker-compose.yml  # runs backend and frontend together
├── .env.example        # settings template
├── EVAL_REPORT.md
└── TEST_REPORT.md
```
 
Branches: `main` holds the full project. `backend` and `frontend` hold each part on its own.
 
## Hackathon submission
 
| Item | Link |
|---|---|
| Code | this repository |
| Docker setup | `docker-compose.yml` (start with one command, see below) |
| Demo video (3 minutes or less) | [YouTube link] |
| Pitch deck (PDF) | [link or file] |
| Live link (optional) | [link] |
 
## Quick start (Windows PowerShell)
 
You need:
- Docker Desktop, running.
- A Groq API key, from console.groq.com. Without a key the app still starts, but answers come from an offline fallback and the app says so.
```powershell
git clone https://github.com/Someone18-6/Annadaatha-AI-2.O.git
cd Annadaatha-AI-2.O
 
copy .env.example .env
notepad .env                      # set GROQ_API_KEY=your key, then save
 
docker compose up -d --build
docker compose logs -f backend    # watch start-up and timing lines
```
 
Open http://localhost:8080.
 
- The first build downloads models and can be long. It took about 26 minutes on one Windows machine. Later starts take seconds, because Docker reuses what it built.
- The header shows **AI: on** when the key works. Check with `Invoke-RestMethod http://localhost:8080/api/llm/check`.
- The backend loads Whisper and Mithi once in the background at start-up. This takes a minute or two on CPU. `/api/health` and `/api/tts/status` show when they are ready.
- Pick a language in the Language box to tell Whisper, Groq and the voice exactly what to use, or leave Auto-detect.
- Do not use `--no-cache` or `docker system prune` unless you want to download every model again.
Your `.env` holds your key. It is ignored by git. Never commit it and never put a real key in `.env.example`.
 
## Troubleshooting
 
| Problem | Fix |
|---|---|
| `Bind for 0.0.0.0:8080 failed: port is already allocated` | Another program or container uses port 8080. Run `docker ps`, stop the one that has `8080->80`, then `docker compose up -d`. |
| Page says "This site can't be reached" and the frontend log says `host not found in upstream "backend"` | Run `docker compose up -d --force-recreate frontend`. If it persists, `docker compose down` then `docker compose up -d`. Do not add `-v`, which would delete your volumes. |
| Header shows AI off | Check `.env` has `GROQ_API_KEY=` followed by your key, then `docker compose up -d`. |
| Backend not ready | Whisper loads in the background. Watch `docker compose logs -f backend` and `http://localhost:8080/api/health`. |
 
## Running the parts separately
 
**Backend only**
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
 
**Frontend only** (the backend must be running on port 8000)
```powershell
cd frontend
npm install
npm run dev
```
In development, Vite proxies `/api` to `http://localhost:8000`. In Docker, nginx proxies `/api` to the backend service.
 
## Configuration
 
All settings live in `.env` (see `.env.example`). The most useful ones:
 
| Variable | Purpose |
|---|---|
| `GROQ_API_KEY` | Key for the LLM. Without it the offline fallback answers. |
| `GROQ_MODEL` | LLM model name. |
| `WHISPER_MODEL` | `tiny`, `base` or `small`. `small` is better for Telugu, Tamil, Kannada and Malayalam but slower. |
| `TTS_ENGINE`, `MITHI_VOICE` | Speech engine and voice (`charvi` or `satvik`). |
| `TTS_PRELOAD` | Pre-warm Mithi at start-up. It competes with Whisper for CPU. |
| `TTS_THREADS`, `WHISPER_THREADS` | CPU thread limits. Keep their sum at or below the cores Docker can use. |
| `WHISPER_MIN_TRANSCRIPT_CONF` | Below this, the farmer is asked to check the transcript. Uncalibrated starting value. |
 
The full list with defaults is in `backend/README.md`.
 
## Voice
 
The browser's own voices are the default. Mithi is an optional natural voice. Chrome on Windows has English and Hindi device voices, but none for Telugu, Tamil, Kannada or Malayalam. The app never silently swaps in an English or Hindi voice for a missing language: it tells the farmer and shows the text instead. Mithi is slow on CPU and in Docker, so it is optional.
 
## Testing
 
```powershell
# Backend logic tests (fake Whisper/Mithi/Groq where marked)
cd backend
pip install -r requirements.txt pytest httpx==0.27.2
python -m pytest -q
 
# Frontend tests and build
cd ..\frontend
npm install
npm test
npm run build
```
 
Checks that use the real services, from the project root:
 
```powershell
python eval/run_eval.py                                       # offline scenario evaluation
python scripts/verify_live.py --base http://localhost:8080    # per-language Groq, Mithi and Whisper check
python scripts/whisper_audio_eval.py                          # Whisper on your own recordings in audio_samples/<lang>/
python scripts/diag_tts.py                                    # Mithi speed diagnostics
```
 
Also work through `docs/BROWSER_TEST_CHECKLIST.md` and `docs/MANUAL_TEST_SIX_LANGUAGES.md` in Chrome. Example buttons are not a substitute for testing with the microphone in all six languages.
 
## Known limitations
 
- No expert has reviewed the agricultural text. The knowledge base is 17 pages, mostly TNAU, as English paraphrases.
- Crops and symptoms are recognised from word lists (10 crops).
- Telugu can be detected as Tamil in auto-detect mode. Manual language selection always wins.
- Mithi speech takes tens of seconds per reply on CPU and in Docker.
- Kannada transliterated crop names (for example "paddy") are not always recognised.
- Transcript confidence thresholds are uncalibrated starting values.
- See `TEST_REPORT.md` and `EVAL_REPORT.md` for what was and was not tested.
## License
 
MIT. See `LICENSE`.
 
## Docs
 
| File | Contents |
|---|---|
| `docs/PHASE1_CHANGES.md`, `docs/PHASE2_CHANGES.md`, `docs/POST_STAGE1_FIXES.md` | What changed and why |
| `docs/STT_TTS_EVALUATION.md` | Speech engine evaluation |
| `docs/PERFORMANCE.md` | Latency notes |
| `docs/MACHINE_DIAGNOSTICS.md` | PowerShell rebuild and diagnostics |
| `docs/FRONTEND_INTEGRATION.md` | How the frontend uses the API |
| `docs/BROWSER_TEST_CHECKLIST.md`, `docs/MANUAL_TEST_SIX_LANGUAGES.md` | Manual tests in Chrome |
| `docs/DEMO_SCRIPT.md` | Demo walkthrough |
 
