"""MODEL: what a journal or university asks of a document.

The rules come from the pages of the journals and universities themselves,
with the address and the day on which they were read. A person can write
rules too, for a supervisor or for a journal that is not here. Nothing is
checked unless the person chooses rules: free writing is the normal way.
"""

import json
import re
from dataclasses import dataclass, field
from io import BytesIO
from pathlib import Path
from xml.etree import ElementTree
from zipfile import ZipFile

from . import xml_file
from .manuscript import LIST, codes_of, decode
from .words import count, raw, say

_FILE = Path(__file__).resolve().parent.parent / "data" / "criteria.json"
_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
MET, NOT, SELF = "met", "not", "self"  # self: only a person can judge it
CM = 567  # twentieths of a point in a centimetre
# The numbers that a person can fill in, and the order in the form
NUMBERS = (
    "words_min", "words_max", "abstract_max", "title_words_max",
    "title_letters_max", "keywords_min", "keywords_max", "references_max",
    "margin_min",
)  # fmt: skip


def built_in():
    """Return the rules that come with the app, as a list of dictionaries."""
    return json.loads(_FILE.read_text("utf-8"))


def read(path):
    """Read rules that another person shared.

    Arguments:
    path -- the file

    Returns:
    A dictionary. Raises ValueError if it is not such a file.
    """
    try:
        got = json.loads(Path(path).read_text("utf-8"))
        name = got["name"].strip()
    except (ValueError, KeyError, TypeError, AttributeError):
        raise ValueError(say("rules.not_a_file")) from None
    numbers = {
        k: got[k] for k in NUMBERS if isinstance(got.get(k), int | float)
    }
    return {
        "name": name,
        "group": "own",
        "kind": str(got.get("kind", "")),
        "source": str(got.get("source", "")),
        "checked": str(got.get("checked", "")),
        "issued": str(got.get("issued", "")),
        "style": str(got.get("style", "")),
        **numbers,
        "spacing": [float(x) for x in got.get("spacing", [])],
        "sizes": [float(x) for x in got.get("sizes", [])],
        "fonts": [str(x) for x in got.get("fonts", [])],
        "headings": [str(x) for x in got.get("headings", [])],
        "notes": [str(x) for x in got.get("notes", [])],
        "line_numbers": bool(got.get("line_numbers")),
    }


@dataclass
class Facts:
    """What can be measured in a document."""

    title: str = ""
    words: int = 0  # without abstract, tables, captions and references
    abstract: int = 0
    keywords: int = 0
    references: int = 0
    headings: list = field(default_factory=list)
    spacing: float = 0  # of the ordinary text
    font: str = ""
    size: float = 0
    margin: float = 0  # the smallest one, in centimetres
    line_numbers: bool = False


def _value(parent, path, name="val"):
    """Return an attribute of an element, or None.

    Arguments:
    parent -- the element to search, or None
    path -- the way to it, such as "pPr/jc"
    name -- the attribute
    """
    if parent is None:
        return None
    found = parent.find("/".join(_W + p for p in path.split("/")))
    return None if found is None else found.get(_W + name)


def _text(element):
    """Return the text of a paragraph.

    Arguments:
    element -- the paragraph
    """
    return "".join(t.text or "" for t in element.iter(f"{_W}t")).strip()


def _look(files):
    """Return the spacing, letter type and size of the ordinary text.

    Arguments:
    files -- the open document
    """
    if "word/styles.xml" not in files.namelist():
        return 0, "", 0
    root = ElementTree.fromstring(files.read("word/styles.xml"))
    normal = next(
        (
            s
            for s in root.findall(f"{_W}style")
            if s.get(_W + "default") == "1"
            and s.get(_W + "type") == "paragraph"
        ),
        None,
    )
    usual = root.find(f"{_W}docDefaults")

    def ask(way, name):
        """Return a value of the style, or else that of the document.

        Arguments:
        way -- the way to it in the style
        name -- the attribute
        """
        default = "rPrDefault" if way.startswith("rPr") else "pPrDefault"
        return _value(normal, way, name) or _value(
            usual, f"{default}/{way}", name
        )

    line = ask("pPr/spacing", "line")
    # With "exact" the number is a height, which says nothing of the spacing.
    rule = ask("pPr/spacing", "lineRule") or "auto"
    spacing = round(int(line) / 240, 2) if line and rule == "auto" else 1
    size = ask("rPr/sz", "val")
    return spacing, ask("rPr/rFonts", "ascii") or "", int(size or 20) / 2


def measure(data):
    """Measure a document.

    Arguments:
    data -- the content of a .docx file

    Returns:
    Facts.
    """
    out = Facts()
    with ZipFile(BytesIO(data)) as files:
        root = ElementTree.fromstring(files.read("word/document.xml"))
        out.spacing, out.font, out.size = _look(files)
    names = raw("rules.parts")
    part = ""  # the heading that the text stands under
    for block in root.find(f"{_W}body"):
        if block.tag == f"{_W}sdt" and _value(block, "sdtPr/tag") == LIST:
            continue
        if block.tag != f"{_W}p":
            continue  # tables are not counted as words
        text, style = _text(block), _value(block, "pPr/pStyle") or ""
        if style.lower() == "title":
            out.title = text
        elif style.lower().startswith("heading"):
            out.headings.append(text)
            part = _plain(text)
        elif not text or style.lower().startswith(("toc", "caption")):
            continue
        elif _plain(text).startswith(tuple(names["keywords"])):
            listed = text.partition(":")[2] or text
            every = listed.replace(";", ",").split(",")
            out.keywords = len([k for k in every if k.strip()])
        elif part in names["abstract"]:
            out.abstract += len(text.split())
        elif part not in names["references"]:
            out.words += len(text.split())
    page = next(root.iter(f"{_W}sectPr"), None)
    if page is not None:
        sides = [
            _value(page, "pgMar", s)
            for s in ("top", "bottom", "left", "right")
        ]
        out.margin = round(min(int(s) for s in sides if s) / CM, 1)
        out.line_numbers = page.find(f"{_W}lnNumType") is not None
    cited = [decode(c) for c in codes_of(data)]
    keys = {i["key"] for c in cited for i in c.get("items", [])}
    out.references = len(keys)
    return out


def _plain(text):
    """Return a heading without its number, in small letters.

    Arguments:
    text -- for example "1.2 Study area"
    """
    # "1.2 " at the start
    return re.sub(r"^[\d.\s]+", "", text).strip().lower()


def _between(rules, name, number):
    """Compare a number with its limits.

    Arguments:
    rules -- the rules
    name -- the first part of their names, such as "words"
    number -- what was measured

    Returns:
    (MET or NOT, words), or nothing if there is no such rule.
    """
    low, high = rules.get(f"{name}_min"), rules.get(f"{name}_max")
    if low is None and high is None:
        return None
    good = (low is None or number >= low) and (high is None or number <= high)
    if low == high:
        limits = say("rules.exactly", n=f"{low:,}")
    elif low is None:
        limits = say("rules.at_most", n=f"{high:,}")
    elif high is None:
        limits = say("rules.at_least", n=f"{low:,}")
    else:
        limits = say("rules.between", low=f"{low:,}", high=f"{high:,}")
    what = say(f"rules.what.{name}")
    text = say("rules.line", what=what, n=f"{number:,}", limits=limits)
    return (MET if good else NOT), text


def _choice(rules, name, now, sign="{}"):
    """Compare a look with the ones that are allowed.

    Arguments:
    rules -- the rules
    name -- "spacing", "fonts" or "sizes"
    now -- what the document has
    sign -- how a value is written

    Returns:
    (MET or NOT, words), or nothing if there is no such rule.
    """
    allowed = rules.get(name)
    if not allowed:
        return None
    # Arial and Liberation Sans, for example, have the same measures.
    same = raw("rules.same_fonts").get(str(now), now)
    good = now in allowed or same in allowed
    text = say(
        "rules.line",
        what=say(f"rules.what.{name}"),
        n=sign.format(now) if now else say("word.unknown"),
        limits=" / ".join(sign.format(a) for a in allowed),
    )
    return (MET if good else NOT), text


def check(rules, facts):
    """Compare a document with rules.

    Arguments:
    rules -- a dictionary, as in criteria.json
    facts -- the Facts of the document

    Returns:
    A list of (MET, NOT or SELF, words).
    """
    out = [
        _between(rules, "words", facts.words),
        _between(rules, "abstract", facts.abstract),
        _between(rules, "title_words", len(facts.title.split())),
        _between(rules, "title_letters", len(facts.title)),
        _between(rules, "keywords", facts.keywords),
        _between(rules, "references", facts.references),
        _choice(rules, "spacing", facts.spacing, "{:g}"),
        _choice(rules, "fonts", facts.font),
        _choice(rules, "sizes", facts.size, "{:g} pt"),
        _between(rules, "margin", facts.margin),
    ]
    if rules.get("line_numbers"):
        has = "yes" if facts.line_numbers else "no"
        state = MET if facts.line_numbers else NOT
        out.append((state, say(f"rules.line_numbers.{has}")))
    have = [_plain(h) for h in facts.headings]
    missing = [
        h
        for h in rules.get("headings", [])
        if not any(_plain(h) in one or one in _plain(h) for one in have if one)
    ]
    if rules.get("headings"):
        text = (
            count("rules.missing", len(missing), names=", ".join(missing))
            if missing
            else say("rules.all_headings")
        )
        out.append((NOT if missing else MET, text))
    return [o for o in out if o] + [(SELF, n) for n in rules.get("notes", [])]


# ---- giving a document the layout ----
def _set(xml, way, attributes, before):
    """Put an element with these attributes in a piece of XML.

    Arguments:
    xml -- the parent element
    way -- the name of the element
    attributes -- its attributes; others that it has stay
    before -- names of elements that must come after it
    """
    found = xml.find(_W + way)
    if found is None:
        found = ElementTree.Element(_W + way)
        places = [i for i, e in enumerate(xml) if e.tag in before]
        xml.insert(places[0] if places else len(xml), found)
    for name, value in attributes.items():
        found.set(_W + name, value)


def lay_out(data, rules):
    """Give a document the spacing, letters, margins and line numbers asked.

    Only the settings of the ordinary text and the page change. Text that has
    a look of its own keeps it.

    Arguments:
    data -- the content of a .docx file
    rules -- a dictionary, as in criteria.json

    Returns:
    The new content.
    """
    facts = measure(data)
    with ZipFile(BytesIO(data)) as z:
        files = {n: z.read(n) for n in z.namelist()}
    look, look_names = xml_file.read(files["word/styles.xml"])
    normal = next(
        s
        for s in look.findall(f"{_W}style")
        if s.get(_W + "default") == "1" and s.get(_W + "type") == "paragraph"
    )
    for name in ("pPr", "rPr"):
        if normal.find(_W + name) is None:
            normal.append(ElementTree.Element(_W + name))
    paragraph, letters = normal.find(f"{_W}pPr"), normal.find(f"{_W}rPr")
    spacing = rules.get("spacing")
    if spacing and facts.spacing not in spacing:
        line = str(round(spacing[-1] * 240))
        later = [_W + n for n in ("ind", "jc", "outlineLvl")]
        _set(paragraph, "spacing", {"line": line, "lineRule": "auto"}, later)
    if rules.get("fonts") and facts.font not in rules["fonts"]:
        font = rules["fonts"][0]
        every = dict.fromkeys(("ascii", "hAnsi", "cs", "eastAsia"), font)
        _set(letters, "rFonts", every, [e.tag for e in letters])
    if rules.get("sizes") and facts.size not in rules["sizes"]:
        size = str(round(rules["sizes"][-1] * 2))
        later = [_W + n for n in ("szCs", "highlight", "u", "lang")]
        _set(letters, "sz", {"val": size}, later)
    root, names = xml_file.read(files["word/document.xml"])
    least = round(rules.get("margin_min", 0) * CM)
    for page in root.iter(f"{_W}sectPr"):
        edge = page.find(f"{_W}pgMar")
        for side in ("top", "bottom", "left", "right"):
            if edge is not None and int(edge.get(_W + side, 0)) < least:
                edge.set(_W + side, str(least))
        if rules.get("line_numbers"):
            later = [_W + n for n in ("pgNumType", "cols", "docGrid")]
            _set(
                page,
                "lnNumType",
                {"countBy": "1", "restart": "continuous"},
                later,
            )
    files["word/styles.xml"] = xml_file.write(look, look_names)
    files["word/document.xml"] = xml_file.write(root, names)
    out = BytesIO()
    with ZipFile(out, "w", 8) as z:  # 8: compressed
        for name, content in files.items():
            z.writestr(name, content)
    return out.getvalue()
