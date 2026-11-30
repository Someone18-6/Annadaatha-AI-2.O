REAL RECORDINGS FOR THE REAL-AUDIO TESTS (nothing here is generated or mocked)

Folder layout (one folder per language code: en hi te ta kn ml):
    audio_samples/te/te_001.wav        <- the recording
    audio_samples/te/te_001.txt        <- the exact sentence you said, in the language's own script, one line, UTF-8
    audio_samples/te/te_002.wav  + te_002.txt ... and so on
    audio_samples/ta/ta_001.wav  + ta_001.txt ...

Naming rule: <language code>_<three digits>.<wav|webm|m4a|mp3|ogg> and a .txt with the SAME base name.
Priority: record at least 5 clips of Telugu (te) and 5 of Tamil (ta), by real speakers if possible, 3 to 15 seconds each, farm questions in your own words
(e.g. "my paddy leaves are turning yellow"). Other languages are optional but make the six-language test meaningful.
Record on the phone or laptop you will demo with, in normal room noise. Do NOT use text-to-speech audio: that is not real speech.
Optional: <name>.speaker.txt with one line (e.g. "male, age 40, Guntur accent") so results can be read later.
Recordings may contain personal voices: they are in .gitignore, so they are not committed unless you change that.

Run:  see backend/tests_real/README.md
