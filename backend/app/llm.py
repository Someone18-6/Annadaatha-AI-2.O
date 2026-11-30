"""LLM provider (Groq, OpenAI-compatible). Disabled unless GROQ_API_KEY is set. Called only from the backend, never the frontend.
The reply is streamed internally so first-token latency can be measured; the farmer still receives the complete, safety-checked reply."""
import json, os, threading, time, urllib.error, urllib.request
from .lang import LANGUAGES
from . import timing
URL = os.getenv("LLM_URL", "https://api.groq.com/openai/v1/chat/completions")
SYSTEM = ("You are Annadata AI, a patient, practical agricultural assistant for small farmers in India, in an ONGOING spoken conversation.\n"
 "LANGUAGE: reply ONLY in {language} ({code}), written in its own script, in simple spoken words, under 120 words. Never switch language, even if earlier messages were in another language, and never translate into another language.\n"
 "CONVERSATION: resolve short follow-ups such as 'it', 'that', 'which fertilizer', 'how much', 'what if it rains tomorrow' using the conversation and FARMER CONTEXT. Never ask the farmer to repeat what they already told you. "
 "If the farmer changes crop, forget advice about the old crop.\n"
 "RULES: Use ONLY the EVIDENCE below and mention the source name (for example TNAU) when you rely on it. Give useful guidance in your FIRST reply: likely causes in plain words, what to check, safe next steps, and when to contact the local KVK or agricultural officer. "
 "Never state an uncertain diagnosis as fact. Ask at most ONE short question, only if the answer would change your advice. "
 "NEVER give any amount, dose, concentration, schedule or product name for fertilizers or pesticides. If asked which fertilizer or how much, explain what the evidence says about the nutrient problem, say you cannot give amounts, and say what decides them (soil test, product label, local KVK advice). "
 "If the evidence is not enough, say so honestly. {extra}\nFARMER CONTEXT: {context}\nEVIDENCE:\n{evidence}")

class LLMError(Exception): pass
_local = threading.local()

def configured() -> bool: return bool(os.getenv("GROQ_API_KEY"))
def model() -> str: return os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile")
def last_timing() -> dict: return getattr(_local, "t", {})

def build_messages(history: list[dict], passages: list[str], lang: str, simplify: bool = False, context: dict | None = None) -> list[dict]:
    extra = "The farmer did not understand. Explain your previous answer again in very simple, short sentences." if simplify else ""
    ctx = "; ".join(f"{k}: {v}" for k, v in (context or {}).items() if v) or "none yet"
    system = SYSTEM.format(language=LANGUAGES[lang], code=lang, evidence="\n---\n".join(passages), extra=extra, context=ctx)
    hist = [{"role": m["role"], "content": m["content"][:600]} for m in history[-8:]]   # recent turns only, long answers trimmed: smaller prompt, same memory of the topic
    return [{"role": "system", "content": system}] + hist + [{"role": "system", "content": f"Reminder: answer in {LANGUAGES[lang]} ({lang}) only."}]

def _payload(messages, extras: bool) -> bytes:
    p = {"model": model(), "messages": messages, "temperature": 0.2, "max_tokens": int(os.getenv("LLM_MAX_TOKENS", "1200")), "stream": os.getenv("LLM_STREAM", "true") != "false"}
    if extras and model().startswith("openai/gpt-oss"): p["reasoning_effort"] = os.getenv("LLM_REASONING_EFFORT", "low")   # reasoning tokens otherwise dominate latency
    return json.dumps(p).encode()

def _read(resp, t0) -> str:
    t = {"model": model()}
    if "event-stream" not in (resp.headers.get("Content-Type") or ""):    # non-streaming JSON reply
        out = json.load(resp)["choices"][0]["message"]; text = (out.get("content") or "").strip()
        t.update(first_token_ms=None, first_content_ms=None, total_ms=round((time.perf_counter() - t0) * 1000)); _local.t = t; return text
    parts, first_any, first_content, reasoning = [], None, None, 0
    for raw in resp:
        line = raw.decode("utf-8", "ignore").strip()
        if not line.startswith("data:"): continue
        data = line[5:].strip()
        if data == "[DONE]": break
        d = (json.loads(data).get("choices") or [{}])[0].get("delta") or {}
        now = round((time.perf_counter() - t0) * 1000)
        if (d.get("content") or d.get("reasoning")) and first_any is None: first_any = now
        if d.get("reasoning"): reasoning += len(d["reasoning"])
        if d.get("content"):
            if first_content is None: first_content = now
            parts.append(d["content"])
    t.update(first_token_ms=first_any, first_content_ms=first_content, total_ms=round((time.perf_counter() - t0) * 1000), reasoning_chars=reasoning); _local.t = t
    return "".join(parts).strip()

def complete(messages: list[dict]) -> str:
    key = "Bearer " + os.environ["GROQ_API_KEY"]; extras = True; t0 = time.perf_counter()
    for attempt in range(3):
        req = urllib.request.Request(URL, data=_payload(messages, extras), headers={"Authorization": key, "Content-Type": "application/json", "User-Agent": "annadata-ai/1.0"})
        try:
            with urllib.request.urlopen(req, timeout=float(os.getenv("LLM_TIMEOUT", "30"))) as r: text = _read(r, t0)
            if not text: raise LLMError("empty_response")          # e.g. reasoning used up the token budget
            timing.emit("llm", **last_timing()); return text
        except urllib.error.HTTPError as e:
            if e.code == 400 and extras: extras = False; continue   # provider rejected an optional parameter: retry once without it
            if e.code == 429 and attempt < 2:                       # rate limit: wait as told (max 3 s) and retry
                try: time.sleep(min(float(e.headers.get("retry-after") or 1), 3))
                except ValueError: time.sleep(1)
                continue
            raise LLMError({401: "bad_api_key", 429: "rate_limited"}.get(e.code, f"http_{e.code}"))
        except LLMError: raise
        except (urllib.error.URLError, TimeoutError, OSError):
            if attempt == 2: raise LLMError("unreachable")
        except (KeyError, IndexError, ValueError): raise LLMError("bad_response")
    raise LLMError("unreachable")
