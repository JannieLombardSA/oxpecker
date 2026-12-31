"""MODEL: scientific names of species in a text.

A genus and a species are written in italics; "sp.", "spp." and the names of
families are not. A name is certain if the genus is on the list of the app
(data/genera.txt) and the second word looks like a species. Every other name
that looks like one is only offered, and the person decides.
"""

import json
import re
from pathlib import Path

_DATA = Path(__file__).resolve().parent.parent / "data"
# "Diceros bicornis" or "Diceros bicornis minor"
_PAIR = re.compile(
    r"\b([A-Z][a-z]{2,}(?:-[A-Z][a-z]+)?) ([a-z]{3,}(?:-[a-z]+)?)"
    r"(?: ([a-z]{4,}))?\b"
)
_ALONE = re.compile(r"\b([A-Z][a-z]{2,}) spp?\.")  # "Grewia spp."
# How the second word of a scientific name can end
_ENDS = re.compile(
    r"(?:us|a|um|is|ii|i|ae|ense|oides|ans|ens|or|ax|ix|ex|yx|er|ops|"
    r"icola|on)$"
)


_WORDS = json.loads((_DATA / "latin.json").read_text("utf-8"))
_ALSO, _NEVER = set(_WORDS["also"]), set(_WORDS["not_species"])
_THIRD = set(_WORDS["third"])  # English words that are subspecies too


def _genera():
    """Return the genera on the list."""
    lines = (_DATA / "genera.txt").read_text("utf-8").splitlines()
    return {n for li in lines if not li.startswith("#") for n in li.split()}


def _is_species(word, sure):
    """Return True if a word can be the species of a name.

    Arguments:
    word -- in small letters
    sure -- True if the genus is on the list
    """
    if word in _NEVER:
        return False
    return bool(_ENDS.search(word)) or (sure and word in _ALSO)


def find(text, decided=None):
    """Return the scientific names in a text.

    Arguments:
    text -- the text of a document
    decided -- name -> True or False: what the person said before

    Returns:
    (names to write in italics, names to ask about), each in the order of
    the text. A name with a shortened genus, D. bicornis, is there as well.
    """
    decided, genera = decided or {}, _genera()
    sure, ask = {}, {}
    for m in _PAIR.finditer(text):
        genus, species, third = m.groups()
        known = genus in genera
        if not _is_species(species, known):
            continue
        name = f"{genus} {species}"
        if known and third and (third in _THIRD or _is_species(third, False)):
            sure[f"{name} {third}"] = True  # with its subspecies
        if decided.get(name, known):
            sure[name] = True
            short = f"{genus[0]}. {species}"
            if short in text:
                sure[short] = True
        elif name not in decided:
            ask[name] = True
    for m in _ALONE.finditer(text):
        if m.group(1) in genera:
            sure[m.group(0)] = True
    return list(sure), list(ask)
