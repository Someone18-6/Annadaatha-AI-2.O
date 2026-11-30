"""Answer engine: retrieval -> LLM reasoning (Groq) -> safety validation -> language-matched reply.
If the LLM is unavailable, a rule-driven FALLBACK replies (always labelled as fallback by the API and UI).
Both paths give useful guidance in the first reply and ask at most one follow-up question."""
import time
from . import kb, llm, retrieval, safety, timing
from .retrieval import find_key, has, match

def _last_assistant(history): return next((t for r, t in reversed(history) if r == "assistant"), None)

def respond(user_texts: list[str], lang: str, asked: int, history=()) -> tuple[str, int]:
    """asked: 0 = no guidance given yet for the current crop, >=1 = guidance already given."""
    latest = user_texts[-1]; prev_crop = find_key(" ".join(user_texts[:-1]), kb.CROPS); new_crop = find_key(latest, kb.CROPS)
    if new_crop and new_crop != prev_crop: user_texts, asked = [latest], 0   # farmer moved to a different crop
    allt = " ".join(user_texts); pick = kb.pick
    if asked >= 1 and has(latest, kb.REPEAT) and _last_assistant(history): return _last_assistant(history), asked
    if has(latest, kb.OOS) and not find_key(latest, kb.SYMPTOMS): return pick(kb.UI["out_of_scope"], lang)[0], asked
    crop, symptom = find_key(allt, kb.CROPS), find_key(allt, kb.SYMPTOMS)
    if not crop:
        ask = any(r == "assistant" and t in set(kb.UI["ask_crop"].values()) for r, t in history)   # never loop on "which crop?"
        return pick(kb.UI["crop_unrecognised" if ask else "ask_crop"], lang)[0], asked
    word = match(allt, kb.CROPS[crop]) or crop
    docs = [d for _, d in retrieval.search(allt, lang, k=50)]
    if not symptom and not docs: return pick(kb.UI["ask_symptom"], lang)[0].replace("{crop}", word), asked
    builtin = next((d for d in docs if d.key in kb.CASES), None); verified = [d for d in docs if d.verified]
    esc = pick(kb.ESCALATE, lang)[0]
    confused, why, first = has(latest, kb.CONFUSED), has(latest, kb.WHY), has(latest, kb.FIRST)
    howmuch, fert = has(latest, kb.HOWMUCH), has(latest, kb.FERT)
    if builtin:
        case = kb.CASES[builtin.key]; g = lambda s: pick(case[s], lang)[0]
        ok = all(lang in case[s] for s in kb.SECTIONS) and lang in case["questions"]
        if asked == 0:
            qs = pick(case["questions"], lang)[0]; q = qs[min(kb.KEYQ.get(builtin.key, 0), len(qs) - 1)]
            return _note("\n\n".join([g("causes"), g("steps"), esc, q]), ok, lang), 1
        body = [g("steps"), esc] if confused else [pick(kb.UI["no_amounts"], lang)[0]] if howmuch else [g("causes"), pick(kb.UI["no_amounts"], lang)[0]] if fert else [g("causes"), g("observe")] if why else [g("steps")] if first else [g("observe"), esc]
        return _note("\n\n".join(body), ok, lang), asked
    if verified:
        top = verified[:2]; main = _note("\n\n".join(d.passage(lang) for d in top), all(lang in d.texts for d in top), lang)
    else:
        main = pick(kb.UI["no_verified"], lang)[0].replace("{crop}", word)
    if asked >= 1 and howmuch: return pick(kb.UI["no_amounts"], lang)[0], asked
    if asked == 0:
        return "\n\n".join([main] + ([esc] if verified else []) + [kb.UI["generic_q"][lang][0]]), 1
    return "\n\n".join([main] + ([esc] if verified else [])), asked

def update_context(ctx: dict, text: str) -> dict:
    """Per-conversation memory of what the farmer told us. A new crop resets crop-specific memory so advice is never mixed between crops."""
    ctx = dict(ctx or {}); crop = find_key(text, kb.CROPS)
    if crop and crop != ctx.get("crop"): ctx = {"crop": crop, "symptoms": []}
    syms = set(ctx.get("symptoms", [])) | {k for k, al in kb.SYMPTOMS.items() if has(text, al)}
    ctx["symptoms"] = sorted(syms)
    if has(text, kb.HOWMUCH) or has(text, kb.FERT): ctx["asked_about_fertilizer"] = True
    return ctx

def respond_full(history: list[tuple[str, str]], text: str, lang: str, asked: int, context: dict | None = None) -> dict:
    T = timing.Watch(); user_texts = [t for r, t in history if r == "user"] + [text]; prev = _last_assistant(history)
    base = {"evidence": [], "sources": [], "llm_error": None, "fallback_reason": None}
    if asked >= 1 and prev and has(text, kb.REPEAT): return {**base, "reply": prev, "asked": asked, "mode": "repeat"}
    new_crop = find_key(text, kb.CROPS); switched = bool(new_crop and new_crop != find_key(" ".join(user_texts[:-1]), kb.CROPS))
    query = text if switched else " ".join(user_texts)
    found = [d for _, d in retrieval.search(query, lang, k=50)]
    hits = [d for d in found if d.verified][:3] + [d for d in found if not d.verified][:1]   # cited sources first, then prototype notes
    base["timings"] = {"retrieval_ms": T.lap()}
    base["evidence"] = [{"id": d.id, "title": d.title, "source": d.source, "verified": d.verified} for d in hits]
    base["sources"] = [{"title": d.title, "url": d.url, "publisher": d.source} for d in hits if d.verified]
    oos = has(text, kb.OOS) and not find_key(text, kb.SYMPTOMS)
    if llm.configured() and hits and not oos:
        try:
            passages = [f"[{d.title}; {d.source}]\n{d.passage(lang)}" for d in hits]
            hist = [] if switched else [{"role": r, "content": t} for r, t in history]
            reply = llm.complete(llm.build_messages(hist + [{"role": "user", "content": text}], passages, lang, has(text, kb.CONFUSED), context))
            base["timings"].update({"llm_" + k: v for k, v in llm.last_timing().items() if k.endswith("_ms")})
            ok, why = safety.validate(reply, lang)
            if ok: return {**base, "reply": reply, "asked": max(asked, 1), "mode": "llm"}
            base["llm_error"] = "blocked by safety check: " + why
        except llm.LLMError as e: base["llm_error"] = str(e)
        except Exception as e: base["llm_error"] = type(e).__name__
    reply, new = respond(user_texts, lang, asked, history)
    reason = "no_api_key" if not llm.configured() else base["llm_error"] or "no_evidence"
    return {**base, "reply": reply, "asked": new, "mode": "guide" if reason == "no_evidence" else "fallback", "fallback_reason": reason}

def _note(text: str, localized: bool, lang: str) -> str:
    return text if localized else kb.UI["fallback_note"][lang] + text
