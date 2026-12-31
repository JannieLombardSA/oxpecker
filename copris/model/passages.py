"""MODEL: pull out the sentences worth reading first.

Sentences are copied word for word, never rewritten or summarised, so the
app can't put words in an author's mouth.
"""

import re

from . import topic as tp

# Words that often mark a result: "found", "increased", "preferred"
_RESULT = re.compile(
    r"\b(?:found|show(?:s|ed|n)?|increas\w+|decreas\w+|declin\w+|higher"
    r"|lower|greater|prefer\w+|avoid\w+|select(?:s|ed|ion)|differ\w+"
    r"|significant\w*|suggest\w*|conclude\w*|recommend\w*|indicat\w+"
    r"|result(?:s|ed)?)\b",
    re.I,
)
# A line that only says "References" or "7. Literature cited"
REFERENCES = re.compile(
    r"^\s*(?:\d+\.?\s*)?(?:references|literature cited|bibliography)\s*:?\s*$",
    re.I | re.M,
)
# A space after a full stop, unless it follows "et al.", "Fig.", "J." etc.
_SENTENCE = re.compile(
    r"(?<!\bet al\.)(?<!\be\.g\.)(?<!\bi\.e\.)(?<!\bFig\.)(?<!\bspp\.)"
    r"(?<!\bsp\.)(?<!\bcf\.)(?<!\bvs\.)(?<!\bNo\.)(?<!\b[A-Z]\.)"
    r"(?<=[.!?])\s+(?=[A-Z(\u201c])"
)


def body_pages(text):
    """Split a paper into pages and leave out its reference list.

    Arguments:
    text -- the text of the PDF, with a form feed between pages

    Returns:
    A list with the text of each page.
    """
    refs = [m.start() for m in REFERENCES.finditer(text)]
    # Early in the text the word is a contents entry, not the list itself.
    if refs and refs[-1] > len(text) * 0.4:
        text = text[: refs[-1]]
    return text.split("\f")


def _usable(sentence, subject):
    """Return True if this is a real sentence about the subject.

    Arguments:
    sentence -- the text to judge
    subject -- patterns for the names of the subject
    """
    if not 50 <= len(sentence) <= 420:
        return False
    if not sentence.endswith((".", "!", "?")):
        return False
    # Mostly digits means a table that was read as text.
    letters = sum(c.isalpha() for c in sentence)
    if letters < len(sentence) * 0.65:
        return False
    return any(p.search(sentence) for p in subject)


def pick(text, subjects, aspects, limit=5):
    """Choose the sentences to read first.

    Arguments:
    text -- the text of the PDF
    subjects -- groups of names for what the topic is about
    aspects -- words for the side of it that matters
    limit -- how many sentences to return

    Returns:
    A list of (page number, sentence) in reading order.
    """
    subject = [tp.pattern(n) for group in subjects for n in group]
    aspect = [tp.pattern(a) for a in aspects]
    ranked, seen = [], set()
    for number, page in enumerate(body_pages(text), 1):
        # "habi-\ntat" -> "habitat"
        joined = re.sub(r"(?<=[a-z])[-\u2010\u00ad]\n(?=[a-z])", "", page)
        for s in _SENTENCE.split(" ".join(joined.split())):
            if s in seen or not _usable(s, subject):
                continue
            seen.add(s)
            cues = len({m.lower() for m in _RESULT.findall(s)})
            sides = sum(bool(p.search(s)) for p in aspect)
            digits = any(c.isdigit() for c in s)
            points = 2 * min(cues, 2) + min(3, sides) + digits
            ranked.append((points, len(ranked), number, s))
    best = sorted(ranked, key=lambda r: (-r[0], r[1]))[:limit]
    return [(n, s) for _, _, n, s in sorted(best, key=lambda r: r[1])]
