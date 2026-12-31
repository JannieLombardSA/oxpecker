"""MODEL: checks on the wording and numbers in a paper.

Every finding quotes the paper, states the rule and gives the innocent
explanations. None of them may set the headline.
"""

import re

from . import stats
from .documents import unreadable_symbols
from .findings import TEXT, WATCH, Finding, Level, Look, found
from .words import raw, say

# Only phrases published in Cabanac, Labbe and Magazinov (2021), Table 1:
# the odd wording as a pattern, and the usual term.
_ODD = r"(?:arbitrary|irregular)"
_PLACE = r"(?:state|province|area|region|settlement)"
TORTURED = [
    (r"profound neural organi[sz]ation", "deep neural network"),
    (r"(?:fake|counterfeit) neural organi[sz]ation", "neural network"),
    (r"(?:enormous|immense|colossal) information", "big data"),
    (r"(?:counterfeit|human-made) consciousness", "artificial intelligence"),
    (r"haze figuring", "cloud or fog computing"),
    (r"mean square (?:mistake|blunder)", "mean square error"),
    (r"mean (?:outright|supreme) (?:mistake|blunder)", "mean absolute error"),
    (r"(?:motion|flag|sign) to (?:clamor|commotion)", "signal to noise"),
    (_ODD + r" (?:backwoods|timberland|lush territory)", "random forest"),
    (r"subterranean insect " + _PLACE, "ant colony"),
    (r"underground creepy crawly " + _PLACE, "ant colony"),
    (r"leftover vitality", "remaining energy"),
    (r"(?:credulous|innocent|gullible) bayes", "na\u00efve Bayes"),
]
# "As an AI language model, I ..."
CHATBOT = (
    r"as an ai language model|regenerate response"
    r"|as of my last knowledge update"
)
# "marginally significant", "a trend towards significance"
NEARLY = (
    r"marginally (?:non-?)?significant"
    r"|approach(?:ed|ing) (?:statistical )?significance"
    r"|trend(?:ed|ing)? towards? (?:statistical )?significance"
    r"|(?:nearly|almost|borderline) significant"
    r"|close to (?:statistical )?significance"
)
# "stepwise multiple regression", "backward elimination"
STEPWISE = (
    r"\bstep-?wise\b[^.]{0,60}?\b(?:regression|selection|model\w*"
    r"|procedure|elimination|AIC)\b"
    r"|\b(?:backward|forward) (?:stepwise |model )?"
    r"(?:selection|elimination)\b"
)
# "relative abundance index", "RAI"
INDEX = r"relative abundance ind(?:ex|ices)|\bRAIs?\b"
# Words that show detection was thought about
DETECT = (
    r"occupancy|detection probabilit|detectability|imperfect detection"
    r"|capture[-\u2013 ]recapture|distance sampling|random encounter"
)
# "95% CI", "standard error", "4.2 +/- 0.3"
UNCERTAIN = (
    r"confidence (?:interval|limit)|credible interval"
    r"|standard (?:error|deviation)|\b9[05] ?% ?C\.?[IL]"
    r"|\bS\.?[ED]\.?\b|\bs\.?[ed]\.?m?\.?\b(?= ?=)|\u00b1"
)
# Ways to correct for many tests
CORRECTED = (
    r"bonferroni|holm|false discovery|benjamini|tukey|sid[a\u00e1]k"
    r"|scheff|dunnett|multiple (?:comparison|testing)"
)
# "n = 1,204" -> 1204
SAMPLE = r"\b[nN]\s*=\s*(\d{1,3}(?:,\d{3})+|\d+)"
# "P = 0.045", "p-value = .03" -> 0.045, .03
EXACT_P = r"\b[Pp](?:[- ]?value)?\s*=\s*(0?\.\d+)"

# These limits are this app's choice, not scientific standards. The findings
# say so.
SMALL_SAMPLE = 10
NEAR_LEAST, NEAR_SHARE = 3, 0.4
MANY_TESTS = 20
# Rules that need the whole paper, and rules that need readable symbols
FULL_ONLY = ("p_bunched", "many_tests", "no_uncertainty")
NUMBERS = (*FULL_ONLY, "small_sample", "p_wrong", "p_one_tailed")


def quote(match, text, pad=60):
    """Return a match with some of the text around it, in quotes.

    Arguments:
    match -- a regular expression match in `text`
    text -- the whole text
    pad -- how many characters to show on each side

    Returns:
    For example "...we used stepwise regression to...".
    """
    a, b = max(0, match.start() - pad), min(len(text), match.end() + pad)
    before, after = "\u2026" if a else "", "\u2026" if b < len(text) else ""
    return f"\u201c{before}{text[a:b].strip()}{after}\u201d"


def quotes(pattern, text, limit=3):
    """Return the first few matches of a pattern, each in its context.

    Arguments:
    pattern -- a regular expression
    text -- the text to search
    limit -- the most matches to return

    Returns:
    A list of quotes, empty if nothing matched.
    """
    hits = list(re.finditer(pattern, text, re.I))[:limit]
    return [quote(m, text) for m in hits]


class Scan:
    """One pass over the text of one paper."""

    def __init__(self, text, full):
        """Prepare the text.

        Arguments:
        text -- the abstract or the text of the PDF
        full -- True if it is the whole paper
        """
        # Join words cut at a line end: "habi-\ntat" -> "habitat"
        joined = re.sub(r"-\n(?=[a-z])", "", text)
        self.text = " ".join(joined.split())
        self.full = full
        self.out = []
        # If symbols such as "=" can't be read, "none were found" would be a
        # false statement, so those checks are skipped.
        self.garbled = unreadable_symbols(self.text) > 3

    def has(self, pattern):
        """Return True if the pattern occurs in the text.

        Arguments:
        pattern -- a regular expression
        """
        # Capitals or not makes no difference
        return re.search(pattern, self.text, re.I) is not None

    def point(self, name, evidence, parts=None):
        """Add something for the person to look at.

        Arguments:
        name -- the entry under "found" in the language file
        evidence -- lines that quote the paper
        parts -- values for the {names} in the words, or None
        """
        source = say("source.text" if self.full else "source.abstract")
        self.out.append(
            found(
                name,
                Level.CAUTION,
                parts,
                kind=TEXT,
                evidence="\n".join(evidence),
                source=source,
            )
        )

    def numbers(self):
        """Recalculate the p-values that can be read."""
        results = stats.check_text(self.text)
        bad = [r for r in results if not r.ok and not r.one_tailed]
        one = [r for r in results if r.one_tailed]
        if bad:
            lines = [
                say(
                    (
                        "found.p_wrong.line_flips"
                        if r.flips
                        else "found.p_wrong.line"
                    ),
                    text=r.text,
                    p=f"{r.computed:.3g}",
                )
                for r in bad
            ]
            self.point("p_wrong", lines, {"bad": len(bad), "n": len(results)})
        if one:
            lines = [
                say("found.p_wrong.line", text=r.text, p=f"{r.computed:.3g}")
                for r in one
            ]
            self.point("p_one_tailed", lines, {"n": len(one)})
        if results and not bad and not one:
            parts = {"n": len(results)}
            self.out.append(found("p_right", Level.PASS, parts, kind=TEXT))
        elif self.full and not results and not self.garbled:
            self.out.append(found("p_unread", Level.UNKNOWN, kind=TEXT))

    def wording(self):
        """Look for odd, chatbot-like or optimistic wording."""
        hits = [
            say("found.tortured.line", quote=quote(m, self.text), usual=usual)
            for pattern, usual in TORTURED
            for m in re.finditer(rf"\b{pattern}\b", self.text, re.I)
        ]
        if hits:
            self.point("tortured", hits[:5])
        for name, pattern in (("chatbot", CHATBOT), ("nearly", NEARLY)):
            hits = quotes(pattern, self.text)
            if hits:
                self.point(name, hits)

    def methods(self):
        """Look for methods with a published caution."""
        hits = quotes(STEPWISE, self.text)
        if hits:
            self.point("stepwise", hits)
        hits = quotes(INDEX, self.text)
        if hits and not self.has(DETECT):
            self.point("index", hits)

    def counts(self):
        """Look at sample sizes and at the p-values as a group."""
        sizes = [
            (int(m.group(1).replace(",", "")), m)
            for m in re.finditer(SAMPLE, self.text)
        ]
        if sizes and max(n for n, _ in sizes) < SMALL_SAMPLE:
            lines = [quote(m, self.text, 40) for _, m in sizes[:3]]
            parts = {"n": max(n for n, _ in sizes), "limit": SMALL_SAMPLE}
            self.point("small_sample", lines, parts)
        if self.full:
            self._p_values()

    def _p_values(self):
        """Look at all exact p-values in a full paper together."""
        exact = [
            (float(m.group(1)), m) for m in re.finditer(EXACT_P, self.text)
        ]
        lines = [quote(m, self.text, 30) for _, m in exact[:3]]
        low = [p for p, _ in exact if p <= 0.05]
        near = [m for p, m in exact if 0.04 <= p <= 0.05]
        if len(near) >= NEAR_LEAST and len(near) / len(low) >= NEAR_SHARE:
            shown = [quote(m, self.text, 30) for m in near[:4]]
            self.point("p_bunched", shown, {"n": len(near), "of": len(low)})
        if len(exact) > MANY_TESTS and not self.has(CORRECTED):
            self.point("many_tests", lines, {"n": len(exact)})
        if exact and not self.has(UNCERTAIN):
            self.point("no_uncertainty", lines[:2])

    def watched(self, watch):
        """Look for the terms on the person's own list.

        Arguments:
        watch -- (term, reason) pairs
        """
        for term, why in watch:
            # The term as a whole word, not inside another word
            hits = quotes(rf"(?<!\w){re.escape(term)}(?!\w)", self.text)
            if term and hits:
                self.out.append(
                    Finding(
                        Level.CAUTION,
                        say("found.watched.title", term=term),
                        why,
                        kind=WATCH,
                        evidence="\n".join(hits),
                        source=say("source.mine"),
                    )
                )


def _read(run, watch):
    """Return a finding that says what was looked for in the text.

    Arguments:
    run -- the Scan, after every rule
    watch -- the person's own (term, reason) pairs

    Returns:
    A finding, with every rule and what came of it.
    """
    hits = {f.name for f in run.out}
    lines = []
    for name, words in raw("look.rules").items():
        if name in FULL_ONLY and not run.full:
            state = "needs_pdf"
        elif name in NUMBERS and run.garbled:
            state = "unreadable"
        else:
            state = "seen" if name in hits else "not_seen"
        lines.append((words, say(f"look.{state}")))
    for term, _ in watch:
        mine = say("found.watched.title", term=term)
        seen = any(f.title == mine for f in run.out)
        lines.append((mine, say("look.seen" if seen else "look.not_seen")))
    where = say("source.text" if run.full else "source.abstract")
    n = len(run.text.split())
    looks = [Look(where, "", "", [(say("look.words"), str(n)), *lines])]
    return found("read", Level.PASS, {"n": len(lines)}, kind=TEXT, looks=looks)


def scan(text, full, watch=()):
    """Run every text check.

    Arguments:
    text -- the abstract or the text of the PDF
    full -- True if it is the whole paper
    watch -- the person's own (term, reason) pairs

    Returns:
    A list of findings.
    """
    run = Scan(text, full)
    if run.garbled:
        run.out.append(found("garbled", Level.UNKNOWN, kind=TEXT))
    run.numbers()
    run.wording()
    run.methods()
    if not run.garbled:
        run.counts()
    run.watched(watch)
    return [*run.out, _read(run, watch)]
