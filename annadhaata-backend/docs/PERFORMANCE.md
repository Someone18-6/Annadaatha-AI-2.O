# Voice latency: root cause, fixes and how to measure (v2)

## Root cause of the ~10 s wait for speech (from reading the code; NOT measured in the build environment)
The farmer-visible wait after the text appears was the sum of four sequential waits:
1. **The whole reply was synthesised before any audio was returned.** `/api/tts` received the full answer (about 80 to 120 words), generated every paragraph, joined them into one WAV and only then responded. Time to first audio = time to synthesise the entire answer.
2. **Cold start on the first request.** The Mithi model was created lazily inside the first `/api/tts` call (and per-language resources on first use of each language). Whisper was lazy too.
3. **The frontend started TTS only after the chat reply arrived, and waited for the complete audio file** before `play()`.
4. **`/api/transcribe` was `async def` doing CPU work**, so while a transcription ran, the event loop could not serve other requests (health, TTS). 
Possible additional cause, to be confirmed by the logs: `openai/gpt-oss-120b` is a reasoning model; reasoning tokens count against `max_tokens` (it was 500) and add latency.

## What changed
| Problem | Fix |
|---|---|
| Whole reply synthesised first | Reply is split into sentence chunks (first chunk at most about 110 characters, never cutting words). The browser requests chunk 1 and 2 at once, plays chunk 1 as soon as it arrives, and fetches chunk i+2 while chunk i plays. |
| Cold start | Whisper and Mithi load once in a background thread at startup, then Whisper runs a dummy decode and Mithi synthesises one word in each of the six languages. Server is healthy immediately; `/api/health` and `/api/tts/status` show `loaded` / `init_ms`. |
| Repeat / duplicate requests | Server keeps an LRU cache of generated clips; the browser caches per chunk. Repeat is instant. |
| Blocking endpoint | `/api/transcribe` is a normal `def` (runs in a worker thread). The audio is decoded once and reused for every Whisper pass. Passing the language skips Whisper's detection pass. |
| Reasoning model latency | `reasoning_effort=low` for gpt-oss models (retried without it if the provider rejects it), `max_tokens` 1200, an empty reply is reported as `empty_response`, shorter history (last 8 turns, long answers trimmed to 600 characters). |
Not done, deliberately: **true streaming from Mithi** (support in `Oomni/mithi-v1-flash` is unverified, so none is claimed; chunking is the reliable substitute) and **speaking while Groq is still writing** (the safety check must see the whole reply before anything is spoken).

## What to measure on your machine
```powershell
docker compose up -d --build
python scripts\verify_live.py --base http://localhost:8080        # per language: Groq ms, first-token ms, TTS whole reply (old) vs first chunk (new), RTF
docker compose logs backend --no-log-prefix | Out-File -Encoding utf8 backend.log
python scripts\latency_report.py backend.log                       # median / p95 per stage from real use
```
Stages logged as JSON lines: `whisper_load`, `whisper_warmup`, `transcribe` (model_ms, decode_ms, whisper_ms, passes), `chat` (retrieval_ms, llm_first_token_ms, llm_first_content_ms, llm_total_ms), `llm`, `mithi_init`, `tts` (synth_ms, audio_s, **rtf**, cached), `tts_warmup`, and `client` (record end to transcript, transcript to reply, **reply to first audio**, total) reported by the browser after the first audible playback.
How to read RTF: below 1.0 the voice is generated faster than it plays, so chunks after the first arrive in time. Above 1.0 there will be gaps between chunks on this CPU; then use `WHISPER_MODEL`/`TTS_THREADS` tuning or a faster machine.
**No before/after numbers are given here because none could be measured in the build environment (no Mithi, Whisper or Groq access).**
