"""Find the address-book entries that fit the recipient read from a letter.

The letter and the address book rarely spell a doctor the same way:
"Dr. med. Anna Müller" in the letter, "Anna Mueller" in the book;
"Lindenstr. 12" in one, "Linden-Straße 12" in the other. So before comparing,
both sides are brought to one plain form ("normalised"), and the comparison
gives a score from 0 to 1 instead of a yes/no.

This module has no database and no web code, so it can be tested on its own
(see backend/tests/test_matching.py).
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

# Words that say something about the person, not who they are. They are
# removed from names before comparing, so "Dr. med. Anna Müller" and
# "Anna Müller" become the same.
TITLE_WORDS = {
    "dr", "med", "dent", "rer", "nat", "phil", "prof", "pd", "priv", "doz",
    "dipl", "univ", "habil", "mult", "herr", "herrn", "frau", "fr", "hr",
}

# A match must reach this score to be shown at all.
MIN_SCORE = 0.5
# At or above this score, and with no other match close to it, the extension
# may mark the match as the likely one. Staff still see and confirm it.
CONFIDENT_SCORE = 0.85


def normalise_text(value: str) -> str:
    """Lower case, German umlauts spelled out, punctuation turned into spaces.

    "Müller-Lüdenscheidt, Dr." -> "mueller luedenscheidt dr"
    """
    text = (value or "").lower()
    # Spell out the German letters the same way people do when typing
    # without them ("ü" -> "ue"), so both spellings meet.
    for letter, spelled in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
        text = text.replace(letter, spelled)
    # Remove other accents: "é" becomes "e" (NFKD splits a letter from its accent).
    text = unicodedata.normalize("NFKD", text)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    # Anything that is not a letter or digit becomes a space, then runs of
    # spaces become one.
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return text.strip()


def name_tokens(name: str) -> set[str]:
    """The words of a name, without titles: "Dr. med. Anna Müller" -> {"anna", "mueller"}."""
    return {word for word in normalise_text(name).split() if word not in TITLE_WORDS}


def normalise_street(street: str) -> tuple[str, str]:
    """Split a street into (street name, house number) in one plain form.

    "Lindenstr. 12"     -> ("lindenstr", "12")
    "Linden-Straße 12a" -> ("lindenstr", "12a")
    "Am Markt 3"        -> ("am markt", "3")
    """
    text = normalise_text(street)
    # "strasse" and "str" at the end of a word, with or without a space or
    # hyphen before them (hyphens are spaces by now), all become "str" glued
    # to the word before: "linden strasse", "lindenstrasse" -> "lindenstr".
    text = re.sub(r"\s*(strasse|str)\b", "str", text)
    # The house number is the first token that starts with a digit, plus
    # any letter right after it ("27 a" -> "27a").
    match = re.search(r"\b(\d+)\s*([a-z])?\b", text)
    if not match:
        return text, ""
    number = match.group(1) + (match.group(2) or "")
    name = (text[: match.start()] + text[match.end():]).strip()
    return re.sub(r"\s+", " ", name), number


@dataclass
class Recipient:
    """What the extension read from the letter's address block."""

    name: str
    street: str
    postcode: str
    town: str = ""


@dataclass
class Entry:
    """One row of the address book. Matching only uses the first six fields;
    the rest is for the admin page."""

    id: int
    display_name: str
    street: str
    postcode: str
    town: str
    kim_address: str
    note: str = ""
    is_active: bool = True  # switched off entries are kept but never shown in lookups
    changed_by: str = ""    # ATS user who added or last changed it
    changed_at: str = ""    # when (ISO date and time)


@dataclass
class Match:
    entry: Entry
    score: float


def name_score(letter_name: str, book_name: str) -> float:
    """How well two names fit, from 0 to 1.

    Counts the shared words and divides by the length of the shorter name:
    "Anna Müller" against "Gemeinschaftspraxis Müller Kollegen" shares one of
    two words -> 0.5. Using the shorter name means an extra practice word on
    one side does not punish a real match too hard.
    """
    letter_words, book_words = name_tokens(letter_name), name_tokens(book_name)
    if not letter_words or not book_words:
        return 0.0
    shared = letter_words & book_words
    return len(shared) / min(len(letter_words), len(book_words))


def street_score(letter_street: str, book_street: str) -> float:
    """1.0 for the same street and number, 0.7 for the same street only, else 0."""
    letter_name, letter_number = normalise_street(letter_street)
    book_name, book_number = normalise_street(book_street)
    if not letter_name or letter_name != book_name:
        return 0.0
    return 1.0 if letter_number == book_number else 0.7


def score(recipient: Recipient, entry: Entry) -> float:
    """Overall fit. The postcode must be equal; the name counts most.

    Name 70 %, street 30 %: two doctors in the same building share a street,
    so the street alone must never be enough to show a match.
    """
    if recipient.postcode.strip() != entry.postcode.strip():
        return 0.0
    total = 0.7 * name_score(recipient.name, entry.display_name) + 0.3 * street_score(
        recipient.street, entry.street
    )
    return round(total, 3)


def differences(recipient: Recipient, entry: Entry) -> list[str]:
    """What staff should check before copying: "name", "street", both or nothing.

    Stricter than the score. A letter to "Müller" fits the entry "Anna Müller"
    with a full score, but the first name is still unconfirmed, so the name
    counts as different here. Titles and spelling ("Str.", "ue") do not.
    """
    found = []
    if name_tokens(recipient.name) != name_tokens(entry.display_name):
        found.append("name")
    if street_score(recipient.street, entry.street) < 1.0:
        found.append("street")
    return found


def find_matches(recipient: Recipient, candidates: list[Entry]) -> list[Match]:
    """Score every candidate, keep those at or above MIN_SCORE, best first."""
    matches = [Match(entry, score(recipient, entry)) for entry in candidates]
    kept = [m for m in matches if m.score >= MIN_SCORE]
    return sorted(kept, key=lambda m: m.score, reverse=True)


def is_confident(matches: list[Match]) -> bool:
    """True when the best match is clearly ahead: high score, no close second."""
    if not matches or matches[0].score < CONFIDENT_SCORE:
        return False
    return len(matches) == 1 or matches[1].score < matches[0].score - 0.2


KIM_ADDRESS = re.compile(r"^[^@\s]+@[a-z0-9.-]+\.kim\.telematik$", re.IGNORECASE)


def is_kim_address(value: str) -> bool:
    """KIM addresses end in ".kim.telematik", e.g. praxis-mueller@anbieter.kim.telematik."""
    return bool(KIM_ADDRESS.match((value or "").strip()))
