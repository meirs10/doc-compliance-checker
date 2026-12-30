"""Finds where the two picture readers disagree. Plain code, no model."""

import re
import unicodedata
from collections import Counter

from app.contracts import Disagreement

# A number with its sign and a short unit, so 50 km and 50 m differ.
NUMBER = re.compile(r"((?:(?<![\w)])-)?\d+(?:\.\d+)*)(?:[ ]?([^\W\d_]{1,3}\b|[°%]))?")
WORD = re.compile(r"[^\W\d_]{3,}")


def find_disagreements(ocr_text: str, vision_text: str) -> list[Disagreement]:
    """Numbers are compared with how often each appears, words only by whether
    they appear. Two readers that make the same mistake are not caught."""
    ocr, vision = _normalize(ocr_text), _normalize(vision_text)
    ocr_numbers, vision_numbers = _numbers(ocr), _numbers(vision)
    found = [("number", text, "ocr") for text in (ocr_numbers - vision_numbers).elements()]
    found += [("number", text, "vision") for text in (vision_numbers - ocr_numbers).elements()]
    found += [("word", text, "ocr") for text in _words_missing(ocr, vision)]
    found += [("word", text, "vision") for text in _words_missing(vision, ocr)]
    return [Disagreement(kind=kind, text=text, found_by=by) for kind, text, by in found]


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text.replace("[unreadable]", " "))
    text = re.sub(r"[‐‑‒–—−]", "-", text).replace("^", "")
    return re.sub(r"(?<=\d),(?=\d{3}\b)", "", text)  # 1,250 and 1250 are the same.


def _numbers(text: str) -> Counter[str]:
    return Counter(f"{number} {unit}".strip() for number, unit in NUMBER.findall(text))


def _words_missing(text: str, other: str) -> list[str]:
    """OCR often drops spaces, so look for each word in the other text without them."""
    letters = re.sub(r"[\W\d_]+", "", other).casefold()
    words = dict.fromkeys(WORD.findall(text))
    return [word for word in words if word.casefold() not in letters]
