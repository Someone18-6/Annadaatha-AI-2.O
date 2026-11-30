# IndicF5 reference voices (none bundled)
IndicF5 clones the voice of a reference clip, so each language needs its own folder:
```
tts_refs/<lang>/ref.wav      clean mono clip, about 5-10 s, 24 kHz recommended
tts_refs/<lang>/ref.txt      EXACT transcript of ref.wav, in that language's script
tts_refs/<lang>/LICENSE.txt  who recorded it and the licence/consent allowing this use
```
`<lang>` is one of hi, te, ta, kn, ml. Use only audio you recorded with the speaker's written consent or audio whose licence allows this use. The app refuses to enable a language unless all three files exist.
