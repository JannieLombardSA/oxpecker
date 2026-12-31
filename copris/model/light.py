"""MODEL: a document for the light editor.

The light editor shows the text of a document without its pages. It needs far
less memory than the full editor. Everything that it can't show, such as a
table, a picture or a comment, is kept exactly as it is in the file and
stands in the text as a closed block or sign, so that saving never loses it.
"""

import copy
from dataclasses import dataclass, field
from io import BytesIO
from xml.etree import ElementTree
from zipfile import ZIP_DEFLATED, ZipFile

from . import xml_file
from .manuscript import LIST, LIST_STYLE, MARK
from .words import raw, say

_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_SPACE = "{http://www.w3.org/XML/1998/namespace}space"
_CONTENT = "word/document.xml"
# What a run may hold to be shown as ordinary text
_PLAIN = {_W + n for n in ("rPr", "t", "tab", "br", "lastRenderedPageBreak")}
_SIGNS = {"tab": "\t", "br": "\n"}
KEPT = "kept"  # a block that is only shown


@dataclass
class Piece:
    """Letters with one look, or a part that is kept as it is."""

    text: str
    bold: bool = False
    italic: bool = False
    under: bool = False
    raised: str = ""  # "superscript" or "subscript"
    kept: object = None  # the XML of a citation, a note, a picture, ...
    base: object = None  # the XML of its look: colour, letter type, ...

    @property
    def look(self):
        """Return everything but the text, to compare it."""
        return self.bold, self.italic, self.under, self.raised


@dataclass
class Block:
    """A paragraph, or a part that is only shown."""

    style: str = ""  # the id of its style, or KEPT
    pieces: list = field(default_factory=list)
    source: object = None  # the XML it came from, None if it is new

    @property
    def text(self):
        """Return its letters."""
        return "".join(p.text for p in self.pieces)


class LightDocument:
    """A Word document as a list of blocks."""

    def __init__(self, data):
        """Read the document.

        Arguments:
        data -- the content of a .docx file
        """
        with ZipFile(BytesIO(data)) as z:
            self.files = {n: z.read(n) for n in z.namelist()}
        self.root, self.names = xml_file.read(self.files[_CONTENT])
        self.body = self.root.find(f"{_W}body")
        self.last = [e for e in self.body if e.tag == f"{_W}sectPr"]
        self.blocks = [
            self._block(e) for e in self.body if e.tag != f"{_W}sectPr"
        ]
        self.styles = self._style_names()

    def _style_names(self):
        """Return the names of the paragraph styles: id -> name."""
        look = self.files.get("word/styles.xml")
        if not look:
            return {}
        out = {}
        for s in ElementTree.fromstring(look).findall(f"{_W}style"):
            if s.get(_W + "type") == "paragraph":
                name = s.find(f"{_W}name")
                out[s.get(_W + "styleId")] = name.get(_W + "val")
        return out

    # ---- reading ----
    def _block(self, element):
        """Return a part of the document as a block.

        Arguments:
        element -- the XML
        """
        name = element.tag.removeprefix(_W)
        if name != "p" or element.find(f"{_W}pPr/{_W}sectPr") is not None:
            return Block(KEPT, [Piece(self._label(name, element))], element)
        style = element.find(f"{_W}pPr/{_W}pStyle")
        block = Block("" if style is None else style.get(_W + "val"))
        block.source = element
        for part in element:
            if part.tag == f"{_W}pPr":
                continue
            block.pieces += self._pieces(part)
        return block

    @staticmethod
    def _label(name, element):
        """Return the words for a block that is only shown.

        Arguments:
        name -- the name of its XML element
        element -- the XML
        """
        tag = element.find(f"{_W}sdtPr/{_W}tag")
        if tag is not None and tag.get(_W + "val") == LIST:
            lines = [
                "".join(t.text or "" for t in p.iter(f"{_W}t"))
                for p in element.iter(f"{_W}p")
            ]
            return "\n".join(lines)
        labels = raw("light.kept")
        text = "".join(t.text or "" for t in element.iter(f"{_W}t"))
        words = labels.get(name, labels["other"])
        return f"{words}: {text[:80]}\u2026" if text else words

    def _pieces(self, part):
        """Return a part of a paragraph as pieces.

        Arguments:
        part -- the XML
        """
        if part.tag == f"{_W}r" and all(e.tag in _PLAIN for e in part):
            look = part.find(f"{_W}rPr")
            text = "".join(
                (
                    e.text or ""
                    if e.tag == f"{_W}t"
                    else _SIGNS.get(e.tag.removeprefix(_W), "")
                )
                for e in part
            )
            piece = Piece(text)
            if look is not None:
                piece.bold = _on(look, "b")
                piece.italic = _on(look, "i")
                piece.under = _on(look, "u")
                raised = look.find(f"{_W}vertAlign")
                piece.raised = "" if raised is None else raised.get(_W + "val")
                piece.base = look
            return [piece] if text else []
        text = "".join(t.text or "" for t in part.iter(f"{_W}t"))
        if not text and part.tag == f"{_W}r":
            text = raw("light.signs").get(_sign(part), "")
        # Marks without text, such as a bookmark, get a sign without width.
        return [Piece(text or "\u200b", kept=part)]

    # ---- writing ----
    def write(self, blocks):
        """Return the document with other blocks.

        Arguments:
        blocks -- a list of Block; a block that did not change keeps the
            XML it came from

        Returns:
        The content of a .docx file.
        """
        for old in list(self.body):
            self.body.remove(old)
        for block in blocks:
            self.body.append(self._element(block))
        for old in self.last:
            self.body.append(old)
        self.files[_CONTENT] = xml_file.write(self.root, self.names)
        out = BytesIO()
        with ZipFile(out, "w", ZIP_DEFLATED) as z:
            for name, content in self.files.items():
                z.writestr(name, content)
        return out.getvalue()

    def _element(self, block):
        """Return a block as XML.

        Arguments:
        block -- the Block
        """
        old = block.source
        if block.style == KEPT:
            return old
        if old is not None and self._block(old) == block:
            return old
        out = ElementTree.Element(f"{_W}p")
        look = None if old is None else old.find(f"{_W}pPr")
        if look is not None:
            look = ElementTree.fromstring(ElementTree.tostring(look))
        elif block.style:
            look = ElementTree.Element(f"{_W}pPr")
        if look is not None:
            style = look.find(f"{_W}pStyle")
            if style is None and block.style:
                style = ElementTree.Element(f"{_W}pStyle")
                look.insert(0, style)
            if block.style:
                style.set(_W + "val", block.style)
            elif style is not None:
                look.remove(style)
            out.append(look)
        for piece in block.pieces:
            out.append(piece.kept if piece.kept is not None else _run(piece))
        return out

    # ---- citations and the reference list ----
    def has_list(self):
        """Return True if there is a place for the reference list."""
        return any(self.is_list(b) for b in self.blocks)

    @staticmethod
    def is_list(block):
        """Return True if a block is the reference list.

        Arguments:
        block -- the Block
        """
        if block.style != KEPT:
            return False
        tag = block.source.find(f"{_W}sdtPr/{_W}tag")
        return tag is not None and tag.get(_W + "val") == LIST

    def write_list(self, block, paragraphs):
        """Write the reference list.

        Arguments:
        block -- the Block that holds it
        paragraphs -- as from manuscript.paragraphs()

        Returns:
        Its text.
        """
        inside = block.source.find(f"{_W}sdtContent")
        for old in list(inside):
            inside.remove(old)
        for one in paragraphs:
            pieces = [
                Piece(
                    r["content"][0]["text"],
                    r["formatting"].get("bold", False),
                    r["formatting"].get("italic", False),
                    raised=r["formatting"].get("vertAlign", ""),
                )
                for r in one["content"]
            ]
            inside.append(self._element(Block(LIST_STYLE, pieces)))
        return self._label("sdt", block.source)


# The order in which Word wants these in a look
_ORDER = (
    "rStyle", "rFonts", "b", "bCs", "i", "iCs", "caps", "smallCaps",
    "strike", "color", "spacing", "w", "kern", "position", "sz", "szCs",
    "highlight", "u", "effect", "bdr", "shd", "vertAlign", "rtl", "lang",
)  # fmt: skip


def _place(look, name, value):
    """Put a part in a look, in the place where Word wants it.

    Arguments:
    look -- the XML of the look
    name -- "b", "i", "u" or "vertAlign"
    value -- its value, or None
    """
    new = ElementTree.Element(_W + name)
    if value:
        new.set(_W + "val", value)
    later = _ORDER[_ORDER.index(name) + 1 :]
    at = [i for i, e in enumerate(look) if e.tag.removeprefix(_W) in later]
    look.insert(at[0] if at else len(look), new)


def _on(look, name):
    """Return True if a look is switched on.

    Arguments:
    look -- the XML of the look
    name -- "b", "i" or "u"
    """
    found = look.find(_W + name)
    off = ("0", "false", "none")
    return found is not None and found.get(_W + "val") not in off


def _sign(run):
    """Return what kind of thing a run holds.

    Arguments:
    run -- the XML
    """
    names = [e.tag.rpartition("}")[2] for e in run]
    return next((n for n in names if n != "rPr"), "")


def _run(piece):
    """Return a piece as XML.

    Arguments:
    piece -- the Piece
    """
    run = ElementTree.Element(f"{_W}r")
    if piece.base is not None or any(piece.look):
        look = ElementTree.SubElement(run, f"{_W}rPr")
        if piece.base is not None:
            look.extend(copy.deepcopy(list(piece.base)))
        for on, name, value in (
            (piece.bold, "b", None),
            (piece.italic, "i", None),
            (piece.under, "u", "single"),
            (bool(piece.raised), "vertAlign", piece.raised),
        ):
            if _on(look, name) == on and name != "vertAlign":
                continue  # the look that it had already says so
            for old in look.findall(_W + name):
                look.remove(old)
            if on:
                _place(look, name, value)
    text = ""

    def flush():
        """Write the letters that were collected."""
        nonlocal text
        if text:
            letters = ElementTree.SubElement(run, f"{_W}t")
            letters.text, text = text, ""
            letters.set(_SPACE, "preserve")

    for letter in piece.text:
        if letter in "\t\n\u2028":
            flush()
            name = "tab" if letter == "\t" else "br"
            ElementTree.SubElement(run, _W + name)
        else:
            text += letter
    flush()
    return run


def citation(code, text):
    """Return a citation as a piece.

    Arguments:
    code -- its code
    text -- what it shows
    """
    kept = ElementTree.Element(f"{_W}fldSimple")
    kept.set(_W + "instr", code)
    kept.append(_run(Piece(text)))
    return Piece(text, kept=kept)


def code_of(piece):
    """Return the code of a citation, or an empty text for another piece.

    Arguments:
    piece -- the Piece
    """
    if piece.kept is None:
        return ""
    code = piece.kept.get(_W + "instr") or ""
    return code if MARK in code else ""


def free_memory():
    """Return how much memory is free in megabytes, or None if unknown."""
    try:
        import ctypes  # only for Windows

        class Status(ctypes.Structure):
            """What Windows says about the memory."""

            _fields_ = [
                ("size", ctypes.c_ulong),
                ("load", ctypes.c_ulong),
                ("total", ctypes.c_ulonglong),
                ("free", ctypes.c_ulonglong),
                *((f"n{i}", ctypes.c_ulonglong) for i in range(5)),
            ]

        status = Status()
        status.size = ctypes.sizeof(status)
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status))
        return status.free // 2**20
    except AttributeError:
        pass  # not Windows
    try:
        with open("/proc/meminfo", encoding="ascii") as f:
            for line in f:
                if line.startswith("MemAvailable:"):
                    return int(line.split()[1]) // 1024
    except OSError:
        pass
    return None


NEEDED = 1000  # megabytes that the full editor needs for a long document


def is_tight():
    """Return the free memory if it is too little for the full editor."""
    free = free_memory()
    return free if free is not None and free < NEEDED else 0


def why(free):
    """Return the words that explain why the light editor opens.

    Arguments:
    free -- the free memory in megabytes
    """
    return say("light.why", free=free, needed=NEEDED)
