import { useCallback, useEffect, useRef, useState } from 'react'
import { api } from '../api'

export function useSpeaker() {
  const [available, setAvailable] = useState<boolean | null>(null)
  const [busyId, setBusyId] = useState<string | null>(null)
  const [playingId, setPlayingId] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const audio = useRef<HTMLAudioElement | null>(null)
  const cache = useRef(new Map<string, string>())
  const token = useRef(0)

  useEffect(() => { api.ttsAvailable().then(setAvailable) }, [])
  const stop = useCallback(() => { token.current++; audio.current?.pause(); audio.current = null; setPlayingId(null); setBusyId(null) }, [])
  const speak = useCallback(async (id: string, text: string, language?: string) => {
    stop(); setError(null); const my = token.current; setBusyId(id)
    try {
      let url = cache.current.get(id)
      if (!url) { url = URL.createObjectURL(await api.speak(text, language)); cache.current.set(id, url) }
      if (my !== token.current) return
      const a = new Audio(url); audio.current = a
      a.onended = () => setPlayingId(null)
      a.onerror = () => { setPlayingId(null); setError('Could not play the audio.') }
      setBusyId(null); setPlayingId(id); await a.play()
    } catch (e: any) { if (my === token.current) { setBusyId(null); setPlayingId(null); setError(e?.message ?? 'Voice playback is unavailable right now.') } }
  }, [stop])
  useEffect(() => () => { stop(); cache.current.forEach(u => URL.revokeObjectURL(u)) }, [stop])
  return { available, busyId, playingId, error, speak, stop }
}
