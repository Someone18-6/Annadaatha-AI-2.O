// MOCKED tests: fake network, <audio> and speechSynthesis. They prove OUR queue/engine logic; they say nothing about real Mithi or real browser voices.
import { describe, expect, it } from 'vitest'
import { chooseEngine, matchVoice, planChunks, SpeechPlayer, splitForSpeech, type PlayerDeps, type ServerState, type Voice } from './core'

const flush = () => new Promise(r => setTimeout(r, 0))
const EN: Voice = { lang: 'en-US', name: 'Google US English' }, HI: Voice = { lang: 'hi-IN', name: 'Google हिन्दी' }, TE: Voice = { lang: 'te-IN', name: 'Telugu voice' }
const srv = (lang: string, verified: any, available = true, latency: ServerState['latency'] = null): ServerState => ({ languages: { [lang]: { available, verified, reason: available ? undefined : 'not installed' } }, latency })

describe('browser voice matching is honest', () => {
  it('never substitutes English or Hindi for Telugu/Tamil/Kannada/Malayalam', () => {
    for (const l of ['te', 'ta', 'kn', 'ml']) expect(matchVoice([EN, HI], l)).toBeNull()
    expect(matchVoice([EN, HI], 'hi')).toEqual(HI); expect(matchVoice([EN, HI], 'en')).toEqual(EN)
    expect(matchVoice([{ lang: 'en-GB', name: 'a' }, { lang: 'en_IN', name: 'b' }], 'en')?.name).toBe('b')   // prefers the -IN variant
  })
  it('engine priority: verified server > matching browser voice > probe unverified server > honest none', () => {
    expect(chooseEngine('te', 'Telugu', srv('te', 'verified'), [TE]).engine).toBe('server')
    expect(chooseEngine('te', 'Telugu', srv('te', 'unverified'), [TE]).engine).toBe('browser')
    expect(chooseEngine('te', 'Telugu', srv('te', 'unverified'), [EN, HI])).toMatchObject({ engine: 'server', needsProbe: true })
    const none = chooseEngine('te', 'Telugu', srv('te', 'unverified', false), [EN, HI])
    expect(none.engine).toBe('none'); expect(none.notice).toContain('Telugu'); expect(none.notice).toContain('text')
    expect(chooseEngine('te', 'Telugu', srv('te', 'failed'), [EN, HI]).engine).toBe('none')
    expect(chooseEngine('te', 'Telugu', null, []).notice).toContain('not reachable')
  })
})

describe('chunk plan', () => {
  const text = 'దీనికి కారణాలు ఇవి. '.repeat(12)
  it('splits into sentences, keeps order, short first chunk', () => {
    const c = splitForSpeech(text); expect(c.length).toBeGreaterThan(1); expect(c[0].length).toBeLessThanOrEqual(140); expect(c.join(' ').replace(/\s+/g, ' ')).toBe(text.trim().replace(/\s+/g, ' '))
  })
  it('uses two coarse requests unless the server has MEASURED a small fixed cost', () => {
    const c = ['a.', 'b.', 'c.', 'd.']
    expect(planChunks(c, null)).toEqual(['a.', 'b. c. d.'])
    expect(planChunks(c, { fixedMs: 37000, msPerChar: 110, samples: 9 })).toHaveLength(2)
    expect(planChunks(c, { fixedMs: 400, msPerChar: 20, samples: 9 })).toHaveLength(4)
    expect(planChunks(['a.', 'b.'], null)).toHaveLength(2)
  })
})

function rig(over: Partial<PlayerDeps> = {}, server: ServerState | null = srv('te', 'verified'), voices: Voice[] = []) {
  const fetches: { text: string; session: string; resolve: (b: Blob) => void; reject: (e: unknown) => void; signal: AbortSignal }[] = []
  const audios: { url: string; paused: boolean; onended: (() => void) | null; onerror: (() => void) | null; play: () => Promise<void>; pause: () => void }[] = []
  const cancelled: string[] = [], browser: { text: string; voice: Voice }[] = [], reports: Record<string, unknown>[] = []; let n = 0, t = 0
  const deps: PlayerDeps = {
    getServerState: async () => server, getVoices: async () => voices,
    fetchChunk: (text, _l, session, signal) => new Promise<Blob>((resolve, reject) => { fetches.push({ text, session, resolve, reject, signal }); signal.addEventListener('abort', () => reject(new DOMException('x', 'AbortError'))) }),
    probe: async () => true, cancelServer: s => cancelled.push(s), makeUrl: b => 'blob:' + (b as any).tag, revokeUrl: () => {},
    createAudio: url => { const a = { url, paused: false, onended: null as any, onerror: null as any, play: () => Promise.resolve(), pause() { a.paused = true } }; audios.push(a); return a },
    speakBrowser: (text, voice, done) => { browser.push({ text, voice }); setTimeout(() => done(true), 0); return { cancel() {} } },
    newSession: () => 's' + ++n, now: () => (t += 10), report: m => reports.push(m), ...over,
  }
  const states: any[] = []; const player = new SpeechPlayer(deps, s => states.push(s))
  const blob = (tag: string) => Object.assign(new Blob(['x'.repeat(100)]), { tag })
  return { player, fetches, audios, cancelled, browser, reports, states, blob }
}
const CH = ['One.', 'Two.', 'Three.']; const FAST = { fixedMs: 300, msPerChar: 10, samples: 8 }

describe('SpeechPlayer (server engine)', () => {
  it('starts playing as soon as the FIRST chunk is ready, before later chunks exist, in order', async () => {
    const r = rig({}, srv('te', 'verified', true, FAST)); const done = r.player.speak('m1', CH.join(' '), 'te', 'Telugu', CH)
    await flush(); expect(r.fetches.map(f => f.text)).toEqual(['One.', 'Two.'])          // chunk 1 and 2 requested immediately (prefetch)
    expect(r.audios).toHaveLength(0)
    r.fetches[0].resolve(r.blob('c1')); await flush()
    expect(r.audios.map(a => a.url)).toEqual(['blob:c1'])                              // audible while chunk 2 is still generating
    expect(r.fetches.map(f => f.text)).toContain('Three.')                              // next-next chunk prefetched once playback began
    r.audios[0].onended!(); r.fetches[1].resolve(r.blob('c2')); await flush(); expect(r.audios.map(a => a.url)).toEqual(['blob:c1', 'blob:c2'])
    r.audios[1].onended!(); r.fetches[2].resolve(r.blob('c3')); await flush(); r.audios[2].onended!(); await done
    expect(r.audios.map(a => a.url)).toEqual(['blob:c1', 'blob:c2', 'blob:c3']); expect(r.player.state.phase).toBe('idle')
    expect(r.reports.some(m => typeof m.reply_to_first_audio_ms === 'number')).toBe(true)
  })
  it('interrupt: stops sound, aborts requests, cancels the session on the server, and never plays late chunks', async () => {
    const r = rig({}, srv('te', 'verified', true, FAST)); r.player.speak('m1', 'x', 'te', 'Telugu', CH); await flush()
    r.fetches[0].resolve(r.blob('c1')); await flush(); const sess = r.fetches[0].session
    r.player.stop()
    expect(r.audios[0].paused).toBe(true); expect(r.cancelled).toEqual([sess]); expect(r.fetches.every(f => f.signal.aborted)).toBe(true)
    r.fetches[1]?.resolve(r.blob('late')); await flush(); expect(r.audios).toHaveLength(1); expect(r.player.state.phase).toBe('idle')
  })
  it('a newer answer cancels the older speech (old session cancelled, old audio paused)', async () => {
    const r = rig({}, srv('te', 'verified', true, FAST)); r.player.speak('old', 'x', 'te', 'Telugu', CH); await flush(); r.fetches[0].resolve(r.blob('o1')); await flush()
    const oldSession = r.fetches[0].session; r.player.speak('new', 'y', 'te', 'Telugu', ['New one.', 'New two.']); await flush()
    expect(r.cancelled).toContain(oldSession); expect(r.audios[0].paused).toBe(true); expect(r.fetches.some(f => f.text === 'New one.' && f.session !== oldSession)).toBe(true)
  })
  it('does not request the same chunk twice (replay and duplicate speak reuse the cached request)', async () => {
    const r = rig({}, srv('te', 'verified', true, FAST)); r.player.speak('m1', 'x', 'te', 'Telugu', ['Only.']); await flush(); r.fetches[0].resolve(r.blob('c1')); await flush(); r.audios[0].onended!(); await flush()
    r.player.speak('m1', 'x', 'te', 'Telugu', ['Only.']); await flush(); expect(r.fetches).toHaveLength(1); expect(r.audios).toHaveLength(2)
  })
  it('one failed chunk does not break the rest of the answer', async () => {
    const r = rig({}, srv('te', 'verified', true, FAST)); const done = r.player.speak('m1', 'x', 'te', 'Telugu', CH); await flush()
    r.fetches[0].resolve(r.blob('c1')); r.fetches[1].reject(new Error('boom')); await flush(); r.audios[0].onended!(); await flush()
    r.fetches[2].resolve(r.blob('c3')); await flush(); r.audios[1].onended!(); await done
    expect(r.audios.map(a => a.url)).toEqual(['blob:c1', 'blob:c3']); expect(r.player.state.notice).toContain('Part of the answer')
  })
  it('autoplay blocked: honest message instead of silence', async () => {
    const r = rig({ createAudio: u => ({ play: () => Promise.reject(Object.assign(new Error('x'), { name: 'NotAllowedError' })), pause() {}, onended: null, onerror: null }) }, srv('te', 'verified', true, FAST))
    r.player.speak('m1', 'x', 'te', 'Telugu', ['Only.']); await flush(); r.fetches[0].resolve(r.blob('c1')); await flush(); await flush()
    expect(r.player.state.notice).toContain('Tap Listen')
  })
  it('unverified server: probes first (no synthesis request before the probe succeeds); failed probe -> honest text-only', async () => {
    const order: string[] = []; const r = rig({ probe: async () => { order.push('probe'); return true } }, srv('te', 'unverified'))
    r.player.speak('m1', 'x', 'te', 'Telugu', ['Only.']); await flush(); await flush(); expect(order).toEqual(['probe']); expect(r.fetches.length).toBe(1)
    const f = rig({ probe: async () => false }, srv('te', 'unverified')); await f.player.speak('m2', 'x', 'te', 'Telugu', ['Only.'])
    expect(f.fetches).toHaveLength(0); expect(f.player.state.notice).toContain('Telugu'); expect(f.player.state.notice).toContain('text')
  })
})

describe('SpeechPlayer (browser engine and honest fallback)', () => {
  it('uses a browser voice only when one matches the language', async () => {
    const r = rig({}, srv('te', 'unverified', false), [EN, HI, TE]); await r.player.speak('m1', 'x', 'te', 'Telugu', ['a.', 'b.'])
    expect(r.browser.map(b => b.voice)).toEqual([TE, TE]); expect(r.fetches).toHaveLength(0)
  })
  it('Telugu with only English+Hindi voices and no server voice: speaks NOTHING and says so', async () => {
    const r = rig({}, srv('te', 'unverified', false), [EN, HI]); await r.player.speak('m1', 'x', 'te', 'Telugu', ['a.'])
    expect(r.browser).toHaveLength(0); expect(r.fetches).toHaveLength(0); expect(r.player.state.notice).toMatch(/Telugu.*not available/)
  })
})
