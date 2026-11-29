import { useEffect, useRef, useState } from 'react'
import { api } from '../api'
import Icon from '../components/Icon'
import MicButton from '../components/MicButton'
import MessageBubble from '../components/MessageBubble'
import VoiceStatus, { Review } from '../components/VoiceStatus'
import { copyFor, examplesFor, LANGUAGES, type LanguageCode } from '../lang'
import { useVoice } from '../hooks/useVoice'
import type { useChat } from '../hooks/useChat'
import type { useSpeaker } from '../hooks/useSpeaker'

interface Props {
  language: LanguageCode
  chat: ReturnType<typeof useChat>
  speaker: ReturnType<typeof useSpeaker>
  autoSpeak: boolean
  setAutoSpeak: (v: boolean) => void
}

export default function Home({
  language,
  chat,
  speaker,
  autoSpeak,
  setAutoSpeak,
}: Props) {
  const [text, setText] = useState('')
  const [review, setReview] = useState<Review | null>(null)
  const end = useRef<HTMLDivElement>(null)

  const copy = copyFor(language)
  const examples = examplesFor(language)
  const started = chat.messages.length > 0

  const ask = async (t: string, viaVoice = false) => {
    const m = await chat.send(t, viaVoice)
    if (m && autoSpeak && speaker.available) {
      speaker.speak(m.id, m.text, m.language)
    }
  }

  const voice = useVoice(async blob => {
    const r = await api.transcribe(blob)
    if (!r.text) {
      throw new Error(
        'I could not make out any words. Please try again, a little closer to the phone.'
      )
    }
    if (r.lowConfidence) {
      setReview({ text: r.text })
      return
    }
    await ask(r.text, true)
  })

  useEffect(() => {
    end.current?.scrollIntoView({ behavior: 'smooth', block: 'end' })
  }, [chat.messages.length, chat.loading])

  const submitTyped = (e: React.FormEvent) => {
    e.preventDefault()
    const t = text.trim()
    if (!t || chat.loading) return
    setText('')
    ask(t)
  }

  const startVoice = () => {
    speaker.stop()
    voice.start()
  }

  const busy = chat.loading || voice.state === 'processing'

const status = (
  <VoiceStatus
    language={language}
    state={voice.state}
    seconds={voice.seconds}
    error={voice.error}
    review={review}
    onCancel={voice.cancel}
    onRetry={startVoice}
    onReviewChange={t => setReview({ text: t })}
    onConfirm={() => {
      const t = review?.text ?? ''
      setReview(null)
      ask(t, true)
    }}
    onDiscard={() => {
      setReview(null)
      startVoice()
    }}
  />
)

  const typed = (
    <form
      onSubmit={submitTyped}
      className="flex gap-2 w-full max-w-xl mx-auto items-center"
    >
      {started && (
        <MicButton
          size="sm"
          state={voice.state}
          level={voice.level}
          onStart={startVoice}
          onStop={voice.cancel}
        />
      )}

      <label className="sr-only" htmlFor="q">
        {copy.inputPlaceholder}
      </label>

      <input
        id="q"
        value={text}
        onChange={e => setText(e.target.value)}
        placeholder={copy.inputPlaceholder}
        autoComplete="off"
        className="flex-1 min-w-0 min-h-14 rounded-full border border-leaf-200 bg-white px-5 text-lg shadow-soft"
      />

      <button
        type="submit"
        disabled={!text.trim() || busy}
        aria-label={copy.send}
        className="min-h-14 w-14 rounded-full bg-leaf-600 text-white grid place-items-center disabled:opacity-40"
      >
        <Icon n="send" />
      </button>
    </form>
  )

  if (!started) {
    return (
      <section className="px-4 pt-6 pb-28 md:pb-12 text-center">
        <p className="inline-block rounded-full bg-leaf-100 text-leaf-700 font-semibold px-4 py-1 text-sm">
          {copy.voiceHelp}
        </p>

        <h1 className="font-display text-4xl sm:text-5xl font-bold text-leaf-900 mt-4">
          {copy.title}
        </h1>

        <p className="mt-3 text-lg text-ink/75 max-w-xl mx-auto">
          {copy.greeting}
        </p>

        <div className="mt-6 flex justify-center">
          <MicButton
            state={voice.state}
            level={voice.level}
            onStart={startVoice}
            onStop={voice.cancel}
          />
        </div>

        {voice.state === 'idle' && !review && (
          <p className="font-semibold text-leaf-700 -mt-2 mb-3">
            {copy.tapToSpeak}
          </p>
        )}

        <div className="mb-4">{status}</div>

        <ul
          className="flex flex-wrap justify-center gap-2 my-5"
          aria-label="Supported languages"
        >
          {LANGUAGES.map(l => (
            <li
              key={l.code}
              className="rounded-full bg-white border border-leaf-100 px-4 py-1.5 font-medium shadow-sm"
              title={l.name}
            >
              {l.native}
            </li>
          ))}
        </ul>

        <div className="mb-6">{typed}</div>

        <p className="text-sm font-semibold text-soil-700 mb-2">
          {copy.tryAsking}
        </p>

        <div className="grid sm:grid-cols-2 gap-3 max-w-2xl mx-auto">
          {examples.map(q => (
            <button
              key={q}
              onClick={() => ask(q)}
              disabled={busy}
              className="min-h-14 rounded-2xl bg-white border border-leaf-100 px-4 py-3 text-left shadow-sm hover:border-leaf-500 disabled:opacity-60"
            >
              {q}
            </button>
          ))}
        </div>
      </section>
    )
  }

  return (
    <section className="flex flex-col min-h-[calc(100dvh-4.5rem)] md:min-h-[calc(100dvh-4rem)]">
      <div className="max-w-3xl w-full mx-auto px-4 pt-4 flex items-center justify-between gap-2 flex-wrap">
        <button
          onClick={() => {
            speaker.stop()
            chat.reset()
          }}
          className="min-h-11 px-4 rounded-full border border-leaf-200 bg-white inline-flex items-center gap-2 font-semibold"
        >
          <Icon n="plus" className="w-5 h-5" />
          {copy.newConversation}
        </button>

        {speaker.available !== false && (
          <label className="inline-flex items-center gap-2 min-h-11 cursor-pointer">
            <input
              type="checkbox"
              checked={autoSpeak}
              onChange={e => setAutoSpeak(e.target.checked)}
              className="w-5 h-5 accent-leaf-600"
            />
            {copy.speakAnswers}
          </label>
        )}
      </div>

      <div
        className="flex-1 max-w-3xl w-full mx-auto px-4 py-4 space-y-5"
        aria-live="polite"
      >
        {chat.messages.map(m => (
  <MessageBubble
    key={m.id}
    m={m}
    language={language}
    ttsOk={speaker.available !== false}
    speaking={speaker.playingId === m.id}
    busy={speaker.busyId === m.id}
    onSpeak={() => speaker.speak(m.id, m.text, m.language)}
    onStop={speaker.stop}
    onFollowUp={q => ask(q)}
  />
))}

        {chat.loading && (
          <div
            className="flex gap-2 items-center text-leaf-700 font-medium"
            role="status"
          >
            {[0, 1, 2].map(i => (
              <i
                key={i}
                className="dot w-2.5 h-2.5 rounded-full bg-leaf-600"
                style={{ animationDelay: `${i * 0.2}s` }}
              />
            ))}
            {copy.thinking}
          </div>
        )}

        {chat.error && (
          <div
            role="alert"
            className="rounded-2xl bg-red-50 border border-red-200 p-4"
          >
            <p className="text-red-800">{chat.error.text}</p>
            <button
              onClick={() => ask(chat.error!.retry)}
              className="mt-2 min-h-11 px-4 rounded-full bg-leaf-600 text-white inline-flex items-center gap-2"
            >
              <Icon n="retry" className="w-4 h-4" />
              {copy.tryAgain}
            </button>
          </div>
        )}

        {speaker.error && (
          <p className="text-sm text-red-800" role="alert">
            {speaker.error}
          </p>
        )}

        <div ref={end} />
      </div>

      <div className="sticky bottom-16 md:bottom-0 bg-paper/95 backdrop-blur border-t border-leaf-100 px-4 py-3 space-y-3">
        {status}
        {typed}
      </div>
    </section>
  )
}