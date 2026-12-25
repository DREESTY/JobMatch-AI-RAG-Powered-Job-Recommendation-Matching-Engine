import hashlib
import json
import re
import unicodedata
from typing import Any

_BULLETS = re.compile(r"^[ \t]*[•●▪◦‣∙·○■❖➢✓\uf0b7\uf0a7*]+[ \t]*", re.MULTILINE)
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\u200b-\u200f\ufeff\u00ad]")
_SENTENCE = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9])|\n+")
_WORD = re.compile(r"[a-z0-9][a-z0-9+#]*(?:\.[a-z0-9+#]+)*")

# English function words, plus filler that appears in most job searches.
STOPWORDS = frozenset({
    "a", "about", "an", "and", "any", "are", "as", "at", "be", "been", "being", "but", "by",
    "can", "could", "do", "does", "for", "from", "had", "has", "have", "he", "her", "his", "i",
    "if", "in", "into", "is", "it", "its", "me", "my", "no", "not", "of", "on", "or", "our",
    "she", "so", "some", "such", "than", "that", "the", "their", "them", "then", "there", "these",
    "they", "this", "those", "to", "us", "using", "was", "we", "were", "what", "when", "where",
    "which", "who", "will", "with", "would", "you", "your", "find", "show", "looking", "search",
    "want", "need", "job", "jobs", "role", "roles", "position", "positions", "suitable",
    "candidate", "candidates", "requiring", "require", "requires", "required", "experience",
    "work", "working", "opportunities", "opportunity", "vacancies", "vacancy",
})  # fmt: skip


def clean_text(text: str) -> str:
    """Normalise unicode, bullets and whitespace while keeping line structure."""
    text = unicodedata.normalize("NFKC", text).replace("\r\n", "\n").replace("\r", "\n")
    text = _CONTROL.sub("", text)
    text = _BULLETS.sub("- ", text)
    text = re.sub(r"(\w)-\n(?=[a-z])", r"\1", text)  # words hyphenated across lines
    text = re.sub(r"[ \t]+", " ", text)
    text = "\n".join(line.strip() for line in text.split("\n"))
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def tokenize(text: str) -> list[str]:
    """Lowercase tokens for keyword search; keeps terms such as c++, c# and node.js."""
    return [
        token
        for token in _WORD.findall(text.lower())
        if token not in STOPWORDS and (len(token) > 1 or token in {"c", "r"})
    ]


def split_sentences(text: str) -> list[str]:
    parts = (part.strip(" -\t") for part in _SENTENCE.split(text))
    return [part for part in parts if part]


def stable_hash(payload: Any) -> str:
    serialised = json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(serialised.encode()).hexdigest()
