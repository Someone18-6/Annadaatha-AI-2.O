export interface Source { label: string; url?: string }
export interface Msg {
  id: string; role: 'user' | 'assistant'; text: string
  language?: string; sources?: Source[]; followUps?: string[]; viaVoice?: boolean
  /** Language the answer was written in (what TTS must use). Same as `language` for assistant messages from /api/chat. */
  responseLanguage?: string
  /** Sentence chunks planned by the backend (`speech_chunks`) for incremental playback. */
  speechChunks?: string[]
}
export interface ConversationSummary { id: string; title: string; when?: string }
export type Page = 'home' | 'history' | 'about'

/** What /api/transcribe returned, with the language concepts kept apart. */
export interface Transcript {
  text: string
  /** The language the farmer selected and that was forced into Whisper (echoed by the server). */
  selectedLanguage?: string | null
  /** Whisper's own prediction. Diagnostic only: it must never replace the selection. */
  detectedLanguage?: string | null
  languageForced: boolean
  /** How sure Whisper was of its own words (0..1). NOT a language confidence. Null when unknown. */
  transcriptConfidence: number | null
  /** Probability of the detected language (automatic mode only). */
  languageConfidence: number | null
  /** Another supported language the audio seemed to be in (hint only). */
  languageMismatch: string | null
  /** The server's verdict: ask the farmer to check the text before it is used. */
  uncertain: boolean
  reason?: string | null
  message?: string | null
}

/** The transcript under review. Carries the language the farmer SELECTED when recording, so confirming can never change it. */
export interface Review {
  text: string
  selectedLanguage: string
  detectedLanguage?: string | null
  transcriptConfidence?: number | null
  languageMismatch?: string | null
}
