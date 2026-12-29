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
    r"|indicat\w+|therefore|should|management|we propose|highlight\w*"
    r"|arguabl[ey]|may (?:be|offer|lead)|realistic\w*|vulnerable"
    r"|(?:dis)?advantage\w*|limitation\w*|future research)\b",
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
_SHORT = re.compile(r"\b[A-Z]{2,}\d*(?=s?\b)")  # "VBT", also in "VBTs"
_NUMBER = re.compile(r"\d+(?:[.,]\d+)*")  # "14", "2.25", "1,204"
# Words too common to show that two texts are about the same thing
_COMMON = set(
    "that this with from were have been which their there these those than "
    "then they also when where while into such between both more most other "
    "each during using used study paper authors found results showed".split()
)
# What a question asks for, and the part of the paper that answers it
_ASKS = {
    "found": r"\b(?:f(?:i|ou)nd\w*|result\w*|differ\w*|show\w*|effect\w*"
    r"|better|worse|more|less|best)\b",
    "said": r"\b(?:use|using|should|can|recommend\w*|conclu\w*|mean\w*"
    r"|better|best|worth|trust|limit\w*|weak\w*|why|so what)\b",
    "did": r"\b(?:how|where|when|method\w*|many|measure\w*|sampl\w*"
    r"|site\w*|stud\w+)\b",
    "about": r"\b(?:about|aim\w*|purpose|topic|question)\b",
}
# Parts after the paper itself: "Data availability \u2015 Supporting data can"
_AFTER = re.compile(
    r"(?:Acknowledge?ments?|Data availability|Competing interests"
    r"|Conflicts? of interest|Author contributions|Funding)\b"
)
# "p < 0.001", "AIC = 1 889": the results have started
_STATISTIC = re.compile(r"\b[pP]\s*[<=>]\s*0?\.\d|\bAIC\w*\s*=|\bF\(\d")
READ_LETTERS = 28000  # what the model reads for a question; most papers fit
READ_MOST = 40  # sentences given to the model for each part
START = 30  # how much of a paper counts as its start, in per cent
# Plain wording shares fewer words with the paper than a copy does. Below
# this share the point is most likely about something else.
SHARED = 0.25
_SPELT = (
    "zero one two three four five six seven eight nine ten eleven twelve"
).split()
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
# Other ways to say that there was no difference
_SAME = re.compile(
    r"\b(?:same|similar\w*|equal\w*|alike|comparable|agreed?)\b", re.I
)


@dataclass
class Sentence:
    """One sentence of the paper."""

    number: int  # counted from 1 through the whole paper
    page: int  # page of the PDF, from 1
    part: str  # one of PARTS, or empty for what follows the paper
    text: str


@dataclass
class Point:
    """One sentence of an answer, with the sentences that back it."""

    text: str
    sources: list = field(default_factory=list)  # Sentence objects
    opens: bool = False  # True if a new paragraph starts here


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
    return _divided(out)


def _divided(found):
    """Give sentences their part if the paper has no headings for it.

    Arguments:
    found -- all Sentence objects

    Returns:
    The same list. Short papers often run on without headings. Then the
    place in the paper is the best guide: it opens with what it is about,
    the first statistics open the results, and the end says what they mean.
    What follows the paper, such as the thanks, belongs to no part.
    """
    last = len(found)
    for i, s in enumerate(found):
        if i > last * 0.7 and _AFTER.match(s.text):
            for after in found[i:]:
                after.part = ""
            last = i
            break
    paper = found[:last]
    if last < 20 or {s.part for s in paper} != {"about"}:
        return found
    opened = next(
        (
            i
            for i, s in enumerate(paper)
            if i > last * 0.3 and _STATISTIC.search(s.text)
        ),
        last // 2,
    )
    closing = max(opened + 1, round(last * 0.76))
    for i, s in enumerate(paper):
        if i >= closing:
            s.part = "said"
        elif i >= opened:
            s.part = "found"
        elif i >= last * 0.2:
            s.part = "did"
    return found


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
        if not s.part:
            continue
        if part == "found" and (_AIM.search(s.text) or _OTHERS.search(s.text)):
            continue
        cues = len({m.lower() for m in cue.findall(s.text)})
        points = 3 * (s.part == part) + 2 * min(cues, 3)
        if part == "found":
            points += bool(_NUMBER.search(s.text))
            # The same finding often stands elsewhere without its statistics.
            points -= 5 * bool(_STATISTIC.search(s.text))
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
    A set, so that "browsing" and "browsed" are the same word. Short names
    in capitals, such as "VBT", are telling words too.
    """
    words = _WORD.findall(text.lower())
    return {w[:5] for w in words if w not in _COMMON} | set(
        _SHORT.findall(text)
    )


def _numbers(text):
    """Return the numbers in a text, written the same way.

    Arguments:
    text -- any text

    Returns:
    A set of texts. "1,204" and "1204" are the same number, and so are
    "0,1" and "0.1", which older papers from South Africa use.
    """
    # A comma before exactly three digits only makes a number easier to read.
    text = re.sub(r"(?<=[1-9])(\d*),(?=\d{3}(?!\d))", r"\1", text)
    found = _NUMBER.findall(text)
    return {n.replace(",", ".").rstrip(".") for n in found}


def _numbers_given(text):
    """Return every number that sentences of the paper back.

    Arguments:
    text -- the sentences

    Returns:
    A set as from _numbers(). It has "1350" for "1 350" and "5" for "five".
    """
    # "1 350 mm" -> "1350 mm"
    joined = re.sub(
        r"(?<!\d)(\d{1,3})[ \u00a0\u2009](?=\d{3}(?!\d))", r"\1", text
    )
    words = text.lower().split()
    spelt = {str(n) for n, w in enumerate(_SPELT) if w in words}
    return _numbers(text) | _numbers(joined) | spelt


def _swapped(text, backing):
    """Tell whether a comparison is written the other way round.

    Arguments:
    text -- "The FBT gave higher values than the VBT"
    backing -- "The VBT gave lower values than the FBT"

    Returns:
    True if what comes first in one comes last in the other. Then "higher"
    and "lower" mean the same.
    """
    mine, _, other = text.partition(" than ")
    first, _, second = backing.partition(" than ")
    if not other or not second:
        return False
    mine, first, second = _content(mine), _content(first), _content(second)
    return len(mine & (second - first)) > len(mine & (first - second))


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
    if _swapped(text, backing):
        was_up, was_down = was_down, was_up
    if up and not down and was_down and not was_up:
        return True
    if down and not up and was_up and not was_down:
        return True
    if not _NO_EFFECT.search(backing):
        return False
    return not _NOT.search(text) and not _SAME.search(text)


def _backs(text, sources, shared=SHARED):
    """Return True if sentences of the paper back what the model wrote.

    Arguments:
    text -- what the model wrote
    sources -- Sentence objects
    shared -- the part of its words that must be in them

    False for a number that is not in them, too few shared words, no telling
    words at all, or the opposite of what they say.
    """
    if not sources:
        return False
    backing = " ".join(s.text for s in sources)
    if not _numbers(text) <= _numbers_given(backing):
        return False
    words = _content(text)
    if not words:
        return False  # it says nothing
    if len(words & _content(backing)) < shared * len(words):
        return False
    return not _turned_round(text, backing)


def check_point(text, numbers, found):
    """Check whether the paper backs a sentence the model wrote.

    Arguments:
    text -- the sentence
    numbers -- the numbers of the sentences the model says it used
    found -- the Sentence objects of the paper

    Returns:
    A Point, or None if the paper does not back it. A model often names the
    sentence next to the right one, so the closest ones are tried too.
    """
    by_number = {s.number: s for s in found}
    text = " ".join(text.split())
    named = [by_number[n] for n in dict.fromkeys(numbers) if n in by_number]
    if not text or not named:
        return None
    if _backs(text, named):
        return Point(text, named)
    if _turned_round(text, " ".join(s.text for s in named)):
        return None  # it says the opposite, so no other sentence will do
    near = closest(text, found, 4)
    for sources in [[s] for s in near] + [near]:
        if _backs(text, sources, 2 * SHARED):
            return Point(text, sources)
    return None


# "The authors say that ..." is no way to talk. What follows can stand alone.
_SAID = re.compile(
    r"^(?:the|these) (?:authors?|researchers?|writers?|paper|study|results?)"
    r"(?: also| then)? (?:say|state|report|find|found|show|note|explain"
    r"|mention|conclude|describe)(?:s|d|ed)? that\s+"
    r"|^according to the (?:authors?|researchers?|paper|study),?\s+",
    re.I,
)
# "Yes, transect length is 30D" does not answer "How do you calculate it?"
_OPEN = re.compile(r"^\W*(?:how|what|why|where|when|which|who)\b", re.I)
_YES = re.compile(r"^(?:yes|no)[,.:;]\s+", re.I)


def direct(text, question=""):
    """Take away words that only stand in the way.

    Arguments:
    text -- a sentence of the model
    question -- what the person asked, if anything

    Returns:
    The sentence. "The authors suggest" stays, because without it a
    suggestion would look like a fact.
    """
    short = _SAID.sub("", text)
    if _OPEN.search(question):
        short = _YES.sub("", short)
    return short[:1].upper() + short[1:]


# What the model must answer with: paragraphs of sentences, and for each
# sentence the numbers of the sentences in the paper that it comes from
_SENTENCES = {
    "type": "array",
    "items": {
        "type": "object",
        "properties": {
            "text": {"type": "string"},
            "from": {"type": "array", "items": {"type": "integer"}},
        },
        "required": ["text", "from"],
    },
}
_SHAPE = {
    "type": "object",
    "properties": {"paragraphs": {"type": "array", "items": _SENTENCES}},
    "required": ["paragraphs"],
}


def _ask(helper, task, chosen, found, question=""):
    """Put one task to the model and check every point it returns.

    Arguments:
    helper -- the local model (see assistant.Helper)
    task -- what to do, in words
    chosen -- the sentences to work from
    found -- all sentences of the paper
    question -- what the person asked, or an empty text for a summary

    Returns:
    (points, dropped): the points that passed, and how many did not.
    """
    listed = "\n".join(f"[{s.number}] {s.text}" for s in chosen)
    kind = "prompt.answer_rules" if question else "prompt.rules"
    rules = f"{say(kind)} {say('prompt.style')}"
    answer = helper.ask(rules, f"{task}\n\n{listed}", _SHAPE)
    try:
        raw = [p for p in json.loads(answer)["paragraphs"] if p]
        asked = [
            (i, s["text"], s["from"]) for i, p in enumerate(raw) for s in p
        ]
    except (ValueError, KeyError, TypeError):
        return [], 1  # not in the asked form, so nothing can be checked
    points, last, seen = [], None, set()
    for i, text, numbers in asked:
        point = check_point(direct(text, question), numbers, found)
        if point and point.text not in seen:
            seen.add(point.text)  # a small model can repeat itself
            point.opens, last = i != last, i
            points.append(point)
    return points, len(asked) - len(points)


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


def _match(question, found):
    """Work out how well each sentence fits a question.

    Arguments:
    question -- what the person asked
    found -- the Sentence objects of the paper

    Returns:
    For each sentence, a number. Rare words count more than common ones.
    """
    texts = [_content(s.text) for s in found]
    seen = Counter(w for t in texts for w in t)
    # "vbt" is how people type "VBT".
    typed = {w.upper() for w in re.findall(r"\w+", question)}  # any word
    asked = _content(question) | (typed & {w for w in seen if w.isupper()})
    return [
        sum(log(1 + len(found) / seen[w]) for w in asked & words)
        for words in texts
    ]


def closest(question, found, most=14):
    """Find the sentences that share the most words with a text.

    Arguments:
    question -- the text
    found -- the Sentence objects of the paper
    most -- how many to return

    Returns:
    A list of Sentence objects in reading order.
    """
    ranked = [(m, s) for m, s in zip(_match(question, found), found) if m]
    ranked.sort(key=lambda r: (-r[0], r[1].number))
    return sorted((s for _, s in ranked[:most]), key=lambda s: s.number)


def _wanted(question):
    """Work out which parts of a paper a question is about.

    Arguments:
    question -- what the person asked

    Returns:
    A list of names from PARTS. "Can I use it?" is about "said".
    """
    # Each pattern in _ASKS is a list of whole words.
    return [
        part
        for part, words in _ASKS.items()
        if re.search(words, question, re.I)
    ]


def likely(question, found):
    """Put the sentences in order of how likely they answer a question.

    Arguments:
    question -- what the person asked
    found -- the Sentence objects of the paper

    Returns:
    A list of (points, Sentence), best first. "What did they find?" shares
    no word with the results, so what is asked for counts too.
    """
    wanted, ranked = _wanted(question), []
    for match, s in zip(_match(question, found), found):
        points = match - 2 * bool(_STATISTIC.search(s.text))
        for part in wanted:
            cues = {m.lower() for m in re.findall(_CUES[part], s.text, re.I)}
            if s.part and cues:
                points += min(len(cues), 3) + 2 * (s.part == part)
        ranked.append((points, s))
    ranked.sort(key=lambda r: (-r[0], r[1].number))
    return ranked


def answer(helper, found, question, before=()):
    """Answer a question about the paper.

    Arguments:
    helper -- the local model, or None to get the paper's own sentences
    found -- the Sentence objects of the paper
    question -- what the person asked
    before -- (question, answer) pairs from earlier in the conversation

    Returns:
    (points, dropped, near): the first two as in _ask(), and the paper's own
    sentences that come closest, also as points. Those are for when there is
    no model, or when it gives no answer that the paper backs.
    """
    words = question
    if before and len(_content(question)) < 3:
        words = f"{before[-1][0]} {question}"  # "And why is that?"
    ranked = likely(words, found)
    fits = [s for points, s in ranked if points > 0]
    # The best of all, and the best of each part that is asked for
    best = fits[:3]
    for part in _wanted(words):
        best += [s for s in fits if s.part == part and s not in best][:2]
    best.sort(key=lambda s: s.number)
    near = [Point(s.text, [s]) for s in best]
    if helper is None:
        return [], 0, near
    # The model gets the whole paper, or as much of the best as fits.
    chosen, room = [], READ_LETTERS
    for _, s in ranked:
        room -= len(s.text)
        if room < 0:
            break
        chosen.append(s)
    chosen.sort(key=lambda s: s.number)
    earlier = "".join(
        say("prompt.earlier", question=q, answer=a) for q, a in before[-2:]
    )
    task = earlier + say("prompt.question", question=question)
    points, dropped = _ask(helper, task, chosen, found, question)
    return points, dropped, near
