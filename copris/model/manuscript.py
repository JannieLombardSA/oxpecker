"""MODEL: the documents that a person writes in the app.

A document is an ordinary Word file (.docx), so it also opens in Word and
LibreOffice. A citation is a field in the text, and its code holds which
sources are meant. The reference list is one marked part of the document. This
module makes new documents and works on the parts that the app must know.
"""

import json
import re
import zipfile
from html.parser import HTMLParser
from io import BytesIO
from xml.sax.saxutils import escape, unescape

from .word_file import HEAD, KIND, OFFICE, PACKAGE, WORD
from .words import raw, say

MARK = "ADDIN COPRIS_ITEM"  # how the code of a citation begins
LIST = "COPRIS_REFERENCES"  # the tag of the part with the reference list
LIST_STYLE = "Bibliography"
FONT = "Arial"
FREE = "free"  # a document without headings
_CONTENT = "word/document.xml"
_LOOK = "word/styles.xml"
# Letter sizes in half points, and the space above and below in twentieths
_HEADINGS = {1: (28, 360, 160), 2: (25, 280, 120), 3: (23, 240, 100)}
_RAISED = str.maketrans(
    "0123456789,-\u2013",
    "\u2070\u00b9\u00b2\u00b3"
    "\u2074\u2075\u2076\u2077\u2078\u2079\u02d2\u207b\u207b",
)


# ---- citations ----
def code(items, text, by_name=False):
    """Return the code of a citation.

    Arguments:
    items -- a list of {"key", "page", "facts"}; the facts are CSL-JSON, so
        the document can be opened on a computer without this library
    text -- what the citation shows now
    by_name -- True if the author is part of the sentence: Smit (2014)
    """
    data = {"items": items, "by_name": by_name, "text": text}
    return f" {MARK} {json.dumps(data, ensure_ascii=True)} "


def decode(text):
    """Return what is in the code of a citation, or nothing.

    Arguments:
    text -- the code
    """
    _, mark, data = text.partition(MARK)
    try:
        got = json.loads(data) if mark else {}
        items = [i for i in got.get("items", []) if i.get("key")]
    except (ValueError, AttributeError):
        return {}
    return {**got, "items": items} if items else {}


def plain(html):
    """Return a citation as plain text, because a field has no formatting.

    Arguments:
    html -- as the style wrote it
    """

    def raised(found):
        """Return raised numbers as letters that are raised themselves.

        Arguments:
        found -- the match of a <sup> part
        """
        return found.group(1).translate(_RAISED)

    # "<sup>1,2</sup>" and then every other tag
    text = re.sub(r"<sup>(.*?)</sup>", raised, html)
    text = re.sub(r"<[^>]+>", "", text)
    for sign, letter in (("&lt;", "<"), ("&gt;", ">"), ("&#38;", "&")):
        text = text.replace(sign, letter)
    return text.replace("&amp;", "&")


class _Runs(HTMLParser):
    """Turns one reference into runs of letters with the same look."""

    def __init__(self):
        """Start without text."""
        super().__init__(convert_charrefs=True)
        self.out, self.looks = [], []
        self.number = False  # in the number before a reference

    def handle_starttag(self, tag, attrs):
        """Note a look that begins (called by Python).

        Arguments:
        tag -- its name
        attrs -- its attributes
        """
        style = dict(attrs).get("style") or ""
        self.number = dict(attrs).get("class") == "csl-left-margin"
        self.looks.append(
            {"italic": True}
            if tag in ("i", "em") or "italic" in style
            else (
                {"bold": True}
                if tag in ("b", "strong") or "bold" in style
                else (
                    {"vertAlign": "superscript"}
                    if tag == "sup"
                    else {"vertAlign": "subscript"} if tag == "sub" else {}
                )
            )
        )

    def handle_endtag(self, _tag):
        """Note that a look ends (called by Python).

        Arguments:
        _tag -- its name
        """
        if self.looks:
            self.looks.pop()

    def handle_data(self, data):
        """Add letters (called by Python).

        Arguments:
        data -- the text
        """
        text = re.sub(r"\s+", " ", data)  # line ends are only spaces
        if not self.out:
            text = text.lstrip()
        if self.number:
            text, self.number = f"{text.strip()} ", False
        look = {k: v for one in self.looks for k, v in one.items()}
        if text:
            self.out.append((look, text))


def paragraphs(listed):
    """Return a reference list in the form that the editor takes.

    Arguments:
    listed -- the references as HTML, in order

    Returns:
    A list of paragraphs, never an empty one: the part must hold something.
    """
    out = []
    for html in listed or [say("write.no_references")]:
        reader = _Runs()
        reader.feed(html.strip())
        out.append(
            {
                "type": "paragraph",
                "formatting": {"styleId": LIST_STYLE},
                "content": [
                    {
                        "type": "run",
                        "formatting": look,
                        "content": [{"type": "text", "text": text}],
                    }
                    for look, text in reader.out
                ],
            }
        )
    return out


# ---- making a document ----
def _paragraph(text, style=""):
    """Return a paragraph as XML.

    Arguments:
    text -- what it says
    style -- the id of its style, or an empty text
    """
    look = f'<w:pPr><w:pStyle w:val="{style}"/></w:pPr>' if style else ""
    words = f'<w:r><w:t xml:space="preserve">{escape(text)}</w:t></w:r>'
    return f"<w:p>{look}{words if text else ''}</w:p>"


def _list_part():
    """Return the marked part for the reference list as XML."""
    return (
        f'<w:sdt><w:sdtPr><w:alias w:val="{escape(say("write.list_name"))}"/>'
        f'<w:tag w:val="{LIST}"/></w:sdtPr><w:sdtContent>'
        f"{_paragraph(say('write.no_references'), LIST_STYLE)}"
        "</w:sdtContent></w:sdt>"
    )


def _style(name, title, look="", letters="", extra=""):
    """Return a paragraph style as XML.

    Arguments:
    name -- its id
    title -- the name that Word knows
    look -- the XML for the paragraph
    letters -- the XML for the letters
    extra -- what comes before both
    """
    return (
        f'<w:style w:type="paragraph" w:styleId="{name}">'
        f'<w:name w:val="{title}"/><w:basedOn w:val="Normal"/>{extra}'
        f"<w:qFormat/><w:pPr>{look}</w:pPr><w:rPr>{letters}</w:rPr></w:style>"
    )


# The hanging lines of a reference list. Not justified: web addresses would
# leave wide gaps.
_HANGING = _style(
    LIST_STYLE,
    "Bibliography",
    '<w:spacing w:after="120" w:line="240" w:lineRule="auto"/>'
    '<w:ind w:left="567" w:hanging="567"/><w:jc w:val="left"/>',
)


def _styles():
    """Return the styles of a new document as XML."""
    heads = "".join(
        _style(
            f"Heading{n}",
            f"heading {n}",
            f'<w:keepNext/><w:spacing w:before="{above}" w:after="{below}" '
            'w:line="276" w:lineRule="auto"/><w:jc w:val="left"/>'
            f'<w:outlineLvl w:val="{n - 1}"/>',
            f'<w:b/>{"<w:i/>" if n == 3 else ""}<w:sz w:val="{size}"/>',
            '<w:next w:val="Normal"/>',
        )
        for n, (size, above, below) in _HEADINGS.items()
    )
    contents = "".join(
        _style(
            f"TOC{n}",
            f"toc {n}",
            '<w:tabs><w:tab w:val="right" w:leader="dot" w:pos="9026"/>'
            '</w:tabs><w:spacing w:after="60"/>'
            f'<w:ind w:left="{n * 220 - 220}"/><w:jc w:val="left"/>',
        )
        for n in (1, 2, 3)
    )
    return (
        f'{HEAD}<w:styles xmlns:w="{WORD}"><w:docDefaults><w:rPrDefault>'
        f'<w:rPr><w:rFonts w:ascii="{FONT}" w:hAnsi="{FONT}" '
        f'w:cs="{FONT}" w:eastAsia="{FONT}"/><w:sz w:val="22"/>'
        '<w:lang w:val="en-ZA"/></w:rPr></w:rPrDefault></w:docDefaults>'
        '<w:style w:type="paragraph" w:default="1" w:styleId="Normal">'
        '<w:name w:val="Normal"/><w:qFormat/><w:pPr>'
        '<w:spacing w:after="160" w:line="360" w:lineRule="auto"/>'
        '<w:jc w:val="both"/></w:pPr></w:style>'
        + _style(
            "Title",
            "Title",
            '<w:spacing w:after="240" w:line="276" w:lineRule="auto"/>'
            '<w:jc w:val="left"/>',
            '<w:b/><w:sz w:val="36"/>',
            '<w:next w:val="Normal"/>',
        )
        + _style(
            "Caption",
            "caption",
            '<w:spacing w:before="80" w:after="200" w:line="276" '
            'w:lineRule="auto"/>',
            '<w:sz w:val="20"/>',
        )
        + _style("Footer", "footer", '<w:jc w:val="center"/>')
        + f"{heads}{contents}{_HANGING}</w:styles>"
    )


def new(title, kind=FREE):
    """Make a new document.

    Arguments:
    title -- what it is called
    kind -- FREE, or one of the names in "write.kinds" for its headings

    Returns:
    The content of a .docx file.
    """
    body = [_paragraph(title, "Title")]
    for head in raw("write.headings").get(kind, []):
        body += [_paragraph(head, "Heading1"), _paragraph("")]
    if kind == FREE:
        body.append(_paragraph(""))
    body += [_paragraph(say("write.references"), "Heading1"), _list_part()]
    names = f'xmlns:w="{WORD}" xmlns:r="{OFFICE}"'
    page = (
        '<w:sectPr><w:footerReference w:type="default" r:id="r2"/>'
        '<w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1440" '
        'w:right="1440" w:bottom="1440" w:left="1440" w:header="708" '
        'w:footer="708" w:gutter="0"/></w:sectPr>'  # A4
    )
    files = {
        "[Content_Types].xml": f'{HEAD}<Types xmlns="{PACKAGE}/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.'
        'openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/word/document.xml" '
        f'ContentType="{KIND}.document.main+xml"/>'
        '<Override PartName="/word/footer1.xml" '
        f'ContentType="{KIND}.footer+xml"/>'
        '<Override PartName="/word/styles.xml" '
        f'ContentType="{KIND}.styles+xml"/></Types>',
        "_rels/.rels": f'{HEAD}<Relationships xmlns="{PACKAGE}/relationships">'
        f'<Relationship Id="r1" Type="{OFFICE}/officeDocument" '
        'Target="word/document.xml"/></Relationships>',
        "word/_rels/document.xml.rels": f"{HEAD}<Relationships "
        f'xmlns="{PACKAGE}/relationships"><Relationship Id="r1" '
        f'Type="{OFFICE}/styles" Target="styles.xml"/><Relationship Id="r2" '
        f'Type="{OFFICE}/footer" Target="footer1.xml"/></Relationships>',
        _LOOK: _styles(),
        "word/footer1.xml": f"{HEAD}<w:ftr {names}><w:p><w:pPr>"
        '<w:pStyle w:val="Footer"/></w:pPr><w:fldSimple w:instr=" PAGE ">'
        "<w:r><w:t>1</w:t></w:r></w:fldSimple></w:p></w:ftr>",
        _CONTENT: f"{HEAD}<w:document {names}><w:body>{''.join(body)}{page}"
        "</w:body></w:document>",
    }
    return _packed(files)


def _packed(files):
    """Return files as the content of one zip file.

    Arguments:
    files -- name -> text or bytes
    """
    out = BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for name, content in files.items():
            z.writestr(name, content)
    return out.getvalue()


# ---- working on a document ----
def _opened(data):
    """Return the files in a document.

    Arguments:
    data -- the content of a .docx file

    Returns:
    name -> bytes. Raises ValueError if it is not a Word document.
    """
    try:
        with zipfile.ZipFile(BytesIO(data)) as z:
            files = {n: z.read(n) for n in z.namelist()}
    except zipfile.BadZipFile:
        raise ValueError(say("write.not_word")) from None
    if _CONTENT not in files:
        raise ValueError(say("write.not_word"))
    return files


def check(data):
    """Raise ValueError if this is not a Word document.

    Arguments:
    data -- the content of the file
    """
    _opened(data)


def with_list(data):
    """Return a document with a place for the reference list at its end.

    Arguments:
    data -- the content of a .docx file that has no such place yet
    """
    files = _opened(data)
    text = files[_CONTENT].decode("utf-8")
    part = _paragraph(say("write.references"), "Heading1") + _list_part()
    # The settings of the last page close the text and must stay the last.
    end = text.rfind("<w:sectPr")
    last = text.rfind("</w:p>")
    if end < last:
        end = text.rfind("</w:body>")
    if end < 0:
        raise ValueError(say("write.not_word"))
    files[_CONTENT] = (text[:end] + part + text[end:]).encode("utf-8")
    look = files.get(_LOOK, b"").decode("utf-8")
    if look and f'w:styleId="{LIST_STYLE}"' not in look:
        look = look.replace("</w:styles>", f"{_HANGING}</w:styles>")
        files[_LOOK] = look.encode("utf-8")
    return _packed(files)


_CODE = re.compile(
    rf'w:instr="([^"]*{MARK}[^"]*)"'  # written by the editor
    rf"|<w:instrText[^>]*>([^<]*{MARK}[^<]*)</w:instrText>"  # by Word
)


def codes_of(data):
    """Return the codes of the citations in a document, in order.

    Arguments:
    data -- the content of a .docx file
    """
    text = _opened(data)[_CONTENT].decode("utf-8")
    return [
        unescape(m.group(1) or m.group(2), {"&quot;": '"'})
        for m in _CODE.finditer(text)
    ]


# A citation from the editor: <w:fldSimple w:instr="...">text</w:fldSimple>
_SIMPLE = re.compile(
    rf'<w:fldSimple [^>]*?w:instr="[^"]*{MARK}[^"]*"[^>]*>(.*?)</w:fldSimple>',
    re.S,
)
# A run with a sign of a field, for example
# <w:r><w:fldChar w:fldCharType="begin"/></w:r>
_RUN = r"<w:r(?: [^>]*)?>(?:(?!</w:r>).)*?"
_SIGN = _RUN + r'w:fldCharType="{}"(?:(?!</w:r>).)*?</w:r>'
_CLEAR = r"(?:(?!w:fldCharType=).)*?"  # anything but the next sign
# A citation that Word saved: begin, code, separate, text, end
_LONG = re.compile(
    _SIGN.format("begin")
    + _CLEAR
    + MARK
    + _CLEAR
    + r'w:fldCharType="separate"(?:(?!</w:r>).)*?</w:r>(.*?)'
    + _SIGN.format("end"),
    re.S,
)


def finished(data):
    """Return a copy in which everything can be changed in any program.

    LibreOffice does not let anybody change the text of a citation that is
    linked to its source. In this copy the citations and the reference list
    are ordinary text, so Copris can't bring them up to date any more.

    Arguments:
    data -- the content of a .docx file
    """
    files = _opened(data)
    text = files[_CONTENT].decode("utf-8")
    text = _SIMPLE.sub(lambda m: m.group(1), text)
    text = _LONG.sub(lambda m: m.group(1), text)
    mark = text.find(f'w:val="{LIST}"')
    if mark > 0:
        start = text.rfind("<w:sdt>", 0, mark)
        inside = text.find("<w:sdtContent>", mark) + len("<w:sdtContent>")
        end = text.find("</w:sdtContent>", inside)
        after = text.find("</w:sdt>", end) + len("</w:sdt>")
        text = text[:start] + text[inside:end] + text[after:]
    files[_CONTENT] = text.encode("utf-8")
    return _packed(files)


# A space between words, or the end of a paragraph, cell or line
_BREAK = re.compile(r"</w:p>|<w:tab/>|<w:br/>|</w:tc>")
_TEXT = re.compile(r"<w:t(?: [^>]*)?>([^<]*)</w:t>|(\n)")


def text_of(data):
    """Return the text of a document, without its reference list.

    Arguments:
    data -- the content of a .docx file
    """
    text = _opened(data)[_CONTENT].decode("utf-8")
    # The marked part ends at the first closing tag after its own mark.
    mark = text.find(f'w:val="{LIST}"')
    if mark > 0:
        end = text.find("</w:sdt>", mark)
        text = text[:mark] + text[end:]
    found = _TEXT.finditer(_BREAK.sub("\n", text))
    return unescape("".join(m.group(1) or m.group(2) or "" for m in found))


def words_of(data):
    """Return the number of words, without the reference list.

    Arguments:
    data -- the content of a .docx file
    """
    return len(text_of(data).split())
