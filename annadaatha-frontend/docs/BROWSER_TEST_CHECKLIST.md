# Real-browser checklist (Chrome on Android and desktop). Mark each PASS/FAIL with notes; none has been run yet.
1. `docker compose up --build`, open http://localhost:8080 (desktop) and the same over HTTPS or localhost on the phone. Home loads with no keys.
2. Tap the large microphone, allow the permission. Beep plays and the status says Listening.
3. Say a sentence, then stay silent. Recording stops by itself within about 2 s. No Send press is needed: your sentence appears as a message and a reply follows.
4. Repeat steps 2-3 in each language: English, Hindi, Telugu, Tamil, Kannada, Malayalam. Record: detected language shown, transcript correct?, reply language, reply spoken?
5. Say nothing for 8 s: expect "I did not hear anything". Tap Cancel while recording: expect "Cancelled" and nothing sent.
6. Speak with fan or street noise: expect either a correct message or the uncertain-text box with a message to check and press Send.
7. Deny the microphone permission: expect the clear message and typing still works.
8. Switch language mid-conversation (Telugu then Hindi): the indicator and reply language follow.
9. Repeat / Stop buttons: Stop silences speech immediately; Repeat plays the last reply. Reply URLs are not read aloud.
10. Note whether the voice was the device voice (fallback) or IndicF5, and any missing-voice notice.

## v2 additions
11. Choose Telugu in the Language box, tap the mic and speak Telugu. The words must appear in Telugu script (never Urdu/Arabic) and the reply and voice must be Telugu. Repeat with each of the six languages.
12. Set the box to Auto-detect and speak Telugu: if the app is unsure it shows language buttons; tap Telugu and confirm it re-transcribes and answers in Telugu.
13. Follow-ups without repeating yourself: "What fertilizer should I use?", "How much should I apply?", "What if it rains tomorrow?". The answers must refer to the same crop and never contain an amount.
14. Note the time from the text appearing to the first sound (also logged as `client.reply_to_first_audio_ms`). Press Stop during playback: sound stops at once. Press Repeat: it starts almost instantly (cached) and never overlaps.
