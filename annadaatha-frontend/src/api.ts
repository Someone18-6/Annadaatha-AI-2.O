import type { ConversationSummary, Msg, Source } from './types'

const BASE = ((import.meta.env.VITE_API_BASE_URL as string | undefined) ?? 'http://localhost:8000').replace(/\/$/, '')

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

export const api = {
  async health(): Promise<boolean> { try { await req('/api/health'); return true } catch { return false } },

  async ttsAvailable(): Promise<boolean> {
    try { const j: any = await (await req('/api/tts/status')).json()
      const v = pick(j, 'available', 'ready', 'ok', 'status'); return v === undefined ? true : v === true || v === 'ok' || v === 'ready' || v === 'available'
    } catch { return false } },

  async chat(message: string, conversationId: string | null): Promise<{ msg: Msg; conversationId: string | null }> {
    const j: any = await (await req('/api/chat', json({ message, conversation_id: conversationId }))).json()
    const text = pick(j, 'response', 'answer', 'reply', 'message')
    if (typeof text !== 'string') throw new ApiError(502, 'The assistant sent an unexpected reply. Please try again.')
    const cid = pick(j, 'conversation_id', 'conversationId', 'id')
    return { conversationId: cid != null ? String(cid) : conversationId, msg: {
      id: rid(), role: 'assistant', text, language: pick(j, 'language', 'detected_language', 'lang'),
      sources: toSources(pick(j, 'sources', 'references', 'citations')),
      followUps: (pick(j, 'follow_up_questions', 'followups', 'follow_ups', 'suggestions') ?? []).filter((x: unknown) => typeof x === 'string') } }
  },

  async transcribe(audio: Blob): Promise<{ text: string; language?: string; lowConfidence: boolean }> {
    const fd = new FormData(); fd.append('audio', audio, audio.type.includes('mp4') ? 'speech.mp4' : 'speech.webm')
    const j: any = await (await req('/api/transcribe', { method: 'POST', body: fd })).json()
    const conf = pick(j, 'confidence', 'avg_confidence')
    return { text: String(pick(j, 'text', 'transcript', 'transcription') ?? '').trim(), language: pick(j, 'language', 'detected_language'),
      lowConfidence: pick(j, 'low_confidence') === true || (typeof conf === 'number' && conf < 0.6) }
  },

  async speak(text: string, language?: string): Promise<Blob> {
    const res = await req('/api/speak', json({ text, language }))
    return await res.blob()
  },

  async conversations(): Promise<ConversationSummary[]> {
    const j: any = await (await req('/api/conversations')).json()
    const list: any[] = Array.isArray(j) ? j : pick(j, 'conversations', 'items') ?? []
    return list.map(c => ({ id: String(pick(c, 'id', 'conversation_id')), title: String(pick(c, 'title', 'first_message', 'preview') ?? 'Conversation'),
      when: pick(c, 'updated_at', 'created_at', 'timestamp') }))
  },

  async conversation(id: string): Promise<Msg[]> {
    const j: any = await (await req(`/api/conversations/${encodeURIComponent(id)}`)).json()
    const list: any[] = pick(j, 'messages', 'history') ?? (Array.isArray(j) ? j : [])
    return list.map(m => ({ id: rid(), role: pick(m, 'role') === 'user' ? 'user' : 'assistant',
      text: String(pick(m, 'content', 'text', 'message') ?? ''), language: pick(m, 'language'), sources: toSources(pick(m, 'sources')) }))
  },

  async remove(id: string): Promise<void> { await req(`/api/conversations/${encodeURIComponent(id)}`, { method: 'DELETE' }) },
}
