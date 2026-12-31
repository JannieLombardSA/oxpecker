"""MODEL: finds text in a document that is the same as text in a source.

This finds similar text, which is not the same as plagiarism: a quotation
with its source is similar too. Only a person can judge that. And nobody can
say from this that a text is free of plagiarism, since most of what was ever
written can't be searched.
"""

import re
from bisect import bisect_right
from dataclasses import dataclass, field

RUN = 5  # words in a row that must be the same to begin with
LEAST = 8  # the same words that make a passage worth looking at
GAP = 2  # words that may be changed in the middle of a passage
AFTER = 160  # letters after a passage in which its source may be named

# What the person did with a passage. The words are under "similar.state".
FINE, NO_SOURCE, NO_MARKS, BARE = "fine", "no_source", "no_marks", "bare"

PAPER, AI, ONLINE = "paper", "ai", "online"  # where a source comes from

# Letters and numbers; "semi-arid" gives two words, as in a broken line
_WORD = re.compile(r"[^\W_]+(?:['\u2019][^\W_]+)?")
# A word that is broken at the end of a line: "vegeta-" and then "tion"
_BROKEN = re.compile(r"(?<=[a-z])-\s*\n\s*(?=[a-z])")
# Text in quotation marks: "so" or \u201cso\u201d
_QUOTED = re.compile(r"[\"\u201c][^\"\u201c\u201d\n]{10,}[\"\u201d]")
# "(Smit 2014)", "Smit (2014a, p. 3)" or "[12, 14]"
_CITED = re.compile(
    r"\([^()]*\b(?:1[89]|20)\d\d[a-z]?\b[^()]*\)|\[[\d,\s-]+\]"
)


@dataclass
class Source:
    """A text to compare with."""

    title: str
    text: str
    kind: str = PAPER
    paper: dict = None  # the paper it is, or that the AI wrote about


@dataclass
class Passage:
    """A part of the document that is the same as a part of a source."""

    start: int  # the letters of the document
    end: int
    text: str
    same: int  # how many words are the same
    state: str
    sources: list = field(default_factory=list)  # (Source, its own words)


def _words(text):
    """Split a text in words.

    Arguments:
    text -- any text

    Returns:
    (words in small letters, their places in the text).
    """
    found = list(_WORD.finditer(text))
    return [m.group(0).lower() for m in found], [m.span() for m in found]


def _state(text, start, end):
    """See whether a passage is quoted, and whether a source is named.

    Arguments:
    text -- the document
    start, end -- the passage

    Returns:
    FINE, NO_SOURCE, NO_MARKS or BARE.
    """
    middle = (start + end) // 2
    quoted = any(m.start() <= middle < m.end() for m in _QUOTED.finditer(text))
    first = text.rfind("\n", 0, start) + 1  # the paragraph it stands in
    last = text.find("\n", end)
    last = min(len(text) if last < 0 else last, end + AFTER)
    # "Smit (2014) wrote" also names the source, just before it.
    around = text[max(first, start - AFTER) : last]
    named = bool(_CITED.search(around))
    if quoted:
        return FINE if named else NO_SOURCE
    return NO_MARKS if named else BARE


def _stretches(places):
    """Join places that follow each other, in the document and the source.

    Two sentences that were copied from different pages stay apart, so each
    is shown with its own words in the source.

    Arguments:
    places -- word number in the document -> word number in the source

    Returns:
    A list of (first, last, how many are the same) in word numbers.
    """
    out = []
    for i in sorted(places):
        last = out[-1][1] if out else i
        step = places[i] - places[last]  # in the source
        if out and i - last <= GAP + 1 and 0 < step <= 2 * GAP + 1:
            out[-1] = (out[-1][0], i, out[-1][2] + 1)
        else:
            out.append((i, i, 1))
    return [one for one in out if one[2] >= LEAST]


def compare(text, sources, stopped=lambda: False):
    """Find the passages that are the same as in a source.

    Arguments:
    text -- the document, without its reference list
    sources -- Source objects
    stopped -- returns True when the search must end

    Returns:
    A list of Passage in the order of the document. A passage that is in
    more than one source is given once, with all of them.
    """
    words, spans = _words(text)
    runs = {}
    for i in range(len(words) - RUN + 1):
        runs.setdefault(tuple(words[i : i + RUN]), []).append(i)
    found = []
    for source in sources:
        if stopped():
            break
        own = _BROKEN.sub("", source.text)
        theirs, places = _words(own)
        same = {}  # word of the document -> word of the source
        for j in range(len(theirs) - RUN + 1):
            for i in runs.get(tuple(theirs[j : j + RUN]), ()):
                # What goes on from the word before is the same sentence.
                goes_on = same.get(i + RUN - 2) == j + RUN - 2
                for k in range(RUN):
                    if goes_on or i + k not in same:
                        same[i + k] = j + k
        for first, last, n in _stretches(same):
            a, b = same[first], same[last]
            excerpt = " ".join(own[places[a][0] : places[b][1]].split())
            found.append((first, last, n, source, excerpt))
    return _joined(text, spans, found)


def _joined(text, spans, found):
    """Put passages that overlap together.

    Arguments:
    text -- the document
    spans -- the places of its words
    found -- (first word, last word, words that are the same, Source, the
        words of the source)

    Returns:
    A list of Passage.
    """
    out, reach = [], -1
    for first, last, n, source, excerpt in sorted(found, key=lambda f: f[:2]):
        start, end = spans[first][0], spans[last][1]
        if first <= reach:
            one = out[-1]
            one.end = max(one.end, end)
            one.same = max(one.same, n)
        else:
            one = Passage(start, end, "", n, "")
            out.append(one)
        one.sources.append((source, excerpt))
        reach = max(reach, last)
    for one in out:
        one.text = " ".join(text[one.start : one.end].split())
        one.state = _state(text, one.start, one.end)
    return out


def share(text, passages):
    """Count the words that are in passages which still need attention.

    Arguments:
    text -- the document
    passages -- from compare()

    Returns:
    (words in such passages, words in the document).
    """
    open_ones = [p for p in passages if p.state != FINE]
    counted = sum(len(_words(p.text)[0]) for p in open_ones)
    return counted, len(_words(text)[0])


def phrases(text, passages, most, long):
    """Choose phrases to look up online.

    Arguments:
    text -- the document
    passages -- what was found already; it is not looked up again
    most -- how many phrases at most
    long -- how many words each has

    Returns:
    (phrases, sentences): a list of (start, end, phrase), spread over the
    whole document, and the number of sentences that could be looked up.
    """
    known = [(p.start, p.end) for p in passages]
    known += [m.span() for m in _QUOTED.finditer(text)]
    known.sort()
    starts = [a for a, _ in known]
    out = []
    # A sentence ends with a full stop and a space, or with the paragraph.
    for m in re.finditer(r"[^\n]+?(?:[.!?](?=\s)|$)", text, re.M):
        words = list(_WORD.finditer(m.group(0)))
        if len(words) < long + 3:
            continue
        i = (len(words) - long) // 2  # the middle is the most its own
        start = m.start() + words[i].start()
        end = m.start() + words[i + long - 1].end()
        before = bisect_right(starts, end) - 1
        if before >= 0 and known[before][1] > start:
            continue
        out.append((start, end, " ".join(text[start:end].split())))
    step = max(1, -(-len(out) // most))
    return out[::step], len(out)


def found_online(text, start, end, phrase, papers):
    """Make a passage of a phrase that was found online.

    Arguments:
    text -- the document
    start, end -- the place of the phrase
    phrase -- its words
    papers -- a list of (title, address) of the papers with these words

    Returns:
    A Passage.
    """
    sources = [
        (Source(title, "", ONLINE, {"page": address}), "")
        for title, address in papers
    ]
    same = len(phrase.split())
    return Passage(start, end, phrase, same, _state(text, start, end), sources)
