"""VIEW: shows an answer as text that reads easily, with links to the pages."""

from html import escape

from PyQt6.QtCore import Qt

from ..model.words import say
from . import theme
from .widgets import rich_label

# Text that can be highlighted, with links that can be clicked
READABLE = (
    Qt.TextInteractionFlag.TextSelectableByMouse
    | Qt.TextInteractionFlag.LinksAccessibleByMouse
)


def _runs(points):
    """Join sentences that come from the same page.

    Arguments:
    points -- a list of Point

    Returns:
    A list of (text, sentence, opens). The sentence is None if the place in
    the paper is not known. Five sentences from page 3 need one
    link to page 3, and not five.
    """
    out = []
    for p in points:
        source = p.sources[0] if p.sources else None
        last = out[-1][1] if out else None
        same = last and source and last.page == source.page
        if out and not p.opens and (same or not (source or last)):
            text, first, opens = out[-1]
            out[-1] = (f"{text} {p.text}", first, opens)
        else:
            out.append((p.text, source, p.opens))
    return out


def prose(points, go_to):
    """Show points as paragraphs.

    Arguments:
    points -- a list of Point
    go_to -- shows a sentence in the paper: go_to(text, page)

    Returns:
    A label.
    """
    runs, paragraphs = _runs(points), []
    for i, (text, source, opens) in enumerate(runs):
        link = escape(text)
        if source:
            words = escape(say("summary.page", n=source.page))
            words = words.replace(" ", "&nbsp;")
            link += (
                f" <small><a href='{i}' style='color:"
                f"{theme.colour('accent')}'>{words}</a></small>"
            )
        if opens or not paragraphs:
            paragraphs.append(link)
        else:
            paragraphs[-1] += " " + link
    last = len(paragraphs) - 1
    out = rich_label(
        "".join(
            f"<p style='line-height:130%; "
            f"margin:0 0 {0 if i == last else 12}px 0'>{p}</p>"
            for i, p in enumerate(paragraphs)
        )
    )
    out.setProperty("role", "reading")
    out.setOpenExternalLinks(False)
    out.setTextInteractionFlags(READABLE)
    out.linkActivated.connect(
        lambda n: go_to(runs[int(n)][1].text, runs[int(n)][1].page)
    )
    return out


def as_text(points):
    """Return points as plain text with page numbers.

    Arguments:
    points -- a list of Point
    """
    out = ""
    for text, source, opens in _runs(points):
        page = f" ({say('summary.page', n=source.page)})" if source else ""
        out += ("\n\n" if opens else " ") + text + page
    return out.strip()
