"""MODEL: what a check can find, and how findings add up to a headline.

The rule of the whole app: only RECORD findings, which a named outside
source states, may set the headline. TEXT findings are things to look at,
shown with the paper's own words. WATCH findings come from the person's own
list and never enter the evidence report.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import IntEnum
from typing import Any

from .words import count, raw, say

RECORD, TEXT, WATCH = "record", "text", "watch"


class Level(IntEnum):
    """How much a finding matters, from nothing to stop."""

    PASS = 0
    NOTE = 1
    UNKNOWN = 2  # a check that could not be done
    CAUTION = 3
    SERIOUS = 4
    STOP = 5


@dataclass
class Look:
    """One place where the app looked, and what it answered there."""

    service: str  # for example "Crossref"
    address: str = ""  # what was asked, so that anyone can repeat it
    when: str = ""
    answer: list[tuple[str, str]] = field(
        default_factory=list
    )  # (what, what it says) pairs


@dataclass
class Finding:
    """One thing a check found, with everything needed to verify it."""

    level: Level
    title: str
    detail: str = ""
    link: str = ""
    kind: str = RECORD
    evidence: str = ""  # the paper's exact words, or the listed items
    source: str = ""  # who says so
    basis: str = ""  # published reference for the rule
    fair: str = ""  # innocent explanations and limits
    essential: bool = False  # if UNKNOWN, the headline may not be clean
    looks: list[Look] = field(default_factory=list)  # each Look behind it
    name: str = ""  # its entry in the language file

    @property
    def label(self) -> str:
        """Return the short word shown on the finding's tag."""
        if self.level == Level.PASS:
            return say("label.clear")
        if self.level == Level.UNKNOWN:
            return say("label.unknown")
        if self.kind == WATCH:
            return say("label.mine")
        if self.level == Level.NOTE:
            return say("label.note")
        return say("label.record" if self.kind == RECORD else "label.check")


def found(
    name: str, level: Level, parts: dict[str, Any] | None = None, **more: Any
) -> Finding:
    """Make a finding whose words come from the language file.

    Arguments:
    name -- the entry under "found" in the language file
    level -- a Level
    parts -- values for the {names} in the words, or None
    more -- other Finding fields, such as link, evidence or source

    Returns:
    A Finding. Title, detail, fair and basis are filled from the file unless
    given in `more`.
    """
    entry = raw(f"found.{name}", {})
    texts = {
        k: say(f"found.{name}.{k}", **(parts or {}))
        for k in ("title", "detail", "fair", "basis")
        if k in entry
    }
    return Finding(level, **{**texts, "name": name, **more})


@dataclass
class Report:
    """The result of checking one paper."""

    doi: str = ""
    title: str = ""
    authors: str = ""
    year: str = ""
    journal: str = ""
    checked: str = ""
    text_scope: str = "nothing"  # "nothing", "abstract" or "full text"
    requests: list[str] = field(default_factory=list)  # addresses asked
    findings: list[Finding] = field(default_factory=list)

    def _top(self) -> Finding | None:
        """Return the most serious finding on record, or None."""
        real = [
            f
            for f in self.findings
            if f.kind == RECORD and f.level >= Level.CAUTION
        ]
        return max(real, key=lambda f: f.level) if real else None

    @property
    def level(self) -> Level:
        """Return the Level of the headline."""
        top = self._top()
        if top:
            return top.level
        if any(
            f.level == Level.UNKNOWN and f.essential for f in self.findings
        ):
            return Level.UNKNOWN
        return Level.PASS

    @property
    def verdict(self) -> str:
        """Return the headline: what is on record about the paper."""
        top = self._top()
        if top:
            return top.title
        unknown = self.level == Level.UNKNOWN
        return say("verdict.unknown" if unknown else "verdict.clean")

    @property
    def points(self) -> list[Finding]:
        """Return the findings in the text that a person should look at."""
        return [
            f
            for f in self.findings
            if f.kind == TEXT and f.level == Level.CAUTION
        ]

    @property
    def explanation(self) -> str:
        """Return one or two sentences that explain the headline."""
        key = {Level.UNKNOWN: "why_unknown", Level.PASS: "why_clean"}
        text = say("verdict." + key.get(self.level, "why_record"))
        if self.points:
            text += " " + count("verdict.points", len(self.points))
        return text
