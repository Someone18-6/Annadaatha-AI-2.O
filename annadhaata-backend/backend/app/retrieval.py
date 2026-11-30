"""Knowledge retrieval with provenance. Built-in documents are the prototype notes from kb.py (verified=False).
Real sources are added as JSON files in KNOWLEDGE_DIR and are rejected unless they carry full provenance."""
import glob, json, math, os, re
from collections import Counter
from dataclasses import dataclass, field
from . import kb

VIRAMAS = "\u094d\u0bcd\u0c4d\u0ccd\u0d4d"
REQUIRED = ("id", "title", "publisher", "url", "date", "crop", "text")
KNOWLEDGE_DIR = os.getenv("KNOWLEDGE_DIR", "/srv/knowledge")

def match(text: str, aliases):
    """Return the first alias found in text, else None. English aliases match at word starts ('rice' no longer matches 'price');
    an alias ending in a virama also matches its inflected stem."""
    t = text.lower()
    for a in aliases:
        a = a.lower()
        if a.isascii():
            if a.endswith("$"):      # exact-word marker for short Romanised aliases ('dhan$' must not match 'dhanyavad')
                if re.search(r"\b" + re.escape(a[:-1]) + r"\b", t): return a[:-1]
            elif re.search(r"\b" + re.escape(a), t): return a
        elif a in t or (a[-1] in VIRAMAS and a[:-1] in t): return a
    return None

def has(text: str, aliases) -> bool: return match(text, aliases) is not None

def find_key(text: str, table: dict):
    return next((k for k, al in table.items() if has(text, al)), None)

@dataclass
class Doc:
    id: str; title: str; source: str; verified: bool; crop: str; symptoms: list | None
    texts: dict; aliases: list = field(default_factory=list); key: tuple | None = None; url: str = ""
    def passage(self, lang: str) -> str: return self.texts.get(lang) or self.texts["en"]

def _builtin() -> list[Doc]:
    docs = []
    for (crop, sym), case in kb.CASES.items():
        texts = {l: "\n".join(case[s][l] for s in kb.SECTIONS) + "\nFollow-up questions: " + " ".join(case["questions"][l])
                 for l in ("en", "hi", "te", "ta", "kn", "ml") if l in case["questions"] and all(l in case[s] for s in kb.SECTIONS)}
        docs.append(Doc(f"proto-{crop}-{sym}", f"Prototype notes: {crop} {sym}", "Annadata prototype notes (NOT verified against ICAR/KVK sources)",
                        False, crop, [sym], texts, key=(crop, sym)))
    return docs

def load_ingested(directory: str):
    docs, rejected = [], []
    for f in sorted(glob.glob(os.path.join(directory, "*.json"))):
        try:
            d = json.load(open(f, encoding="utf-8"))
            missing = [k for k in REQUIRED if not d.get(k)]
            if missing or not isinstance(d["text"], dict) or "en" not in d["text"]: raise ValueError(f"missing {missing or 'text.en'}")
            sy = d.get("symptom"); sy = [sy] if isinstance(sy, str) else sy
            docs.append(Doc(d["id"], d["title"], f'{d["publisher"]}, {d["date"]}, {d["url"]}', True, d["crop"], sy, d["text"], d.get("aliases", []), url=d["url"]))
        except Exception as e:
            rejected.append(f"{os.path.basename(f)}: {e}")
    return docs, rejected

_state: dict = {}
def reload(directory: str | None = None):
    ing, rej = load_ingested(directory or KNOWLEDGE_DIR)
    docs = _builtin() + ing
    grams = {d.id: Counter(_g(" ".join(d.texts.values()))) for d in docs}
    df = Counter(g for c in grams.values() for g in c)
    _state.update(docs=docs, grams=grams, df=df, rejected=rej)

def _g(t: str): t = re.sub(r"\s+", " ", t.lower()); return [t[i:i + 3] for i in range(len(t) - 2)]

def search(query: str, lang: str = "en", k: int = 3) -> list:
    """Gate by crop (and symptom for built-in docs), then rank by character-trigram TF-IDF cosine."""
    if not _state: reload()
    q = query.lower(); n = len(_state["docs"])
    crops = {c for c, al in kb.CROPS.items() if has(q, al)}; syms = {s for s, al in kb.SYMPTOMS.items() if has(q, al)}
    qv = Counter(_g(q)); idf = lambda g: math.log((n + 1) / (_state["df"].get(g, 0) + 1)) + 1
    out = []
    for d in _state["docs"]:
        if not (d.crop in crops or has(q, d.aliases)): continue
        if d.symptoms and not (set(d.symptoms) & syms): continue
        dv = _state["grams"][d.id]
        num = sum(qv[g] * idf(g) * dv[g] * idf(g) for g in qv if g in dv)
        den = math.sqrt(sum((c * idf(g)) ** 2 for g, c in qv.items())) * math.sqrt(sum((c * idf(g)) ** 2 for g, c in dv.items())) or 1
        out.append((num / den, d))
    return sorted(out, key=lambda x: (not x[1].verified, -x[0]))[:k]   # verified sources first

def stats() -> dict:
    if not _state: reload()
    docs = _state["docs"]; v = sum(d.verified for d in docs)
    return {"documents": len(docs), "verified_sources": v, "prototype_notes": len(docs) - v, "rejected": _state["rejected"]}
