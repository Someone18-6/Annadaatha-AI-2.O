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

