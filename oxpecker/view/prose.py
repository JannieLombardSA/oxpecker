"""VIEW: shows an answer as text that reads easily, with links to the pages."""

from html import escape

from PyQt6.QtCore import Qt

from ..model.words import say
from ..viewmodel.answers import runs
from . import theme
from .widgets import rich_label

# Text that can be highlighted, with links that can be clicked
READABLE = (
    Qt.TextInteractionFlag.TextSelectableByMouse
    | Qt.TextInteractionFlag.LinksAccessibleByMouse
)


def prose(points, go_to):
    """Show points as paragraphs.

    Arguments:
    points -- a list of Point
    go_to -- shows a sentence in the paper: go_to(text, page)

    Returns:
    A label.
    """
    parts, paragraphs = runs(points), []
    for i, (text, source, opens) in enumerate(parts):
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
        lambda n: go_to(parts[int(n)][1].text, parts[int(n)][1].page)
    )
    return out
