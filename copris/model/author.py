"""MODEL: find the name of an author in what the person typed.

"R.H. Westfall Plant number scale" asks for papers by Westfall on the plant
number scale. The name is not part of the topic.
"""

import re
from dataclasses import dataclass

_BEFORE = {"van", "von", "de", "der", "den", "du", "la", "le", "ter", "ten"}
# "R.", "R.H.", "R. H." or "J-P."
_DOTTED = r"(?:[A-Za-z]\.[\s-]?){1,4}"
# "Westfall", "O'Brien", "Smith-Jones"
_WORD = r"[^\W\d_]{2,}(?:['\u2019-][^\W\d_]+)*"
# "van der Waal"
_SURNAME = rf"(?:(?:{'|'.join(sorted(_BEFORE))})\s+)*{_WORD}"
_FIRST = re.compile(rf"(?<!\w)({_DOTTED})\s*({_SURNAME})", re.I)
_LAST = re.compile(rf"(?<!\w)({_SURNAME}),\s*({_DOTTED})(?!\w)", re.I)
# "RH Westfall": capitals without dots, and a name with a capital
_BARE = re.compile(r"(?<!\w)([A-Z]{1,3})\s+([A-Z][a-z]\w+)")
_YEAR = re.compile(r"(?<!\d)(?:18|19|20)\d\d(?!\d)")  # "1988"


@dataclass(frozen=True)
class Author:
    """Whose papers are wanted."""

    surname: str
    initials: str = ""  # "RH", or empty if they were not given
    sure: bool = True  # False for "GPS Collar", which only looks like a name

    def __str__(self):
        """Return the name as people write it: "R.H. Westfall"."""
        dots = "".join(f"{c}." for c in self.initials)
        return f"{dots} {self.surname}".strip()

    def wrote(self, names):
        """Return True if one of the names of a paper can be this author.

        Arguments:
        names -- "Robert H. Westfall", "Westfall, R." and so on

        "R. Westfall" can be R.H. Westfall, but "Robert D. Westfall" can't.
        """
        return any(self._is(name) for name in names)

    def _is(self, name):
        """Return True if a name can be this author.

        Arguments:
        name -- one name
        """
        name = name.lower().replace("\u2019", "'")
        mine = self.surname.lower().replace("\u2019", "'")
        if "," in name:
            last, _, first = name.partition(",")
        elif name.endswith(f" {mine}") or name == mine:
            last, first = mine, name[: len(name) - len(mine)]
        elif name.startswith(f"{mine} "):  # "Westfall RH"
            last, first = mine, name[len(mine) :]
        else:
            return False
        if last.strip() != mine:
            return False
        parts = re.findall(r"[^\W\d_]+", first)  # the words of the name
        parts = [x for x in parts if x not in _BEFORE]
        if len(parts) == 1 and len(parts[0]) <= len(self.initials):
            parts = list(parts[0])  # "rh" is two names
        given = "".join(x[0] for x in parts)
        both = min(len(given), len(self.initials))
        return given[:both] == self.initials.lower()[:both]


def read(text):
    """Read the name of an author from a box that is only for that.

    Arguments:
    text -- "R.H. Westfall", "Westfall, R." or only "Westfall"

    Returns:
    An Author, or None if nothing was filled in.
    """
    text = " ".join(text.split())
    if not text:
        return None
    found, rest = split(text)
    if found and not rest:
        return found
    # "Robert Westfall": a first name is an initial too
    parts = text.replace(".", " ").split()
    i = len(parts) - 1
    while i > 0 and parts[i - 1].lower() in _BEFORE:
        i -= 1
    initials = "".join(x[0].upper() for x in parts[:i])
    return Author(" ".join(parts[i:]), initials)


def split(topic):
    """Take the name of an author out of a topic.

    Arguments:
    topic -- "R.H. Westfall Plant number scale 1988"

    Returns:
    (author, rest): an Author or None, and the topic without the name and
    without the year of the paper.
    """
    for pattern, name, initials in ((_LAST, 1, 2), (_FIRST, 2, 1)):
        m = pattern.search(topic)
        if m:
            break
    else:
        m, name, initials = _BARE.search(topic), 2, 1
        if not m:
            return None, topic
    dotted = "." in m[initials]
    letters = re.sub(r"[^A-Za-z]", "", m[initials]).upper()  # "R.H." -> RH
    surname = m[name]
    if surname.islower():
        surname = surname.title()
    rest = _YEAR.sub(" ", topic[: m.start()] + " " + topic[m.end() :])
    return Author(surname, letters, dotted), " ".join(rest.split(" ")).strip()


def is_sure(topic):
    """Return True if a topic surely has a name in it, such as "R. Smit".

    Arguments:
    topic -- what the person typed
    """
    found, _ = split(topic)
    return found is None or found.sure


def guesses(subjects):
    """Say which word of a topic may be the surname of an author.

    Arguments:
    subjects -- groups of names from topic.parse()

    Returns:
    A list of (Author, the other groups). People write the name first or
    last, and it is a word that the app does not know as an animal or plant.
    """
    if len(subjects) < 2:
        return []
    out = []
    for i in (0, len(subjects) - 1):
        if len(subjects[i]) == 1 and " " not in subjects[i][0]:
            rest = subjects[:i] + subjects[i + 1 :]
            out.append((Author(subjects[i][0].title(), "", False), rest))
    return out
