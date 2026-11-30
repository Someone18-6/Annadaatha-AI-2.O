# Phase 2 changes: root causes, fixes, limits

Base: `annadata-ai_integrated_teammate_frontend.zip`. The voice-language-fixes ZIP was used only as a reference; its regressions were not copied.

## Root causes and fixes

| # | Root cause (verified in source) | Fix |
|---|---|---|
| 1 | Voice-fixes ZIP sent `language='auto'` to `/api/transcribe` and chatted in the *detected* language, overriding the farmer's choice. The integrated ZIP was correct; the backend was already correct in both. | Integrated frontend kept. `api.transcribe(blob, language)` **requires** a language and throws on `'auto'`/empty. `Home` uses the language selected when recording for transcribe, review, chat and TTS. Detection is only forwarded as a diagnostic. |
| 2 | `speech.py` reported `confidence=1.0` and a fake candidate for forced transcription, so recognition quality was never measured and the review step could never trigger in manual mode. | Forced mode returns `transcript_confidence = exp(mean avg_logprob)` from real Whisper segments (or `null` if unavailable), `language_confidence=null`, `language_forced=true`, `selected_language`, `detected_language`, `language_mismatch`, `avg_logprob`, `no_speech_prob`. Low transcript confidence or high no-speech probability sets `uncertain` so the farmer reviews the text. Thresholds (`WHISPER_MIN_TRANSCRIPT_CONF=0.40`, `WHISPER_MAX_NO_SPEECH=0.6`) are **uncalibrated** starting points. |
| 3 | Telugu/Tamil confusion: Whisper was only ever *guessing* in auto mode (up to 3 passes, ~15 s). | Manual mode forces the language; an incompatible-script transcript (e.g. Tamil for Telugu) is rejected with "your language has not been changed", never shown, never switched. English words/code-switching still pass. Optional `WHISPER_DIAG_DETECT=true` records Whisper's own guess + a mismatch hint (never overrides). faster-whisper 1.0.3 has **no public `detect_language`**, so the diagnostic uses the same internal calls `transcribe()` makes. Auto path unchanged and still not reachable from the UI. |
| 4 | `setReview({text})` dropped all metadata; confirm called `ask(t, true)`. | `Review` = text + selectedLanguage + detectedLanguage + confidence + mismatch. Editing keeps the other fields; confirm sends the edited text in the **original** selected language even if the dropdown changed meanwhile. |
| 5 | `autoSpeak` defaulted to `false`; the checkbox was hidden when server TTS was unavailable. | Default `true`; checkbox always visible and user-controllable; an honest notice explains when speech cannot be produced. |
| 6 | `useSpeaker` only called server `/api/tts`; no browser fallback; docs promised chunked playback the teammate frontend never had. | New `speech/core.ts` + hook: verified server voice → browser voice that **really matches** the language (read dynamically from `speechSynthesis.getVoices()`) → text-only with a visible message. Never substitutes English/Hindi. |
| 7 | Playback waited for the whole WAV. | Text is shown first; speech starts without awaiting; audio begins when the **first chunk** arrives; next chunks prefetched; `stop()` on mic/new question/new answer aborts requests, pauses audio and tells the server to drop queued chunks. This is **sentence-chunked playback, not streaming**: each chunk is a complete WAV. |
| 8 | Backend split only on blank lines. Your timings fit ≈ **37 s fixed + 113 ms/char** (5 points), so naive sentence chunking could multiply the fixed cost. | Chunk policy is data-driven: the server fits fixed/per-char cost from real syntheses (`/api/tts/status → latency`). Unknown or large fixed cost (>8 s) → **two** requests (short first sentence + rest); small measured fixed cost → sentence chunks. |
| 9 | `available` = model folder exists + module importable. | `verified` per language: `unverified → running → verified/failed`, set only by a real synthesis whose audio passes validation (parseable WAV, ≥0.15 s, not silent). `POST /api/tts/probe`. A successful real request also verifies. |
| 10 | `TTS_PRELOAD` default was `true` in `main.py` but `false` in compose; preload held the generation lock and ran six languages. | Defaults aligned to `false`. Preload warms/probes `TTS_WARMUP` languages and **yields** as soon as a real request is waiting. `TTS_THREADS`, `WHISPER_THREADS`, `MITHI_DEVICE` now reach the container. The preload decision itself waits for `scripts/diag_tts.py` data. |
| D | `max() arg is an empty sequence` is raised by faster-whisper 1.0.3 **only when `language=None`** (auto detection) and VAD removed all audio (detection loop never runs). Forced mode skips that block. | Verified in the library source and with the real Silero VAD (silence, noise and tones all give zero speech segments). Existing guards kept; new tests cover it. |

## Honest limits
* **No real Mithi or Whisper inference was run** (this sandbox cannot reach Hugging Face/Groq). All TTS/ASR numbers must come from `docs/MACHINE_DIAGNOSTICS.md`.
* **No real Telugu/Tamil recordings exist in the ZIP.** `audio_samples/` is still empty; nothing about recognition accuracy is claimed.
* Six-language **voice support is not claimed**: it needs each language to have generated and played audio on your machine.
* A Mithi chunk already inside the model cannot be interrupted; cancellation drops chunks that have not started.
* Browser autoplay may be blocked; the UI then says "Tap Listen".

## Projection (NOT a measurement)
Using only your five earlier timings (T ≈ 36.9 s + 0.113 s/char), a 300-character answer would take ~71 s as one WAV (the old behaviour) and the first chunk (≤140 chars) ~53 s. **Chunking alone cannot fix a 37 s per-call cost**; the real fix is whatever `diag_tts.py` identifies (threads, bf16, CPU limits, contention).
