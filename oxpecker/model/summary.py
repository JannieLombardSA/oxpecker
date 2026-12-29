"""MODEL: summarise the paper that is open.

There are two kinds of summary:

- Quick: sentences copied word for word from the paper. Always available.
- Plain words: written by a language model on this computer, if there is
  one. A model can make things up, so every point must name the sentences it
  comes from, and check_point() throws out what those sentences do not back.
"""

import json
import re
from collections import Counter
from dataclasses import dataclass, field
from math import log

from .passages import _SENTENCE, body_pages
from .words import say

# The four questions a summary answers
PARTS = ("about", "did", "found", "said")

# Headings that open each part of a paper: "2. Materials and methods"
_HEADINGS = {
    "about": r"abstract|summary|introduction|background",
    "did": r"(?:materials? and )?methods?|methodology|study (?:area|site)"
    r"|materials?|data collection|statistical analysis",
    "found": r"results?(?: and discussion)?|findings",
    "said": r"discussion|conclusions?|management implications"
    r"|recommendations|synthesis",
}
# Words that mark a sentence as an answer to each question
_CUES = {
    "about": r"\b(?:aim\w*|objective\w*|purpose|this (?:study|paper|article)"
    r"|here,? we|we (?:investigat|examin|test|ask|assess|determin|stud)\w*"
    r"|hypothes\w+|little is known)\b",
    "did": r"\b(?:we (?:used|measured|collected|recorded|sampled|counted)"
    r"|w(?:as|ere) (?:measured|collected|recorded|sampled|counted"
    r"|calculated|estimated|analysed|analyzed)|transect\w*|plots?|sites?"
    r"|sample\w*|collar\w*|survey\w*)\b",
    "found": r"\b(?:found|show(?:s|ed)|increas\w+|decreas\w+|declin\w+"
    r"|higher|lower|greater|prefer\w+|avoid\w+|differ\w+|significant\w*"
    r"|no (?:effect|difference|evidence))\b",
    "said": r"\b(?:suggest\w*|conclud\w*|recommend\w*|impl(?:y|ies)\w*"
    r"|indicat\w+|therefore|should|management|we propose|highlight\w*)\b",
}
# "We aimed to test whether clearing increases grass": an aim, not a finding
_AIM = re.compile(
    r"\b(?:aim\w*|objective\w*|purpose|whether|hypothesi[sz]\w*|predicted)\b",
    re.I,
)
# "(Smith et al. 2004)" or "Smith (2004)": what somebody else found
_OTHERS = re.compile(
    r"\bet al\b|\([^()]*\b[A-Z][a-z]+[^()]*\b(?:19|20)\d\d[a-z]?\b[^()]*\)"
)
_WORD = re.compile(r"[a-z\u00c0-\u024f]{4,}")  # words of 4 letters or more
_NUMBER = re.compile(r"\d+(?:[.,]\d+)*")  # "14", "2.25", "1,204"
# Words too common to show that two texts are about the same thing
_COMMON = set(
    "that this with from were have been which their there these those than "
    "then they also when where while into such between both more most other "
    "each during using used study paper authors found results showed".split()
)
READ_MOST = 40  # sentences given to the model for each part
START = 30  # how much of a paper counts as its start, in per cent
# Plain wording shares fewer words with the paper than a copy does. Below
# this share the point is most likely about something else.
SHARED = 0.25
# Words for which the opposite is easily written by mistake
_UP = re.compile(
    r"\b(?:increas|higher|more|greater|larger|rose|grew)\w*", re.I
)
_DOWN = re.compile(
    r"\b(?:decreas|lower|less|fewer|smaller|declin|fell)\w*", re.I
)
# "no effect of", "did not differ", "without"
_NOT = re.compile(r"\b(?:no|not|none|never|neither|nor|without)\b|n't\b", re.I)
_NO_EFFECT = re.compile(
    r"\bno (?:significant |clear )?(?:effect|differen|evidence|relation)\w*"
    r"|\bnot (?:significant|differ|affect)\w*",
    re.I,
)


@dataclass
class Sentence:
    """One sentence of the paper."""

    number: int  # counted from 1 through the whole paper
    page: int  # page of the PDF, from 1
    part: str  # one of PARTS
    text: str


@dataclass
class Point:
    """One line of a summary, with the sentences that back it."""

    text: str
    sources: list = field(default_factory=list)  # Sentence objects


def _part_of(line):
    """Return which part of the paper a heading opens.

    Arguments:
    line -- one line of the paper

    Returns:
    One of PARTS, or an empty text if the line is not such a heading.
    """
    for part, names in _HEADINGS.items():
        # "3.1 RESULTS:" -> found
        if re.fullmatch(
            rf"\s*(?:\d+(?:\.\d+)*\.?\s+)?(?:{names})\s*:?\s*", line, re.I
        ):
            return part
    return ""


def sentences(text):
    """Split a paper into sentences and note where each one stands.

    Arguments:
    text -- the text of the PDF

    Returns:
    A list of Sentence objects, without the reference list.
    """
    out, seen, part = [], set(), "about"
    for page, content in enumerate(body_pages(text), 1):
        blocks, now = [], []
        for line in content.splitlines():
            opened = _part_of(line)
            if opened:
                blocks.append((part, now))
                part, now = opened, []
            else:
                now.append(line)
        blocks.append((part, now))
        for name, lines in blocks:
            cut = r"(?<=[a-z])[-\u2010\u00ad]\n(?=[a-z])"
            # "habi-\ntat" -> "habitat"
            joined = re.sub(cut, "", "\n".join(lines))
            for s in _SENTENCE.split(" ".join(joined.split())):
                letters = sum(c.isalpha() for c in s)
                real = 40 <= len(s) <= 600 and letters > len(s) * 0.6
                if real and s[-1] in ".!?" and s not in seen:
                    seen.add(s)
                    out.append(Sentence(len(out) + 1, page, name, s))
    return out


def _best(found, part, most):
    """Choose the sentences that best answer one question.

    Arguments:
    found -- all Sentence objects
    part -- one of PARTS
    most -- how many to return

    Returns:
    A list of Sentence objects in reading order.
    """
    # The words that answer this question, capitals or not
    cue = re.compile(_CUES[part], re.I)
    ranked = []
    for s in found:
        if part == "found" and (_AIM.search(s.text) or _OTHERS.search(s.text)):
            continue
        cues = len({m.lower() for m in cue.findall(s.text)})
        points = 3 * (s.part == part) + 2 * min(cues, 3)
        if part == "found":
            points += bool(_NUMBER.search(s.text))
        if part == "said" and s.part == "said":
            points += s.number / len(found)  # conclusions come last
        if cues:
            ranked.append((points, s))
    ranked.sort(key=lambda r: (-r[0], r[1].number))
    return sorted((s for _, s in ranked[:most]), key=lambda s: s.number)


def quick(found, most=2):
    """Summarise with the paper's own sentences.

    Arguments:
    found -- the Sentence objects of the paper
    most -- how many sentences for each question

    Returns:
    A dictionary from PARTS to lists of Point. No sentence is used twice.
    """
    out, used = {}, set()
    for part in ("found", "said", "about", "did"):  # findings choose first
        free = [s for s in found if s.number not in used]
        if part == "about":  # a paper says what it is about near the start
            early = max(6, len(found) * START // 100)
            free = [s for s in free if s.number <= early]
        chosen = _best(free, part, most) if free else []
        if part == "about" and not chosen:
            chosen = free[:most]  # its opening words
        used |= {s.number for s in chosen}
        out[part] = [Point(s.text, [s]) for s in chosen]
    return {part: out[part] for part in PARTS}


def _content(text):
    """Return the telling words of a text, cut to their first five letters.

    Arguments:
    text -- any text

    Returns:
    A set, so that "browsing" and "browsed" are the same word.
    """
    words = _WORD.findall(text.lower())
    return {w[:5] for w in words if w not in _COMMON}


def _numbers(text):
    """Return the numbers in a text, written the same way.

    Arguments:
    text -- any text

    Returns:
    A set of texts. "1,204" and "1204" are the same number.
    """
    return {n.replace(",", "").rstrip(".") for n in _NUMBER.findall(text)}


def _turned_round(text, backing):
    """Tell whether a point says the opposite of its sources.

    Arguments:
    text -- the point
    backing -- the sentences it names

    Returns:
    True for "higher" where the paper only has "lower", or for an effect
    where the paper found none.
    """
    up, down = _UP.search(text), _DOWN.search(text)
    was_up, was_down = _UP.search(backing), _DOWN.search(backing)
    if up and not down and was_down and not was_up:
        return True
    if down and not up and was_up and not was_down:
        return True
    return bool(_NO_EFFECT.search(backing)) and not _NOT.search(text)


def check_point(text, numbers, found):
    """Check whether the paper backs a point the model wrote.

    Arguments:
    text -- the point
    numbers -- the sentence numbers the model says it used
    found -- the Sentence objects of the paper

    Returns:
    A Point, or None if the paper does not back it: a source that does not
    exist, a number that is not in the sources, too few shared words,
    no telling words at all, or the opposite of what the paper says.
    """
    by_number = {s.number: s for s in found}
    sources = [by_number[n] for n in numbers if n in by_number]
    text = " ".join(text.split())
    if not text or not sources:
        return None
    backing = " ".join(s.text for s in sources)
    if not _numbers(text) <= _numbers(backing):
        return None
    words = _content(text)
    if not words:
        return None  # it says nothing
    if len(words & _content(backing)) < SHARED * len(words):
        return None
    if _turned_round(text, backing):
        return None
    return Point(text, sources)


# What the model must answer with
_SHAPE = {
    "type": "object",
    "properties": {
        "points": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "text": {"type": "string"},
                    "sentences": {
                        "type": "array",
                        "items": {"type": "integer"},
                    },
                },
                "required": ["text", "sentences"],
            },
        }
    },
    "required": ["points"],
}


def _ask(helper, task, chosen, found):
    """Put one task to the model and check every point it returns.

    Arguments:
    helper -- the local model (see assistant.Helper)
    task -- what to do, in words
    chosen -- the sentences to work from
    found -- all sentences of the paper

    Returns:
    (points, dropped): the points that passed, and how many did not.
    """
    listed = "\n".join(f"[{s.number}] {s.text}" for s in chosen)
    answer = helper.ask(say("prompt.rules"), f"{task}\n\n{listed}", _SHAPE)
    try:
        raw = json.loads(answer)["points"]
    except (ValueError, KeyError, TypeError):
        return [], 1  # not in the asked form, so nothing can be checked
    points = []
    for item in raw:
        point = check_point(item["text"], item["sentences"], found)
        if point:
            points.append(point)
    return points, len(raw) - len(points)


def plain(helper, found, part):
    """Answer one question about the paper in plain words.

    Arguments:
    helper -- the local model
    found -- the Sentence objects of the paper
    part -- one of PARTS

    Returns:
    (points, dropped), as in _ask().
    """
    chosen = _best(found, part, READ_MOST)
    if not chosen:
        return [], 0
    return _ask(helper, say(f"prompt.{part}"), chosen, found)


def closest(question, found, most=14):
    """Find the sentences that are most likely to answer a question.

    Arguments:
    question -- what the person asked
    found -- the Sentence objects of the paper
    most -- how many to return

    Returns:
    A list of Sentence objects in reading order. Rare words count more than
    common ones.
    """
    texts = [_content(s.text) for s in found]
    seen = Counter(w for t in texts for w in t)
    asked = _content(question)
    ranked = []
    for s, words in zip(found, texts):
        points = sum(log(1 + len(found) / seen[w]) for w in asked & words)
        if points:
            ranked.append((points, s))
    ranked.sort(key=lambda r: (-r[0], r[1].number))
    return sorted((s for _, s in ranked[:most]), key=lambda s: s.number)


def answer(helper, found, question):
    """Answer a question about the paper.

    Arguments:
    helper -- the local model, or None to get the paper's own sentences
    found -- the Sentence objects of the paper
    question -- what the person asked

    Returns:
    (points, dropped), as in _ask(). No points means the paper does not
    seem to say.
    """
    chosen = closest(question, found)
    if helper is None:
        return [Point(s.text, [s]) for s in chosen[:5]], 0
    if not chosen:
        return [], 0
    task = say("prompt.question", question=question)
    return _ask(helper, task, chosen, found)
