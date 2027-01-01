"""MODEL: tells a person how good an answer in the Academy is.

A model that fits on an ordinary computer is too friendly if it is asked
"is this good?". So it is only asked, for each point that a good answer has,
whether that point is there. The app works out from this how it went. The
limits between the three results are a choice made for this app, and are no
mark for a university.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from typing import Any

from .words import say

YES, PARTLY, NO, UNSURE = "yes", "partly", "no", "unsure"
GOOD, NEAR, BACK = "good", "near", "back"  # on track, nearly, read it again
WORTH = {YES: 1.0, PARTLY: 0.5, NO: 0.0}
ON_TRACK, HALF = 0.8, 0.5  # from this share it is GOOD, or NEAR
FEW_WORDS = 4  # with fewer words there is nothing to judge
SAME = 0.85  # an answer this much like the sample was copied
LONGEST = 3000  # letters of an answer that the model reads
# '2. YES - "the veld is bare", it says so' -> "2" and the rest
_LINE = re.compile(r"^[\s*#-]*(\d{1,2})[.):\s*]+(.*)$", re.M)
# The judgement itself: in capitals anywhere, or as the first word
_SAID = re.compile(r"\b(YES|PARTLY|PARTIALLY|NO)\b")
_FIRST = re.compile(r"\W*\b(yes|partly|partially|no|not)\b", re.I)
# "bare veld", between straight or curly quotation marks
_QUOTED = re.compile(r"[\"\u201c]([^\"\u201c\u201d]{3,}?)[\"\u201d]")
_TRIM = " *_:.,;>\u2013\u2014-"  # what can stand around a judgement
_NEXT = re.compile(r"^\W*next\b[\s*_:.\u2013\u2014-]*(.+)$", re.I | re.M)


@dataclass
class Feedback:
    """How good an answer is, and why."""

    states: list[str]  # YES, PARTLY, NO or UNSURE for every point
    whys: list[str] = field(default_factory=list)  # one sentence for each
    advice: str = ""  # the first thing to improve
    by: str = ""  # the name of the model, or empty if the person judged

    @property
    def verdict(self) -> str:
        """Return GOOD, NEAR or BACK, or an empty text if it is unclear."""
        known = [WORTH[s] for s in self.states if s != UNSURE]
        if len(known) * 2 <= len(self.states):
            return ""  # the model said too little to be fair
        return level(sum(known), len(known))

    @property
    def unjudged(self) -> int:
        """Return how many points the model could not judge."""
        return self.states.count(UNSURE)


def level(right: float, of: int) -> str:
    """Return how good a result is.

    Arguments:
    right -- how much was right
    of -- how much there was

    Returns:
    GOOD, NEAR or BACK.
    """
    share = right / of if of else 0
    return GOOD if share >= ON_TRACK else NEAR if share >= HALF else BACK


def _alike(one: str, other: str) -> float:
    """Return how much two texts are the same, from 0 to 1.

    Arguments:
    one, other -- the texts
    """
    one, other = (" ".join(t.lower().split()) for t in (one, other))
    return SequenceMatcher(None, one, other, autojunk=False).ratio()


def cannot_judge(answer: str, ask: str, sample: str) -> str:
    """Say why an answer can't be judged. No model is needed for this.

    Arguments:
    answer -- what the person wrote
    ask -- what was asked
    sample -- the answer that the app shows as an example

    Returns:
    "short", "asked" or "copied", or an empty text if it can be judged.
    """
    if len(answer.split()) < FEW_WORDS:
        return "short"
    if _alike(answer, ask) > SAME:
        return "asked"
    return "copied" if _alike(answer, sample) > SAME else ""


def read(text: str, points: int) -> Feedback:
    """Read what the model said about every point.

    Arguments:
    text -- the answer of the model
    points -- how many points there are

    Returns:
    A Feedback. A point that the model left out is UNSURE.
    """
    states, whys = [UNSURE] * points, [""] * points
    for number, line in _LINE.findall(text):
        i = int(number) - 1
        # A "no" in the words of the person is not the judgement.
        bare = _QUOTED.sub(lambda q: " " * len(q[0]), line)
        said = _SAID.search(bare) or _FIRST.match(bare)
        if not said or not 0 <= i < points or states[i] != UNSURE:
            continue
        low = said[1].lower()
        part = PARTLY if low.startswith("part") else NO
        states[i] = YES if low == "yes" else part
        quoted = [q[0] for q in _QUOTED.finditer(line[: said.start()])]
        reason = line[said.end() :].lstrip(_TRIM).rstrip(" *_")
        whys[i] = " ".join([*quoted, reason]).strip()
    advice = _NEXT.search(text)
    return Feedback(states, whys, advice[1].strip(" *_") if advice else "")


def _bare(text: str) -> str:
    """Return the letters of a text, to compare two texts.

    Arguments:
    text -- the text
    """
    return "".join(c for c in text.lower() if c.isalnum())


def _backed(result: Feedback, answer: str) -> Feedback:
    """Do not trust praise for words that the person never wrote.

    Arguments:
    result -- the Feedback, as the model gave it
    answer -- what the person wrote

    Returns:
    The Feedback. A point that the model found in words that are not in the
    answer is UNSURE.
    """
    text = _bare(answer)
    for i, why in enumerate(result.whys):
        quoted = [_bare(q) for q in _QUOTED.findall(why)]
        quoted = [q for q in quoted if q]
        if (
            result.states[i] in (YES, PARTLY)
            and quoted
            and not any(q in text for q in quoted)
        ):
            result.states[i], result.whys[i] = UNSURE, ""
    return result


def _ask(
    helper: Any,
    ask: str,
    points: list[str],
    answer: str,
    told: Callable[[Feedback], object] | None = None,
    stopped: Callable[[], bool] | None = None,
) -> Feedback:
    """Ask the model which points are in an answer.

    Arguments:
    helper -- the local model
    ask -- what was asked
    points -- what a good answer has, as questions
    answer -- what the person wrote
    told -- called with the Feedback so far, or None
    stopped -- tells whether the person wants to stop, or None

    Returns:
    A Feedback.
    """
    listed = "\n".join(f"{i}. {p}" for i, p in enumerate(points, 1))
    task = say(
        "prompt.judge",
        ask=ask,
        points=listed,
        n=len(points),
        answer=answer[:LONGEST],
    )

    def show(so_far: str) -> None:
        """Pass on the points of which the line is complete.

        Arguments:
        so_far -- what the model wrote
        """
        whole = so_far.rpartition("\n")[0]
        if whole and told:
            told(_backed(read(whole, len(points)), answer))

    rules = say("prompt.judge_rules")
    said = helper.ask(rules, task, False, show if told else None, stopped)
    return _backed(read(said, len(points)), answer)


def judge(
    helper: Any,
    about: tuple[str, str, list[str], str],
    told: Callable[[Feedback], object] | None = None,
    stopped: Callable[[], bool] | None = None,
) -> Feedback:
    """Let the model judge an answer.

    Arguments:
    helper -- the local model
    about -- (what was asked, a good answer, what a good answer has as
        questions, what the person wrote). The model does not see the good
        answer, or it finds in the person's text what only stands there.
    told -- called with the Feedback so far, or None
    stopped -- tells whether the person wants to stop, or None

    Returns:
    A Feedback.
    """
    ask, _sample, points, answer = about
    out = _ask(helper, ask, points, answer, told, stopped)
    # A point that was not judged is asked once more, now without the rest.
    left = [i for i, state in enumerate(out.states) if state == UNSURE]
    if left and len(left) < len(points) and not (stopped and stopped()):
        again = _ask(
            helper, ask, [points[i] for i in left], answer, None, stopped
        )
        for i, state, why in zip(left, again.states, again.whys):
            out.states[i], out.whys[i] = state, why
    out.by = helper.name
    return out
