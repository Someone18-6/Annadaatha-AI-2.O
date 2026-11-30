import { useCallback, useRef, useState } from 'react'
import { api } from '../api'
import type { Msg } from '../types'

export function useChat() {
  const [messages, setMessages] = useState<Msg[]>([])
  const [conversationId, setConversationId] = useState<string | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<{ text: string; retry: string } | null>(null)
  const cid = useRef<string | null>(null)

  const send = useCallback(async (text: string, language: string, viaVoice = false, detectedLanguage?: string): Promise<Msg | null> => {
    const t = text.trim(); if (!t) return null
    setError(null); setLoading(true)
    setMessages(m => [...m, { id: Math.random().toString(36).slice(2), role: 'user', text: t, viaVoice }])
    try {
      const r = await api.chat(t, cid.current, language, detectedLanguage)
      cid.current = r.conversationId; setConversationId(r.conversationId)
      setMessages(m => [...m, r.msg]); return r.msg
    } catch (e: any) { setError({ text: e?.message ?? 'Could not get an answer.', retry: t }); return null }
    finally { setLoading(false) }
  }, [])

  const load = useCallback((id: string, msgs: Msg[]) => { cid.current = id; setConversationId(id); setMessages(msgs); setError(null) }, [])
  const reset = useCallback(() => { cid.current = null; setConversationId(null); setMessages([]); setError(null) }, [])
  return { messages, conversationId, loading, error, send, load, reset, dismissError: () => setError(null) }
}
