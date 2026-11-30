# STT / TTS evaluation
Method: IndicF5 facts were checked against its public Hugging Face / GitHub pages in this session. Everything else below is from general knowledge of published model cards and is NOT benchmarked or verified here (no model could be downloaded in the build environment).

## TTS: IndicF5 (ai4bharat/IndicF5)
- Verified from model pages: 11 languages (Hindi, Kannada, Malayalam, Tamil, Telugu included; English is not listed); ~351M parameters; MIT-licensed code/model, though a third-party page says the weights are gated on the Hub (accept terms, free token); loaded with `AutoModel.from_pretrained(..., trust_remote_code=True)`; each call needs text + a reference audio clip + the exact transcript of that clip; output is 24 kHz; CPU install documented with Python 3.10 and transformers 4.50.0.
- Consequence: it clones a reference voice, so we need properly licensed clips and transcripts per language. None are bundled. `backend/tts_refs/README.md` explains the folder layout; a language is enabled only when ref.wav, ref.txt and LICENSE.txt all exist and the optional dependencies are installed.
- Fallback: the browser's speech voices (English uses these; many devices lack Telugu/Kannada/Malayalam voices, in which case text is shown with a notice).
- Not verified: CPU speed (it is a diffusion-style model, so expect it to be slow without a GPU), audio quality per language, the Docker TTS build.

## STT
| | faster-whisper (implemented) | IndicConformer (AI4Bharat) | SraVaani |
|---|---|---|---|
| Six languages | Yes (multilingual) | Yes, per its model card (22 Indian languages) | Not evaluated: could not verify |
| Automatic language ID | Yes, built in | No: the language must be supplied | Unknown |
| Accuracy on ta/te/kn/ml | Weak on tiny/base, better on small and above; UNMEASURED here | Designed for Indian languages; UNMEASURED here | Unknown |
| Hardware | CPU int8; tiny/base/small roughly 1/1.5/2.5 GB RAM (estimates) | Larger (~600M params), heavier setup | Unknown |
| Offline / Docker | Yes / Yes (pip) | Yes / more complex (custom code) | Unknown |
Choice: faster-whisper, because it is the only option that gives language identification and works in a simple Docker image. Recommended next step once real audio is available: use Whisper's language ID, then decode with IndicConformer for the identified language, if tests show Whisper accuracy is not good enough. Not implemented because it could not be tested. `STT_ENGINE` is the switch point (`app/speech.py`).

## Update: Mithi (default natural voice)
A search found **Mithi v1 Flash** (Hugging Face Oomni/mithi-v1-flash): small TTS for 11 Indian languages including English, Hindi, Telugu, Tamil, Kannada and Malayalam; voices Satvik (male) and Charvi (female); Apache-2.0 (built on Kokoro-82M, Maya2-native data, indic-bert); CPU capable; 24 kHz WAV via `Mithi(dir).synthesize(text, lang=, voice=)`. No "v2 Flash" page was found. `backend/app/tts.py` wires Mithi in (`TTS_ENGINE=mithi`, `MITHI_DIR`, `MITHI_VOICE`); a v2 folder with the same API can be used by changing `MITHI_DIR`/`MITHI_REPO`. The model could not be downloaded in the build environment, so audio quality, pronunciation per language and CPU speed are UNVERIFIED. `scripts/verify_live.py` synthesises each language and sends it through Whisper as a round-trip check. IndicF5 remains available as `TTS_ENGINE=indicf5` (needs licensed reference clips).
