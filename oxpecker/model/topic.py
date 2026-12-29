"""MODEL: turn a topic such as "Black rhino ecology" into search words.

SUBJECT words say what the topic is about. SIDE words (aspects) say which
side of it matters. The person sees both and can change them, so nothing is
hidden. The lists of names are in data/names.json.
"""

import json
import re
from pathlib import Path

_NAMES = json.loads(
    (Path(__file__).resolve().parent.parent / "data" / "names.json").read_text(
        "utf-8"
    )
)
SAME, _ALIAS, OTHER = _NAMES["same"], _NAMES["also"], _NAMES["other"]
ASPECTS, _ASPECT_ALIAS = _NAMES["sides"], _NAMES["sides_also"]
_SKIP = set(_NAMES["skip"])  # words such as "the" and "review"


def parse(topic):
    """Turn a topic into search words.

    Arguments:
    topic -- what the person typed, e.g. "Black rhino ecology"

    Returns:
    (subjects, aspects): groups of names, of which a paper needs every
    group by any of its names, and side words, of which any will do.
    """
    # "Black-backed jackal's diet" -> black-backed, jackal's, diet
    words = re.findall(r"[^\W_]+(?:[-'\u2019][^\W_]+)*", topic.lower())
    known = {**{k: k for k in SAME}, **_ALIAS}
    subjects, aspects, generic, i = [], [], [], 0
    while i < len(words):
        for size in (3, 2, 1):
            chunk = " ".join(words[i : i + size])
            hit = known.get(chunk) or (
                known.get(chunk[:-1]) if chunk.endswith("s") else None
            )
            if hit and len(words[i : i + size]) == size:
                group = [hit] + SAME[hit]
                if group not in subjects:
                    subjects.append(group)
                break
        else:
            size, w = 1, words[i]
            aspect = _ASPECT_ALIAS.get(w, w)
            if aspect in ASPECTS:
                generic.append(w)
                aspects += [a for a in ASPECTS[aspect] if a not in aspects]
            elif w not in _SKIP:
                subjects.append([w])
        i += size
    if (
        not subjects
    ):  # for example "habitat management": the general words are the topic
        return [[w] for w in dict.fromkeys(generic)], []
    return subjects, aspects


def to_text(subjects, aspects):
    """Write search words for the person to read and change.

    Arguments:
    subjects -- groups of names
    aspects -- side words

    Returns:
    Two texts. A comma means "or", a semicolon means "and".
    """
    return "; ".join(", ".join(g) for g in subjects), ", ".join(aspects)


def _names(text):
    """Split words that are separated by commas.

    Arguments:
    text -- for example 'lion, "Panthera leo"'

    Returns:
    A list without doubles and without signs that mean something to a
    database.
    """
    # Quotes, brackets, | and : would change the question
    parts = [re.sub(r'["()|:]', " ", x).split() for x in text.split(",")]
    return list(dict.fromkeys(" ".join(p) for p in parts if p))


def from_text(subject_text, aspect_text):
    """Read search words that the person may have changed.

    Arguments:
    subject_text, aspect_text -- as written by to_text()

    Returns:
    (subjects, aspects), as in parse().
    """
    groups = [_names(part) for part in subject_text.split(";")]
    return [g for g in groups if g], _names(aspect_text)


def query(subjects, aspects=()):
    """Write search words the way the databases want them.

    Arguments:
    subjects -- groups of names
    aspects -- side words, may be empty

    Returns:
    For example ("lion" OR "Panthera leo") AND ("diet" OR "prey").
    """
    groups = list(subjects) + ([list(aspects)] if aspects else [])
    return " AND ".join(
        "(" + " OR ".join(f'"{n}"' for n in g) + ")" for g in groups
    )


_ENDS = r"(?:s|es|ses|d|ed|r|rs|er|ers|ing|e|y|ies|ic|ical|ary|al|our|or)?"


def pattern(name):
    """Return a pattern for a name and its ordinary word forms.

    Arguments:
    name -- for example "browse", which also finds browser and browsing

    Returns:
    A compiled regular expression.
    """
    # "black-backed jackal" -> black, backed, jackal
    parts = re.split(r"[\s-]+", name.lower())
    last = parts[-1]
    for end in ("ing", "ies", "y", "e", "s"):
        if last.endswith(end) and len(last) - len(end) >= 4:
            last = last[: -len(end)]
            break
    body = r"[\s\u2010-\u2015-]+".join(
        [re.escape(p) for p in parts[:-1]] + [re.escape(last) + _ENDS]
    )
    before, after = OTHER.get(name.lower(), ((), ()))
    # "rock" may not stand before, "tree" may not stand after
    pre = "".join(rf"(?<!\b{re.escape(b)}[ -])" for b in before)
    post = rf"(?![ -]?(?:{'|'.join(map(re.escape, after))}))" if after else ""
    return re.compile(rf"{pre}\b{body}\b{post}", re.I)
