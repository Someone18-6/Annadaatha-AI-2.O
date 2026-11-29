export interface Source { label: string; url?: string }
export interface Msg {
  id: string; role: 'user' | 'assistant'; text: string
  language?: string; sources?: Source[]; followUps?: string[]; viaVoice?: boolean
}
export interface ConversationSummary { id: string; title: string; when?: string }
export type Page = 'home' | 'history' | 'about'
