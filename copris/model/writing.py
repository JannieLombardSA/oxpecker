"""MODEL: lets the language model answer from a paper.

A model that fits on an ordinary computer writes well if it has only one
thing to do. So the app does the rest:

1. The app chooses what the model reads. A short paper is used whole.
2. The model writes ordinary prose. Each sentence is shown as soon as the
   app has checked it.
3. The app looks up which sentence of the paper is behind each sentence of
   the answer, to show its page. A sentence with a number that is not in the
   paper, or that says the opposite of it, is left out.
"""

import re
from collections.abc import Callable
from dataclasses import dataclass

from .summary import (
    PARTS,
    Point,
    best_of,
    closest,
    direct,
    likely,
    numbers_in,
    same_way,
    shared,
    turned_round,
)
from .words import say

ROOM = 8000  # letters of the paper that the model reads for one answer
OPENING = 1800  # letters at the start, about the length of an abstract
SURE = 0.5  # with this part of its words in the paper, a sentence is backed
LIKELY = 0.6  # a conclusion must be this close to one in the paper
GROUND = 0.4  # with less of its words anywhere in the paper it was made up
NONE = "NOT IN THE PAPER"  # what the model says if there is no answer
# The end of a sentence: a full stop, a space and then a capital or number
_END = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\u201c\"'(])")
# "58.9% vs. 48.5%" and "impala, kudu, etc. The" stay whole: these words end
# in a full stop but not the sentence.
_SHORT = re.compile(
    r"\b(?:vs|e\.g|i\.e|cf|ca|approx|al|figs?|spp?|no|dr|prof|st)\.$", re.I
)
# ", meaning the treatment worked": the model likes to add a conclusion.
_SO = re.compile(
    r",\s+(?:and )?(?:thus |thereby |therefore )?(?:meaning|which means"
    r"|which shows|suggesting|showing|indicating|ensuring|proving)\b"
    r"(.+?)[.]?$",
    re.I,
)
# "in the presence of elephant", "where elephants were present"
_WITH = re.compile(r"\bpresen(?:ce|t)\b", re.I)
# "in the absence of elephant", "without elephants"
_WITHOUT = re.compile(r"\b(?:absen(?:ce|t)|without)\b", re.I)
# "The paper does not mention any costs" is an answer, but not a sentence
# that can be found in the paper.
_ABSENT = re.compile(
    r"^the (?:paper|text|study) (?:does not|doesn't|never) "
    r"(?:mention|say|state|give|report|contain|specify|provide|describe)\b",
    re.I,
)
# What the model may put before a line although it was told not to:
# "- ", "2. " or "### "
_MARKS = re.compile(r"^(?:[-*\u2022#]+\s+|\d{1,2}[.)]\s+)")
# "How do you calculate transect length" wants steps, "how many" does not.
_HOW = re.compile(r"\W*how (?:do|did|can|to|is|are)\b", re.I)


@dataclass(frozen=True)
class Watch:
    """Follows the model while it writes."""

    told: Callable[[list[Point]], None] | None = None  # gets the points so far
    stopped: Callable[[], bool] | None = None  # True if it must stop


NOBODY = Watch()


def _size(sentences):
    """Return how many letters sentences have together.

    Arguments:
    sentences -- Sentence objects
    """
    return sum(len(s.text) + 1 for s in sentences)


def _fit(paper, ranked):
    """Choose as much of a paper as the model can read at once.

    Arguments:
    paper -- its Sentence objects
    ranked -- the same ones, the most useful first

    Returns:
    Sentence objects in reading order. The opening is always there, because
    the abstract says what matters most. Each useful sentence brings the ones
    around it, which often say what "it" or "this" is.
    """
    if _size(paper) <= ROOM:
        return paper
    place = {s.number: i for i, s in enumerate(paper)}
    kept, room = set(), ROOM
    for s in paper:
        room -= len(s.text) + 1
        if room < ROOM - OPENING:
            room += len(s.text) + 1
            break
        kept.add(s.number)
    for s in ranked:
        i = place[s.number]
        for near in paper[max(0, i - 1) : i + 2]:
            if near.number in kept:
                continue
            room -= len(near.text) + 1
            if room < 0:
                return [s for s in paper if s.number in kept]
            kept.add(near.number)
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
        parts = []
        for piece in _END.split(paragraph):
            if parts and _SHORT.search(parts[-1]):
                parts[-1] += " " + piece
            else:
                parts.append(piece)
        for i, s in enumerate(parts):
            if any(c.isalpha() for c in s):
                out.append((s.strip(), i == 0))
    return out


def _sums(numbers):
    """Return what comes out if any two whole numbers are added.

    Arguments:
    numbers -- the numbers as text

    "Four and eight people left. That is 12 people" has a number that is not
    in the paper, but it is only a sum of two that are.
    """
    whole = [int(n) for n in numbers if n.isdigit()]
    return {str(a + b) for i, a in enumerate(whole) for b in whole[i + 1 :]}


def misplaced(text, evidence, before=""):
    """Tell whether numbers were given to the wrong side of a comparison.

    Arguments:
    text -- a sentence the model wrote
    evidence -- the Sentence objects that it wrote from
    before -- the sentence it wrote before this one

    Returns:
    True for "with elephants, 58.9 % shrubs" where the paper has that number
    for the place without elephants, and the other way round.
    """
    # "With elephants ... This was 58.9 %": the side can be a sentence back.
    said = text if _WITH.search(text) or _WITHOUT.search(text) else before
    with_it, without = _WITH.search(said), _WITHOUT.search(said)
    if bool(with_it) == bool(without):
        return False  # it names no side, or both
    here = {n for n in numbers_in(text) if len(n) > 2}
    sources = [s.text for s in evidence if len(here & numbers_in([s])) > 1]
    if not sources:
        return False
    for source in sources:
        wrong, right = _WITHOUT.search(source), _WITH.search(source)
        if without:
            wrong, right = right, wrong
        if right or not wrong:
            return False
    return True


def trace(text, evidence, before=""):
    """Find the sentence of the paper behind a sentence of the answer.

    Arguments:
    text -- a sentence the model wrote
    evidence -- the Sentence objects that it wrote from
    before -- the sentence it wrote before this one

    Returns:
    A list of Sentence objects, the closest first. It is empty if the words
    differ too much to tell. None means that the sentence must go: it has a
    number that is not in the paper, is about something else, or says the
    opposite.
    """
    known = numbers_in(evidence, True)
    nearby = numbers_in(f"{before} {text}", True) & known
    if not numbers_in(text) <= known | _sums(nearby):
        return None
    if misplaced(text, evidence, before):
        return None
    if _ABSENT.search(text):
        return []
    if shared(text, evidence) < GROUND:
        return None
    near = closest(text, evidence, 6)
    here = numbers_in(text)
    near.sort(
        key=lambda s: (
            not here <= numbers_in([s], True),  # its numbers come first
            -shared(text, [s]),
        )
    )
    # The sentence that is most like it decides whether it says the opposite.
    if near and shared(text, near[:1]) >= SURE:
        if not turned_round(text, near[0].text):
            return near[:1]
        # "Untreated plots had more" is no reason to drop "treated plots had
        # less", as long as another sentence says so.
        for s in near[1:]:
            if (
                shared(text, [s]) >= GROUND
                and same_way(text, s.text)
                and not turned_round(text, s.text)
            ):
                return [s]
        return None
    for sources in (near[:2], near[:3]):
        if shared(text, sources) >= SURE:
            return None if turned_round(text, near[0].text) else sources
    return []


def sober(text, evidence):
    """Take away a conclusion that the model hung on to a sentence.

    Arguments:
    text -- a sentence the model wrote
    evidence -- the Sentence objects that it wrote from

    Returns:
    The sentence. It stays whole if the paper draws that conclusion too.
    """
    extra = _SO.search(text)
    if not extra:
        return text
    near = closest(extra[1], evidence, 6)
    if any(shared(extra[1], [s]) >= LIKELY for s in near):
        return text
    return text[: extra.start()] + "."


class _Check:
    """Checks what the model writes, sentence by sentence."""

    def __init__(self, evidence, question):
        """Start with nothing.

        Arguments:
        evidence -- the Sentence objects that it writes from
        question -- what the person asked, or an empty text for a summary
        """
        self.evidence, self.question = evidence, question
        self.points, self.dropped = [], 0
        self.taken = 0  # sentences that were looked at already
        self.seen, self.opens, self.before = set(), False, ""

    def take(self, text, is_whole):
        """Look at the sentences that are new.

        Arguments:
        text -- all that the model wrote so far
        is_whole -- False while it still writes; its last sentence can then
            still change

        Returns:
        True if something was added.
        """
        parts = split(text)
        ready = parts if is_whole else parts[:-1]
        had = len(self.points)
        for sentence, first in ready[self.taken :]:
            self._look_at(sentence, first)
        self.taken = max(self.taken, len(ready))
        return len(self.points) > had

    def _look_at(self, sentence, first):
        """Keep a sentence, or leave it out if the paper does not back it.

        Arguments:
        sentence -- the sentence
        first -- True if a paragraph starts with it
        """
        self.opens = self.opens or first
        sentence = sober(direct(sentence, self.question), self.evidence)
        if sentence in self.seen:
            return
        self.seen.add(sentence)
        sources = trace(sentence, self.evidence, self.before)
        self.before = sentence
        if sources is None:
            self.dropped += 1
            return
        self.points.append(Point(sentence, sources, self.opens))
        self.opens = False


def write(helper, task, evidence, question="", afresh=False, watch=NOBODY):
    """Let the model write, and check it.

    Arguments:
    helper -- the local model
    task -- what to write
    evidence -- the Sentence objects to write from
    question -- what the person asked, or an empty text for a summary
    afresh -- True for other words than the last time
    watch -- the Watch that follows it

    Returns:
    (points, dropped): a Point for each sentence, and how many were left
    out because the paper does not back them at all.
    """
    paper = " ".join(s.text for s in evidence)
    task = say("prompt.write", text=paper, task=task)
    check = _Check(evidence, question)

    def show(so_far):
        """Pass on the sentences that are complete and backed.

        Arguments:
        so_far -- what the model wrote
        """
        if NONE not in so_far.upper() and check.take(so_far, False):
            watch.told(list(check.points))

    rules = say("prompt.write_rules")
    told = show if watch.told else None
    text = helper.ask(rules, task, afresh, told, watch.stopped)
    if NONE in text.upper():
        return [], 0
    check.take(text, True)
    return check.points, check.dropped


def summarise(helper, found, part, afresh=False, watch=NOBODY):
    """Summarise one side of the paper.

    Arguments:
    helper -- the local model
    found -- the Sentence objects of the paper
    part -- one of PARTS
    afresh -- True for another summary than the last time
    watch -- the Watch that follows it

    Returns:
    (points, dropped), as from write().
    """
    if part not in PARTS:
        raise ValueError(part)
    paper = [s for s in found if s.part]
    # After the best sentences come the others from that side of the paper.
    same = [s for s in paper if s.part == part]
    evidence = _fit(paper, best_of(found, part) + same + paper)
    if not evidence:
        return [], 0
    return write(helper, say(f"prompt.{part}"), evidence, "", afresh, watch)


def answer(helper, found, question, before=(), watch=NOBODY):
    """Answer a question about the paper.

    Arguments:
    helper -- the local model, or None to get the paper's own sentences
    found -- the Sentence objects of the paper
    question -- what the person asked
    before -- (question, answer) pairs from earlier in the conversation
    watch -- the Watch that follows it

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
    paper = [s for s in found if s.part]
    evidence = _fit(paper, [s for _, s in likely(words, paper)])
    points, dropped = write(helper, task, evidence, question, False, watch)
    return points, dropped, near
