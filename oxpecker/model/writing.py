"""MODEL: lets the language model answer from a paper, in small steps.

A model that fits on an ordinary computer does one small job well, and three
jobs at once badly. So each step asks only one thing:

1. Read. A long paper is read piece by piece, and of each piece the model
   only says which sentences help. A short paper is used whole.
2. Write. The model gets those sentences and writes ordinary prose.
3. Check. The app looks up which sentence of the paper backs each sentence
   of the answer. If the words differ too much to tell, the model is asked
   about that one sentence. What is not backed is left out.
"""

import json
import re

from .summary import (
    PARTS,
    Point,
    backs,
    best_of,
    closest,
    direct,
    likely,
    numbers_in,
    turned_round,
)
from .words import say

ROOM = 9000  # letters of the paper the model can keep in mind while it writes
PIECE = 5000  # letters that it reads at a time in a long paper
MOST = 5  # sentences that it may point out in one piece
SURE = 0.5  # with this part of its words in the paper, a sentence is backed
NONE = "NOT IN THE PAPER"  # what the model says if there is no answer
_PICK = {
    "type": "object",
    "properties": {
        "numbers": {
            "type": "array",
            "items": {"type": "integer"},
            "maxItems": MOST,
        }
    },
    "required": ["numbers"],
}
# The end of a sentence: a full stop, a space and then a capital or number
_END = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\u201c\"'(])")
# What the model may put before a line although it was told not to:
# "- ", "2. ", "**Results:** " or "### "
_MARKS = re.compile(r"^(?:[-*\u2022#]+\s+|\d{1,2}[.)]\s+)")

# "How do you calculate transect length" wants steps, "how many" does not.
_HOW = re.compile(r"\W*how (?:do|did|can|to|is|are)\b", re.I)


def _size(sentences):
    """Return how many letters sentences have together.

    Arguments:
    sentences -- Sentence objects
    """
    return sum(len(s.text) + 1 for s in sentences)


def _pieces(found):
    """Divide a paper in pieces of a few paragraphs.

    Arguments:
    found -- the Sentence objects of the paper

    Returns:
    A list of lists.
    """
    out = [[]]
    for s in found:
        if out[-1] and _size(out[-1]) + len(s.text) > PIECE:
            out.append([])
        out[-1].append(s)
    return out


def _numbers(answer):
    """Return the numbers the model gave, or none if it gave nonsense.

    Arguments:
    answer -- its JSON
    """
    try:
        return [int(n) for n in json.loads(answer)["numbers"]][:MOST]
    except (ValueError, KeyError, TypeError):
        return []


def read(helper, found, question):
    """Step 1: find what the paper has on a question.

    Arguments:
    helper -- the local model
    found -- the Sentence objects of the paper
    question -- what the person wants to know

    Returns:
    Sentence objects in reading order, never more than ROOM letters.
    """
    paper = [s for s in found if s.part]
    if _size(paper) <= ROOM:
        return paper
    picked = []
    for piece in _pieces(paper):
        lines = "\n".join(f"[{s.number}] {s.text}" for s in piece)
        task = say("prompt.pick", question=question, lines=lines)
        got = _numbers(helper.ask(say("prompt.pick_rules"), task, _PICK))
        picked += [s for s in piece if s.number in got]
    # The app's own search is a second opinion.
    ranked = [s for points, s in likely(question, paper) if points > 0]
    kept, room = {}, ROOM
    place = {s.number: i for i, s in enumerate(paper)}
    wanted = picked + ranked[:8]
    # The sentence before and after often says what "it" or "this" is.
    for step in (0, 1, -1):
        for s in wanted:
            i = place[s.number] + step
            if 0 <= i < len(paper) and paper[i].number not in kept:
                room -= len(paper[i].text) + 1
                if room < 0:
                    return [s for s in paper if s.number in kept]
                kept[paper[i].number] = True
    return [s for s in paper if s.number in kept]


def split(text):
    """Divide what the model wrote in paragraphs and sentences.

    Arguments:
    text -- its answer

    Returns:
    A list of (sentence, opens): opens is True where a paragraph starts.
    """
    out = []
    for paragraph in text.replace("**", "").splitlines():
        paragraph = _MARKS.sub("", paragraph.strip())
        for i, s in enumerate(_END.split(paragraph)):
            if any(c.isalpha() for c in s):
                out.append((s.strip(), i == 0))
    return out


def trace(helper, text, evidence):
    """Step 3: find the sentence of the paper behind a sentence.

    Arguments:
    helper -- the local model
    text -- a sentence the model wrote
    evidence -- the Sentence objects that it wrote from

    Returns:
    A list of Sentence objects, empty if the paper does not say this.
    """
    near = closest(text, evidence, 6)
    ranked = [s for p, s in likely(text, evidence) if s in near]
    for sources in [[s] for s in ranked] + [ranked[:2], ranked[:3]]:
        if backs(text, sources, SURE):
            return sources
    # A number that is nowhere in the evidence was made up, and no model
    # needs to be asked about that.
    if not near or not numbers_in(text) <= numbers_in(near, True):
        return []
    lines = "\n".join(f"[{s.number}] {s.text}" for s in near)
    task = say("prompt.trace", text=text, lines=lines)
    got = _numbers(helper.ask(say("prompt.trace_rules"), task, _PICK))
    sources = [s for s in near if s.number in got]
    backing = " ".join(s.text for s in sources)
    if not sources or turned_round(text, backing):
        return []
    return sources


def write(helper, task, evidence, question=""):
    """Steps 2 and 3: let the model write, and check it.

    Arguments:
    helper -- the local model
    task -- what to write
    evidence -- the Sentence objects to write from
    question -- what the person asked, or an empty text for a summary

    Returns:
    (points, dropped): a Point for each sentence that the paper backs, and
    how many it does not back.
    """
    paper = " ".join(s.text for s in evidence)
    text = helper.ask(
        say("prompt.write_rules"), say("prompt.write", text=paper, task=task)
    )
    if NONE in text.upper():
        return [], 0
    points, dropped, seen, opens = [], 0, set(), False
    for sentence, first in split(text):
        opens = opens or first
        sentence = direct(sentence, question)
        if sentence in seen:
            continue
        seen.add(sentence)
        sources = trace(helper, sentence, evidence)
        if sources:
            points.append(Point(sentence, sources, opens))
            opens = False
        else:
            dropped += 1
    return points, dropped


def summarise(helper, found, part):
    """Summarise one side of the paper.

    Arguments:
    helper -- the local model
    found -- the Sentence objects of the paper
    part -- one of PARTS

    Returns:
    (points, dropped), as from write().
    """
    assert part in PARTS
    evidence = [s for s in found if s.part]
    if _size(evidence) > ROOM:
        chosen, room = [], ROOM
        for s in best_of(found, part):
            room -= len(s.text) + 1
            if room < 0:
                break
            chosen.append(s)
        evidence = sorted(chosen, key=lambda s: s.number)
    if not evidence:
        return [], 0
    return write(helper, say(f"prompt.{part}"), evidence)


def answer(helper, found, question, before=()):
    """Answer a question about the paper.

    Arguments:
    helper -- the local model, or None to get the paper's own sentences
    found -- the Sentence objects of the paper
    question -- what the person asked
    before -- (question, answer) pairs from earlier in the conversation

    Returns:
    (points, dropped, near): the first two as from write(), and the paper's
    own sentences that come closest, also as points. Those are for when
    there is no model, or when it gives no answer that the paper backs.
    """
    words = question
    if before and len(question.split()) < 7:
        words = f"{before[-1][0]} {question}"  # "And why is that?"
    ranked = [s for points, s in likely(words, found) if points > 0 and s.part]
    near = sorted(ranked[:5], key=lambda s: s.number)
    near = [Point(s.text, [s]) for s in near]
    if helper is None:
        return [], 0, near
    earlier = "".join(
        say("prompt.earlier", question=q, answer=a) for q, a in before[-1:]
    )
    kind = "how" if _HOW.match(question) else "ask"
    task = earlier + say(f"prompt.{kind}", question=question)
    evidence = read(helper, found, words)
    points, dropped = write(helper, task, evidence, question)
    return points, dropped, near
