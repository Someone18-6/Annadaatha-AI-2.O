# Six-language manual test (record results; do not claim a language until every box is ticked)

Prerequisites: app running (docs/MACHINE_DIAGNOSTICS.md §0), Chrome, microphone allowed, `GROQ_API_KEY` set.
Optional for diagnostics: `WHISPER_DIAG_DETECT=true` in `.env`.

Sample question per language (say it naturally):

| Lang | Sentence |
|---|---|
| en | my paddy leaves are turning yellow |
| hi | मेरे धान के पत्ते पीले हो रहे हैं |
| te | నా వరి ఆకులు పసుపు రంగులోకి మారుతున్నాయి |
| ta | என் நெல் இலைகள் மஞ்சளாகின்றன |
| kn | ನನ್ನ ಭತ್ತದ ಎಲೆಗಳು ಹಳದಿ ಆಗುತ್ತಿವೆ |
| ml | എന്റെ നെല്ലിന്റെ ഇലകൾ മഞ്ഞയാകുന്നു |

For **each** language:
1. Choose it in the language selector. "AI speaking" checkbox is checked by default (visible after the first message).
2. Tap the mic, say the sentence, stop.
3. **Recognition:** transcript is in the selected language's script (English words allowed). If a review box appears, the text can be edited and *Yes* keeps the selected language. A wrong-script result must show a retry message, never Tamil text for a Telugu selection.
4. **Reply:** text appears first, in the selected language, with the crop/symptom context kept on a follow-up question.
5. **Speech:** you see either "Checking the … voice…" then audio, a browser-voice reply, or a clear "not available … shown as text" notice. Note the engine and the wait until sound starts.
6. **Interrupt:** while it speaks, tap the mic: sound stops immediately.
7. **Newer answer:** ask a second question while the first is still speaking: the old speech stops.
8. Untick the checkbox and ask again: nothing is spoken automatically; *Listen* still works.

| Lang | Transcript OK | Reply language OK | Audio played | Engine | Seconds to sound | Interrupt OK | Notes |
|---|---|---|---|---|---|---|---|
| en | | | | | | | |
| hi | | | | | | | |
| te | | | | | | | |
| ta | | | | | | | |
| kn | | | | | | | |
| ml | | | | | | | |

Backend timing lines: `docker compose logs backend | Select-String "tts|transcribe|tts_probe"`.
