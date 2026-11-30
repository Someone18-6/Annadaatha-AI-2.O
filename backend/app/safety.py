"""Output validator applied to every LLM reply. Blocks dosages/amounts, links, wrong-language and over-long replies."""
import re
from .lang import detect_text
UNITS = (r"kgs?|g|gms?|grams?|mg|ml|l|ltr|litres?|liters?|%|ppm|quintals?|bags?|packets?|क्विंटल|किलो(?:ग्राम)?|ग्राम|मिली|लीटर|"
         r"కిలో|గ్రాము(?:లు)?|మి\.?లీ|లీటర్|లీటరు|கிலோ|கிராம்|மில்லி|லிட்டர்|ಕಿಲೋ|ಗ್ರಾಂ|ಮಿಲಿ|ಲೀಟರ್|കിലോ|ഗ്രാം|മില്ലി|ലിറ്റർ")
DOSE = re.compile(rf"\d+(?:[.,]\d+)?\s*(?:{UNITS})(?![A-Za-z])", re.I)

def validate(reply: str, lang: str) -> tuple[bool, str]:
    if not reply.strip(): return False, "empty"
    if len(reply) > 1500: return False, "too long"
    if DOSE.search(reply): return False, "contains an amount or dose"
    if re.search(r"https?://|www\.", reply): return False, "contains a link"
    if detect_text(reply)[0] != lang: return False, "wrong language"
    return True, ""
