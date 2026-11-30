# 3-minute demo script (Annadata AI)
Before recording: `.env` has GROQ_API_KEY and WITH_MITHI=true; `docker compose up --build`; run `python scripts/verify_live.py` and open http://localhost:8080 in Chrome (header must say "AI: on"). Use headphones to avoid echo. Test the microphone once.

**0:00 Hook (15 s).** "A farmer sees yellow paddy leaves. Today that means searching websites, typing in English, or waiting for an officer. With Annadata AI: one tap and your own voice."
**0:15 Telugu (60 s).** Tap the mic. Say in Telugu: "నా వరి ఆకులు పసుపు రంగులోకి మారుతున్నాయి". Pause. Point out: recording stops by itself, no Send button, the status moves Listening, Understanding, Thinking, Speaking. The answer appears in Telugu and is spoken. Point to the label "AI answer", the cited TNAU sources and the language pill. Then say "ఇది ఎందుకు జరుగుతోంది?" (why is this happening) and "ముందు ఏం చేయాలి?" (what first): same conversation, no restart.
**1:15 Language switch (30 s).** Say in Hindi: "मुझे समझ नहीं आया" (I did not understand): simpler explanation in Hindi. Then "फिर से बताइए": it repeats. The language pill changes with no setting.
**1:45 Honesty (30 s).** Say in English "my tomato leaves have spots": recognised, TNAU early-blight symptoms, one question. Then ask "what is the wheat price today": polite redirect to KVK. Open About: no confirmed diagnosis, never gives doses.
**2:15 Trust and reliability (30 s).** Show the sources link opening a TNAU page. Stop the backend key (or show header "AI: offline fallback" from a run without a key): the app says clearly that it is a fallback.
**2:45 Close (15 s).** "One problem, one voice-first flow, six languages, open-source speech, evidence from TNAU and ICAR. Your voice, your farm, your future."
Fallbacks if live audio fails: tap an example chip on Home, or use "Type instead".
