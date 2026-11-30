import { useCallback, useEffect, useRef, useState } from 'react'

export type VoiceState = 'idle' | 'requesting' | 'listening' | 'processing' | 'error'

// Real voice-activity detection: RMS energy from an AnalyserNode, with the noise floor calibrated
// during the first 400 ms. Recording ends after 1.5 s of silence following detected speech.
const SILENCE_MS = 1500, NO_SPEECH_MS = 9000, MAX_MS = 60000, MIN_SPEECH_MS = 300

export function useVoice(onAudio: (blob: Blob) => Promise<void>) {
  const [state, setState] = useState<VoiceState>('idle')
  const [level, setLevel] = useState(0)
  const [seconds, setSeconds] = useState(0)
  const [error, setError] = useState<string | null>(null)
  const stopRef = useRef<((submit: boolean, reason?: string) => void) | null>(null)
  const cb = useRef(onAudio); cb.current = onAudio

  const start = useCallback(async () => {
    setError(null); setSeconds(0)
    if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === 'undefined') {
      setError('This browser cannot record audio. Please type your question instead.'); setState('error'); return }
    setState('requesting')
    let stream: MediaStream
    try { stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } }) }
    catch (e: any) {
      setError(e?.name === 'NotFoundError' ? 'No microphone was found on this device.'
        : 'Microphone access is blocked. Please allow the microphone in your browser settings and try again.')
      setState('error'); return }

    const mime = ['audio/webm;codecs=opus', 'audio/webm', 'audio/mp4'].find(m => MediaRecorder.isTypeSupported(m))
    const rec = new MediaRecorder(stream, mime ? { mimeType: mime } : undefined)
    const chunks: Blob[] = []
    rec.ondataavailable = e => { if (e.data.size) chunks.push(e.data) }
    const ctx = new AudioContext(); const an = ctx.createAnalyser(); an.fftSize = 1024
    ctx.createMediaStreamSource(stream).connect(an)
    const buf = new Float32Array(an.fftSize)
    let floor = 0, spoke = false, speechMs = 0, lastVoice = 0, prev = 0, raf = 0, done = false, submit = false, reason: string | undefined
    const t0 = performance.now()
    const timer = window.setInterval(() => setSeconds(Math.floor((performance.now() - t0) / 1000)), 250)

    const finish = (doSubmit: boolean, why?: string) => {
      if (done) return; done = true; submit = doSubmit; reason = why
      cancelAnimationFrame(raf); if (rec.state !== 'inactive') rec.stop() }
    stopRef.current = finish

    rec.onstop = async () => {
      clearInterval(timer); stream.getTracks().forEach(t => t.stop()); ctx.close().catch(() => {}); setLevel(0); stopRef.current = null
      if (!submit) { if (reason) { setError(reason); setState('error') } else setState('idle'); return }
      if (!spoke || speechMs < MIN_SPEECH_MS) { setError('I did not hear anything. Please tap the microphone and try again.'); setState('error'); return }
      setState('processing')
      try { await cb.current(new Blob(chunks, { type: rec.mimeType })); setState('idle') }
      catch (e: any) { setError(e?.message ?? 'Something went wrong while understanding your voice.'); setState('error') }
    }

    const tick = () => {
      an.getFloatTimeDomainData(buf)
      let s = 0; for (let i = 0; i < buf.length; i++) s += buf[i] * buf[i]
      const rms = Math.sqrt(s / buf.length), now = performance.now() - t0, dt = now - prev; prev = now
      setLevel(Math.min(1, rms * 9))
      if (now < 400) floor = Math.max(floor, rms)
      else {
        if (rms > Math.max(0.02, floor * 2.5)) { spoke = true; speechMs += dt; lastVoice = now }
        else if (spoke && speechMs >= MIN_SPEECH_MS && now - lastVoice > SILENCE_MS) { finish(true); return }
        else if (!spoke && now > NO_SPEECH_MS) { finish(false, 'I did not hear anything. Please tap the microphone and try again.'); return }
      }
      if (now > MAX_MS) { finish(spoke); return }
      raf = requestAnimationFrame(tick)
    }
    rec.start(); setState('listening'); raf = requestAnimationFrame(tick)
  }, [])

  const cancel = useCallback(() => { stopRef.current?.(false); setState('idle') }, [])
  const reset = useCallback(() => { setError(null); setState('idle') }, [])
  useEffect(() => () => stopRef.current?.(false), [])
  return { state, level, seconds, error, start, cancel, reset }
}
