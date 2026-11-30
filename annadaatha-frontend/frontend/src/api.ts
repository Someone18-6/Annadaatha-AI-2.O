import type { ConversationSummary, Msg, Source, Transcript } from './types'

const BASE = ((import.meta.env.VITE_API_BASE_URL as string | undefined) ?? '').replace(/\/$/, '')

export class ApiError extends Error { constructor(public status: number, msg: string) { super(msg) } }

async function req(path: string, init?: RequestInit): Promise<Response> {
  let res: Response
  try { res = await fetch(BASE + path, init) }
  catch { throw new ApiError(0, 'Cannot reach the server. Please check your internet connection or try again in a moment.') }
  if (!res.ok) {
    let detail = ''
    try { const j = await res.json(); detail = typeof j?.detail === 'string' ? j.detail : j?.message ?? '' } catch { /* ignore */ }
    throw new ApiError(res.status, detail || (res.status >= 500 ? 'The service is temporarily unavailable. Please try again.' : `Request failed (${res.status}).`))
  }
  return res
}
const json = (body: unknown): RequestInit => ({ method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })

// ASSUMPTION: the exact field names are not verified against the backend. These adapters accept the
// likely variants; confirm against /openapi.json and tighten them here (the only place to edit).
const pick = (o: any, ...keys: string[]): any => { for (const k of keys) if (o?.[k] !== undefined && o?.[k] !== null) return o[k] }
const toSources = (raw: any): Source[] => (Array.isArray(raw) ? raw : []).map((s: any) =>
  typeof s === 'string' ? { label: s } : { label: String(pick(s, 'title', 'name', 'source', 'document', 'file') ?? 'Source'), url: pick(s, 'url', 'link') })
const rid = () => Math.random().toString(36).slice(2)

export interface TtsLang { available: boolean; verified: 'verified' | 'unverified' | 'running' | 'failed'; reason?: string }
export interface TtsLatency { samples: number; fixedMs: number; msPerChar: number }
export interface TtsStatus { engine?: string; languages: Record<string, TtsLang>; latency: TtsLatency | null }
const parseLatency = (l: any): TtsLatency | null => (l && typeof l.fixed_ms === 'number' && typeof l.ms_per_char === 'number' ? { samples: Number(l.samples) || 0, fixedMs: l.fixed_ms, msPerChar: l.ms_per_char } : null)

export const api = {
  async health(): Promise<boolean> { try { await req('/api/health'); return true } catch { return false } },

  /** Per-language server TTS state. `verified` becomes 'verified' only after a REAL synthesis produced valid, non-silent audio. */
  async ttsStatus(): Promise<TtsStatus | null> {
    try {
      const j: any = await (await req('/api/tts/status')).json()
      const languages: Record<string, TtsLang> = {}
      for (const [k, v] of Object.entries<any>(j?.languages ?? {})) languages[k] = { available: v?.available === true, verified: (v?.verified ?? 'unverified') as TtsLang['verified'], reason: v?.reason || undefined }
      return { engine: j?.engine, languages, latency: parseLatency(j?.latency) }
    } catch { return null }
  },

  /** Starts a background synthesis test for `language` (returns immediately). Poll ttsStatus() for the outcome. */
  async ttsProbe(language: string): Promise<void> { await req('/api/tts/probe', json({ language })) },

  /** Tell the server a speech session is obsolete so queued chunks are not generated. Best effort. */
  ttsCancel(session: string): void { try { void fetch(BASE + '/api/tts/cancel', { ...json({ session }), keepalive: true }).catch(() => {}) } catch { /* ignore */ } },

  /** Browser-side timings, logged next to the server stages. Best effort. */
  metrics(m: Record<string, unknown>): void { try { void fetch(BASE + '/api/metrics', json(m)).catch(() => {}) } catch { /* ignore */ } },

  async chat(message: string, conversationId: string | null, language: string, detectedLanguage?: string): Promise<{ msg: Msg; conversationId: string | null }> {
    const j: any = await (await req('/api/chat', json({ text: message, conversation_id: conversationId, language, detected_language: detectedLanguage ?? null }))).json()
    const text = pick(j, 'response', 'answer', 'reply', 'message')
    if (typeof text !== 'string') throw new ApiError(502, 'The assistant sent an unexpected reply. Please try again.')
    const cid = pick(j, 'conversation_id', 'conversationId', 'id')
    return { conversationId: cid != null ? String(cid) : conversationId, msg: {
      id: rid(), role: 'assistant', text, language: pick(j, 'response_language', 'language', 'lang'), responseLanguage: pick(j, 'response_language', 'language'),
      speechChunks: (Array.isArray(j?.speech_chunks) ? j.speech_chunks : []).filter((x: unknown) => typeof x === 'string' && x.trim()),
      sources: toSources(pick(j, 'sources', 'references', 'citations')),
      followUps: (pick(j, 'follow_up_questions', 'followups', 'follow_ups', 'suggestions') ?? []).filter((x: unknown) => typeof x === 'string') } }
  },

  /** The selected language is ALWAYS sent to the server and forced into Whisper. There is deliberately no 'auto' here: automatic detection needs its own explicit path. */
  async transcribe(audio: Blob, language: string): Promise<Transcript> {
    if (!language || language === 'auto') throw new ApiError(0, 'A language must be selected before speaking.')
    const fd = new FormData(); fd.append('audio', audio, audio.type.includes('mp4') ? 'speech.mp4' : 'speech.webm'); fd.append('language', language)
    const j: any = await (await req('/api/transcribe', { method: 'POST', body: fd })).json()
    const num = (v: unknown) => (typeof v === 'number' && isFinite(v) ? v : null)
    return { text: String(pick(j, 'text', 'transcript', 'transcription') ?? '').trim(),
      selectedLanguage: j?.selected_language ?? null, detectedLanguage: j?.detected_language ?? null, languageForced: j?.language_forced === true || j?.forced === true,
      transcriptConfidence: num(j?.transcript_confidence), languageConfidence: num(j?.language_confidence), languageMismatch: j?.language_mismatch ?? null,
      uncertain: pick(j, 'uncertain', 'low_confidence') === true, reason: j?.reason ?? null, message: j?.message ?? null }
  },

  /** One chunk of speech from the server. `session` lets the server drop it if the farmer has moved on. */
  async speak(text: string, language: string, session?: string, signal?: AbortSignal): Promise<Blob> {
    const res = await req('/api/tts', { ...json({ text, language, session: session ?? null }), signal })
    const blob = await res.blob()
    if (blob.size < 44) throw new ApiError(502, 'The voice returned no audio.')
    return blob
  },

  async conversations(): Promise<ConversationSummary[]> {
    const j: any = await (await req('/api/conversations')).json()
    const list: any[] = Array.isArray(j) ? j : pick(j, 'conversations', 'items') ?? []
    return list.map(c => ({ id: String(pick(c, 'id', 'conversation_id')), title: String(pick(c, 'title', 'first_message', 'preview') ?? 'Conversation'),
      when: pick(c, 'updated', 'updated_at', 'created_at', 'timestamp') }))
  },

  async conversation(id: string): Promise<Msg[]> {
    const j: any = await (await req(`/api/conversations/${encodeURIComponent(id)}`)).json()
    const list: any[] = pick(j, 'messages', 'history') ?? (Array.isArray(j) ? j : [])
    return list.map(m => ({ id: rid(), role: pick(m, 'role') === 'user' ? 'user' : 'assistant',
      text: String(pick(m, 'text', 'content', 'message') ?? ''), language: pick(m, 'lang', 'language'), sources: toSources(pick(m, 'sources')) }))
  },

  async remove(id: string): Promise<void> { await req(`/api/conversations/${encodeURIComponent(id)}`, { method: 'DELETE' }) },
}
