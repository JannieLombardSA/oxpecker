"""MODEL: read and write the search strings of Scopus, Web of Science etc.

A search string such as

    TITLE-ABS-KEY(("black rhino*" OR "Diceros bicornis") AND (diet OR browse))

becomes groups of names, as in topic.py: a paper needs every group, by any of
its names. What this app can't do, such as leaving words out, is never
dropped in silence: a note says so.
"""

import re
from dataclasses import dataclass, field

from . import topic
from .words import say

MOST = 40  # groups; a search string with more was not meant like this

# Fields to search in: "TITLE-ABS-KEY(", "TS=", "TI=("
_FIELD = re.compile(
    r"\b(?:TITLE-ABS-KEY(?:-AUTH)?|TITLE-ABS|TITLE|ABS|KEY|AUTHKEY)\s*(?=\()"
    r"|\b(?:TS|TI|AB|AK|KP|KW|ALL|TX|SU)\s*=",
    re.I,
)
# Fields of PubMed, behind the word: "rhino[tiab]"
_TAG = re.compile(r"\[[^\]]*\]")
# Limits: 'LIMIT-TO(LANGUAGE,"English")', "DOCTYPE(ar)", "PUBYEAR > 1999"
_LIMIT = re.compile(
    r"\b(?:AND|OR)?\s*\(?\s*(?:LIMIT-TO|EXCLUDE|DOCTYPE|LANGUAGE|SUBJAREA"
    r"|SRCTYPE)\s*\([^)]*\)\s*\)?",
    re.I,
)
_YEAR = re.compile(
    r"\b(?:AND\s+)?(?:PUBYEAR\s*(?P<sign>>|AFT|=|<|BEF)\s*(?P<year>\d{4})"
    r"|PY\s*=\s*\(?\s*(?P<from>\d{4})(?:\s*-\s*\d{4})?\s*\)?)",
    re.I,
)
# Words that must stand near each other: "W/3", "NEAR/5", "PRE/2", "ADJ3"
_NEAR = re.compile(r"^(?:W|PRE|NEAR|ONEAR|N|ADJ)/?\d+$|^NEAR$", re.I)
# A bracket, a text in quotes or braces, or a word
_PART = re.compile(r'[()]|"[^"]*"|\{[^}]*\}|[^\s()"{}]+')


@dataclass
class Reading:
    """What a search string means to this app."""

    subjects: list
    year: int = 0  # the first year, or 0
    notes: list = field(default_factory=list)  # what is different here


class _Parser:
    """Works out the brackets, AND and OR."""

    def __init__(self, text):
        """Divide the text in parts.

        Arguments:
        text -- the search string, without fields and limits
        """
        self.parts, self.at = _PART.findall(text), 0
        self.notes = []

    def _next(self):
        """Return the part that comes now, or an empty text."""
        return self.parts[self.at] if self.at < len(self.parts) else ""

    def _note(self, name, **more):
        """Remember something the person has to know, once.

        Arguments:
        name -- its entry in the language file
        more -- what to fill in
        """
        text = say(f"string.{name}", **more)
        if text not in self.notes:
            self.notes.append(text)

    def whole(self):
        """Read everything.

        Returns:
        Groups of names, all of which are needed.
        """
        groups = self._either()
        if self._next():
            raise ValueError(say("string.brackets"))
        return groups

    def _either(self):
        """Read parts with OR between them.

        Returns:
        Groups of names. "a AND b, OR c" is the same as "a or c" AND
        "b or c".
        """
        found, mixed = [self._all()], False
        while self._next().upper() == "OR":
            mixed = mixed or self.mixed
            self.at += 1
            found.append(self._all())
        mixed = len(found) > 1 and (mixed or self.mixed)
        self.mixed = False
        if mixed:
            self._note("mixed")
        out = found[0]
        for more in found[1:]:
            if not out or not more:
                out = out or more  # one side had only words to leave out
                continue
            out = [list(dict.fromkeys(a + b)) for a in out for b in more]
            if len(out) > MOST:
                raise ValueError(say("string.too_many"))
        return out

    mixed = False  # True if AND and OR stood together without brackets

    def _all(self):
        """Read parts with AND between them.

        Returns:
        Groups of names.
        """
        out, n = self._one(), 1
        while True:
            word = self._next().upper()
            if word == "NOT" or (
                word == "AND" and self._after().upper() == "NOT"
            ):
                self.at += 1 if word == "NOT" else 2
                left = self._one()
                names = ", ".join(x for g in left for x in g)
                self._note("not", words=names)
                continue
            if word == "AND":
                self.at += 1
            elif _NEAR.match(word):
                self.at += 1
                self._note("near")
            else:
                break
            out, n = out + self._one(), n + 1
        self.mixed = n > 1
        return out

    def _after(self):
        """Return the part after the one that comes now."""
        i = self.at + 1
        return self.parts[i] if i < len(self.parts) else ""

    def _one(self):
        """Read a term, or what is between brackets.

        Returns:
        Groups of names.
        """
        part = self._next()
        if part == "(":
            self.at += 1
            groups = self._either()
            if self._next() != ")":
                raise ValueError(say("string.brackets"))
            self.at += 1
            return groups
        words = []
        while self._is_term():
            words.append(self._next())
            self.at += 1
            if words[-1][0] in '"{':
                break
        if not words:
            raise ValueError(say("string.brackets"))
        if len(words) > 1:
            self._note("together", words=" ".join(words))
        name = self._plain(" ".join(words))
        return [[name]] if name else []

    def _is_term(self):
        """Return True if a term comes now, and not a sign or AND."""
        part = self._next()
        return bool(part) and not (
            part in "()"
            or part.upper() in ("AND", "OR", "NOT")
            or _NEAR.match(part)
        )

    def _plain(self, term):
        """Take the signs of the database out of a term.

        Arguments:
        term -- for example '"black rhino*"'

        Returns:
        The bare words.
        """
        term = term.strip('"{}')
        # A sign at the end of a word: this app finds other endings itself.
        # "browse*" -> "browse"
        bare = re.sub(r"[*?$#]+(?=\s|$)", "", term)
        if re.search(r"[*?$#]", bare):  # "behavio?r", "*glycaemia"
            self._note("inside", word=term)
            bare = re.sub(r"[*?$#]", "", bare)
        return " ".join(re.sub(r"[;,|:]", " ", bare).split())


def read(text):
    """Read a search string.

    Arguments:
    text -- as copied from Scopus, Web of Science, PubMed and others

    Returns:
    A Reading.
    """
    text = re.sub("[\u201c\u201d\u201e\u00ab\u00bb]", '"', text)  # “ and ”
    year, notes = 0, []
    found = _YEAR.search(text)
    if found:
        if found["from"]:
            year = int(found["from"])
        elif found["sign"].upper() in (">", "AFT"):
            year = int(found["year"]) + 1
        elif found["sign"] == "=":
            year = int(found["year"])
        text = _YEAR.sub(" ", text)
    if _LIMIT.search(text):
        notes.append(say("string.limits"))
        text = _LIMIT.sub(" ", text)
    parser = _Parser(_TAG.sub(" ", _FIELD.sub(" ", text)))
    if not parser.parts:
        raise ValueError(say("string.empty"))
    groups = [g for g in parser.whole() if g]
    if not groups:
        raise ValueError(say("string.empty"))
    # The same group twice changes nothing.
    subjects = [g for i, g in enumerate(groups) if g not in groups[:i]]
    return Reading(subjects, year, notes + parser.notes)


def write(must, side, database=""):
    """Write search words as a search string.

    Arguments:
    must, side -- the search words, as in topic.to_text()
    database -- "scopus", "wos", or an empty text for any other

    Returns:
    The search string, or an empty text if there are no words.
    """
    subjects, aspects = topic.from_text(must, side)
    text = topic.query(subjects, aspects) if subjects or aspects else ""
    if text and database == "scopus":
        return f"TITLE-ABS-KEY({text})"
    return f"TS=({text})" if text and database == "wos" else text
