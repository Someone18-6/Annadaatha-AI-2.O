# Frontend integration notes

The frontend in this project is the teammate-provided React + TypeScript application. The previous Stage-1 frontend was replaced; the FastAPI backend, knowledge base, SQLite persistence, speech pipeline, Groq integration, safety logic, Docker Compose setup, and backend tests were retained.

## API contract wired into the frontend

- `GET /api/health` — backend availability
- `POST /api/chat` — sends `{ text, conversation_id, language, detected_language }`
- `POST /api/transcribe` — multipart fields `audio` and `language`
- `POST /api/tts` — sends `{ text, language }` and receives WAV audio
- `GET /api/tts/status` — checks per-language natural-voice availability
- `GET /api/conversations` — conversation list (`id`, `preview`, `updated`)
- `GET /api/conversations/{id}` — stored messages (`role`, `text`, `lang`, `ts`)
- `DELETE /api/conversations/{id}` — deletes a conversation

## Local development and Docker routing

The frontend uses a same-origin `/api` base by default. Vite proxies `/api` to `http://localhost:8000` during local development. The existing production Nginx configuration proxies `/api/` to the Docker Compose `backend:8000` service.

`VITE_API_BASE_URL` is optional and should normally remain unset for the Docker Compose setup.

## Notes

- The teammate's language selection screen and visual design are preserved. The selected language is passed to Whisper and to the chat endpoint so the backend's explicit-language behavior is respected.
- Uncertain or empty speech results are surfaced for review/error handling rather than silently sent as a normal chat message.
- Natural voice uses the backend's actual `/api/tts` endpoint (not `/api/speak`).
- The teammate ZIP included a `.env` and `node_modules`; neither is included in this integrated project. Configure secrets only in the root `.env` locally; never commit it.
