# Machine-side diagnostics (Windows PowerShell + Docker Desktop)

Run from the project folder. These scripts perform **real** Mithi / Whisper inference and write JSON you can send back.

## 0. Rebuild and start
```powershell
cd C:\path\to\annadata-ai
if (!(Test-Path .env)) { Copy-Item .env.example .env }   # then edit .env: GROQ_API_KEY=...  (never share this file)
docker compose down
docker compose build --no-cache
docker compose up -d
docker compose ps
docker compose logs -f backend      # Ctrl+C to leave; look for lines with "tts", "transcribe"
```
Open http://localhost:8080

## 1. What does Docker give the container?
```powershell
docker info --format "CPUs={{.NCPU}} MemBytes={{.MemTotal}}"
Get-Content "$env:USERPROFILE\.wslconfig" -ErrorAction SilentlyContinue    # [wsl2] processors= / memory= limits
```

## 2. Mithi diagnostic (stop the app first so Mithi is measured alone)
```powershell
docker compose stop frontend backend
New-Item -ItemType Directory -Force diag_out | Out-Null
# Quick pass (one language, 2 repeats, thread sweep, whole-vs-chunks). Can still take many minutes at current speeds.
docker compose run --rm --no-deps -v "${PWD}\scripts:/srv/scripts:ro" -v "${PWD}\diag_out:/out" backend python /srv/scripts/diag_tts.py --quick --langs hi --threads 1,2,4 --chunks --save-wav /out/wav --out /out/tts_quick.json
```
Full pass, bf16 experiment and Whisper contention (run after the quick one):
```powershell
docker compose run --rm --no-deps -v "${PWD}\scripts:/srv/scripts:ro" -v "${PWD}\diag_out:/out" backend python /srv/scripts/diag_tts.py --langs hi,te,ta,kn,ml,en --repeats 3 --try-fp32 --with-whisper base --save-wav /out/wav --out /out/tts_full.json
```
It records: CPU model/flags (avx512_bf16, amx_bf16), CPU quota, torch threads, model dtypes, import/init time, cold vs repeat calls, audio seconds, real-time factor, peak memory, fixed-vs-per-character cost, whole-vs-sentence chunking, thread sweep, slowdown while Whisper runs, errors/timeouts, and a plain-language `VERDICTS` list. Listen to `diag_out\wav\*.wav` for quality (the only valid quality test). Per-call timeouts are best-effort (a C call may not be interruptible).

Send me `diag_out\tts_quick.json` and `tts_full.json`.

## 3. Apply the winning settings
Edit `.env` (e.g. `TTS_THREADS=4`, `WHISPER_THREADS=2`, `TTS_PRELOAD=true`, `TTS_WARMUP=hi,te`) then `docker compose up -d`. Keep `TTS_THREADS + WHISPER_THREADS <=` cores Docker can use.

## 4. Whisper diagnostic (needs real recordings)
1. Open `scripts\sample_recorder.html` in Chrome (double-click). Pick the language, type the exact sentence, Record, Stop. It downloads `NAME.webm` + `NAME.txt`.
2. Put both files in `audio_samples\te\`, `audio_samples\ta\`, etc. (native speakers; several sentences each; some with background noise).
3. Run (first run downloads models into the `model-cache` volume):
```powershell
docker compose run --rm --no-deps -v "${PWD}\scripts:/srv/scripts:ro" -v "${PWD}\audio_samples:/srv/audio_samples:ro" -v "${PWD}\diag_out:/out" backend python /srv/scripts/diag_whisper.py --models base,small --out /out/whisper_diag.json
```
Part 1 sends empty, one-byte, corrupt, silent, noise, tone and very short audio through the production code and reports any **unhandled** exception (must be none). Part 2 compares forced vs automatic transcription per recording (CER, timing, transcript confidence, auto-detected language, confusion matrix) for `base` vs `small`. With no recordings it says so and evaluates nothing.

## 5. Live API checks
```powershell
docker compose up -d
Invoke-RestMethod http://localhost:8080/api/tts/status | ConvertTo-Json -Depth 6
# Genuine synthesis test for one language (blocks until done; may take a long time):
Invoke-RestMethod -Method Post -Uri http://localhost:8080/api/tts/probe -ContentType "application/json" -Body '{"language":"te","wait":true}'
```
`languages.<code>.verified` must read `verified` before that language is counted as working. In Chrome DevTools console: `speechSynthesis.getVoices().map(v => v.lang)` shows which browser voices exist.
