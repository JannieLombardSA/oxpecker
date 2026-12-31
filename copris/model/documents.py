"""MODEL: read text and DOIs from PDFs and other documents."""

import re
import subprocess
import unicodedata
import zipfile
from html import unescape
from pathlib import Path
from urllib.parse import unquote

from .system import QUIET, program
from .words import say

# "10.1071/wr16090", up to a space, quote or bracket
_DOI = re.compile(r"\b10\.\d{4,9}/[^\s\"'{}|\\^`\u201c\u201d]+", re.I)


def clean_doi(raw):
    """Cut away what does not belong to a DOI.

    Arguments:
    raw -- a DOI with perhaps a bracket, full stop or "/full" after it

    Returns:
    The DOI in small letters.
    """
    d = unescape(raw.strip())
    # "10.1/x</a>" -> "10.1/x", but keep "...15:1<3::AID-RRR>3.0.CO;2-X"
    d = (
        re.split(r"[<>](?=/|https?:|$)", d)[0]
        if not re.search(r"<\d+:", d)
        else d
    )
    # "10.1111/abc.123/full" -> "10.1111/abc.123"
    d = re.sub(
        r"(?:/(?:full|abstract|pdf|epdf|html))+$",
        "",
        d.rstrip(".,;:"),
        flags=re.I,
    )
    while d and (
        d[-1] in ".,;:*"
        or (d[-1] == ")" and d.count(")") > d.count("("))
        or (d[-1] == "]" and d.count("]") > d.count("["))
    ):
        d = d[:-1]
    return d.lower()


def find_dois(text):
    """Find the DOIs in a text.

    Arguments:
    text -- any text

    Returns:
    A list without doubles, in the order they appear.
    """
    # "10.1002%2Fece3.5236" in a web address -> "10.1002/ece3.5236"
    text = re.sub(r"10\.\d{4,9}%2[Ff]\S+", lambda m: unquote(m.group(0)), text)
    return list(
        dict.fromkeys(clean_doi(m.group(0)) for m in _DOI.finditer(text))
    )


def _zip_text(path, names):
    """Read the text of a Word or LibreOffice document.

    Arguments:
    path -- the document, which is really a zip file
    names -- the files inside it to read

    Returns:
    Plain text.
    """
    out = []
    with zipfile.ZipFile(path) as z:
        for n in z.namelist():
            if n in names:
                if z.getinfo(n).file_size > 200_000_000:
                    raise ValueError(say("doc.large"))
                xml = z.read(n).decode("utf-8", "replace")
                if n.endswith(".rels"):
                    # Target="https://doi.org/..." is a link in Word
                    out += re.findall(r'Target="([^"]+)"', xml)
                else:
                    out.append(
                        # "</w:p>" ends a paragraph; other tags go
                        re.sub(
                            r"<[^>]+>",
                            "",
                            re.sub(
                                r"</(?:w:p|text:p|text:h)>|<w:(?:br|tab)/>",
                                "\n",
                                xml,
                            ),
                        )
                    )
    return unescape("\n".join(out))


def read_text(path):
    """Read the text of a document.

    Arguments:
    path -- a PDF, Word, LibreOffice or plain text file

    Returns:
    Its text. Raises ValueError with an explanation if there is none.
    """
    path = Path(path)
    kind = path.suffix.lower()
    if kind == ".pdf":
        reader = program("pdftotext")
        if not reader:
            raise ValueError(say("doc.no_reader"))
        try:
            done = subprocess.run(
                [reader, "-enc", "UTF-8", str(path.resolve()), "-"],
                capture_output=True,
                timeout=120,
                check=False,
                **QUIET,
            )
        except subprocess.TimeoutExpired as e:
            raise ValueError(say("doc.no_text")) from e
        text = done.stdout.decode("utf-8", "replace")
        text = text.replace("\r\n", "\n")  # how Windows ends a line
        if done.returncode or len(text.strip()) < 200:
            raise ValueError(say("doc.no_text"))
        return tidy_symbols(text)
    try:
        if kind == ".docx":
            return _zip_text(
                path,
                {
                    "word/document.xml",
                    "word/footnotes.xml",
                    "word/endnotes.xml",
                    "word/_rels/document.xml.rels",
                },
            )
        if kind == ".odt":
            return _zip_text(path, {"content.xml"})
    except zipfile.BadZipFile:
        raise ValueError(say("doc.damaged")) from None
    return path.read_text("utf-8", "replace")


# Symbol fonts in PDFs put their characters at U+F000 plus the old code.
_SYMBOLS = {0xF063: "\u03c7", 0xF0B1: "\u00b1", 0xF02D: "-", 0xF0A3: "\u2264"}
_SYMBOLS.update({0xF000 + ord(c): c for c in "=<>+().,;:0123456789"})


def tidy_symbols(text):
    """Turn symbols from old PDF fonts into ordinary ones.

    Arguments:
    text -- the text of a PDF

    Returns:
    The text with, for example, a real "=".
    """
    return text.translate(_SYMBOLS)


def unreadable_symbols(text):
    """Return how many characters have no known meaning.

    Arguments:
    text -- the text of a PDF
    """
    return sum(0xE000 <= ord(c) <= 0xF8FF for c in text)


def _words(s):
    """Return the words of four letters or more, in small letters.

    Arguments:
    s -- the text
    """
    # "The lions of Kruger" -> lions, kruger
    return re.findall(
        r"[^\W\d_]{4,}", unicodedata.normalize("NFKC", s).lower()
    )


def matches_title(text, title):
    """Return True if a text is the paper with this title.

    Arguments:
    text -- the text of a PDF
    title -- the registered title

    Returns:
    True if at least 8 in 10 of the title's words are near the start.
    """
    # "RETRACTED: Black rhino diet" -> "Black rhino diet"
    title = re.sub(
        r"^\W*(?:retracted(?: article)?|withdrawn)\W+", "", title, flags=re.I
    )
    want = set(_words(title))
    # Join words cut at a line end: "habi-\ntat"
    start = "".join(_words(re.sub(r"-\n", "", text[:8000])))
    return bool(want) and sum(w in start for w in want) / len(want) >= 0.8


def article_doi(text):
    """Return the DOI a paper prints near its start.

    Arguments:
    text -- the text of the PDF

    Returns:
    The DOI, or an empty text. Later DOIs belong to its references.
    """
    found = find_dois(text[:6000])
    return found[0] if found else ""
