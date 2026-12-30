"""MODEL: writes a text as a Word document (.docx).

A .docx is a zip file with a few XML files. Only what the app writes is
supported: headings, paragraphs, line breaks, bold, italics and raised or
lowered letters. The headings are real ones, so they show up in the
navigation of Word and LibreOffice and can fill a table of contents.
"""

import zipfile
from html.parser import HTMLParser
from xml.sax.saxutils import escape

_WORD = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
_PACKAGE = "http://schemas.openxmlformats.org/package/2006"
_OFFICE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_KIND = "application/vnd.openxmlformats-officedocument.wordprocessingml"
_HEAD = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
# The look of letters: tag -> what Word calls it
_LOOKS = {
    "b": "<w:b/>",
    "strong": "<w:b/>",
    "i": "<w:i/>",
    "em": "<w:i/>",
    "sup": '<w:vertAlign w:val="superscript"/>',
    "sub": '<w:vertAlign w:val="subscript"/>',
}
_BLOCKS = {"p": "", "h1": "1", "h2": "2", "h3": "3", "h4": "4"}
_SIZES = {"1": 32, "2": 26, "3": 23, "4": 22}  # in half points


def style_sheet():
    """Return the look of the document as a style sheet.

    A document for LibreOffice then looks like the one for Word.
    """
    return (
        "p {text-align:justify} "
        ".ref {text-align:left; margin-left:28px; text-indent:-28px} "
    ) + " ".join(
        f"h{n} {{font-size:{size / 2}pt}}" for n, size in _SIZES.items()
    )


class _Reader(HTMLParser):
    """Turns HTML into the paragraphs of a Word document."""

    def __init__(self):
        """Start with an empty document."""
        super().__init__(convert_charrefs=True)
        self.out, self.runs = [], []
        self.looks, self.style = [], ""
        self.listed = False  # in a line of the reference list

    def handle_starttag(self, tag, attrs):
        """React to the start of a tag (called by Python).

        Arguments:
        tag -- its name
        attrs -- its attributes
        """
        if tag in _BLOCKS:
            self.finish()
            self.style = _BLOCKS[tag]
            self.listed = dict(attrs).get("class") == "ref"
        elif tag == "br":
            self.runs.append("<w:r><w:br/></w:r>")
        elif tag in _LOOKS:
            self.looks.append(_LOOKS[tag])
        elif tag == "span":
            # A reference style can write <span style="font-style:italic">.
            slanted = "italic" in dict(attrs).get("style", "")
            self.looks.append("<w:i/>" if slanted else "")

    def handle_endtag(self, tag):
        """React to the end of a tag (called by Python).

        Arguments:
        tag -- its name
        """
        if tag in _BLOCKS:
            self.finish()
        elif (tag in _LOOKS or tag == "span") and self.looks:
            self.looks.pop()

    def handle_data(self, data):
        """Add letters (called by Python).

        Arguments:
        data -- the text
        """
        # Line ends in HTML are only spaces, and XML allows no control signs.
        text = "".join(c if c >= " " else " " for c in data)
        if text.strip() or self.runs:
            looks = "".join(dict.fromkeys(self.looks))
            self.runs.append(
                f"<w:r><w:rPr>{looks}</w:rPr>"
                f'<w:t xml:space="preserve">{escape(text)}</w:t></w:r>'
            )

    def finish(self):
        """End the paragraph."""
        if self.runs:
            style = '<w:pPr><w:jc w:val="both"/></w:pPr>'
            if self.style:
                name = f"Heading{self.style}"
                style = f'<w:pPr><w:pStyle w:val="{name}"/></w:pPr>'
            elif self.listed:
                # Not justified: web addresses would leave wide gaps.
                hang = '<w:ind w:left="567" w:hanging="567"/>'
                style = f"<w:pPr>{hang}</w:pPr>"
            self.out.append(f"<w:p>{style}{''.join(self.runs)}</w:p>")
        self.runs, self.style, self.listed = [], "", False


def _styles(font):
    """Return the styles of the document.

    Arguments:
    font -- the name of the letter type

    Returns:
    XML with the ordinary text and four levels of headings.
    """
    heads = "".join(
        f'<w:style w:type="paragraph" w:styleId="Heading{n}">'
        f'<w:name w:val="heading {n}"/><w:basedOn w:val="Normal"/>'
        '<w:next w:val="Normal"/><w:qFormat/><w:pPr><w:keepNext/>'
        f'<w:spacing w:before="280" w:after="100"/>'
        f'<w:outlineLvl w:val="{int(n) - 1}"/></w:pPr>'
        f'<w:rPr><w:b/><w:sz w:val="{size}"/></w:rPr></w:style>'
        for n, size in _SIZES.items()
    )
    return (
        f'{_HEAD}<w:styles xmlns:w="{_WORD}"><w:docDefaults><w:rPrDefault>'
        f'<w:rPr><w:rFonts w:ascii="{font}" w:hAnsi="{font}" '
        f'w:cs="{font}" w:eastAsia="{font}"/><w:sz w:val="22"/>'
        '<w:lang w:val="en-ZA"/></w:rPr></w:rPrDefault></w:docDefaults>'
        '<w:style w:type="paragraph" w:default="1" w:styleId="Normal">'
        '<w:name w:val="Normal"/><w:qFormat/><w:pPr>'
        '<w:spacing w:after="140" w:line="276" w:lineRule="auto"/></w:pPr>'
        f"</w:style>{heads}</w:styles>"
    )


def write(path, html, font="Arial"):
    """Write a Word document.

    Arguments:
    path -- where to save it
    html -- the text, with h1 to h4, p, br, b, i, sup and sub
    font -- the name of the letter type
    """
    reader = _Reader()
    reader.feed(html)
    reader.finish()
    page = (
        '<w:sectPr><w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1440" '
        'w:right="1440" w:bottom="1440" w:left="1440" w:header="708" '
        'w:footer="708" w:gutter="0"/></w:sectPr>'  # A4
    )
    files = {
        "[Content_Types].xml": f"{_HEAD}<Types "
        f'xmlns="{_PACKAGE}/content-types"><Default Extension="rels" '
        'ContentType="application/vnd.openxmlformats-package.relationships'
        '+xml"/><Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/word/document.xml" '
        f'ContentType="{_KIND}.document.main+xml"/>'
        '<Override PartName="/word/styles.xml" '
        f'ContentType="{_KIND}.styles+xml"/></Types>',
        "_rels/.rels": f"{_HEAD}<Relationships "
        f'xmlns="{_PACKAGE}/relationships"><Relationship Id="r1" '
        f'Type="{_OFFICE}/officeDocument" Target="word/document.xml"/>'
        "</Relationships>",
        "word/_rels/document.xml.rels": f"{_HEAD}<Relationships "
        f'xmlns="{_PACKAGE}/relationships"><Relationship Id="r1" '
        f'Type="{_OFFICE}/styles" Target="styles.xml"/></Relationships>',
        "word/styles.xml": _styles(font),
        "word/document.xml": f'{_HEAD}<w:document xmlns:w="{_WORD}"><w:body>'
        f"{''.join(reader.out)}{page}</w:body></w:document>",
    }
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for name, content in files.items():
            z.writestr(name, content)
