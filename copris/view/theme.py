"""VIEW: the look of the app, from one colour file and one style file."""

import json
from pathlib import Path

from PyQt6.QtCore import QByteArray, QSize
from PyQt6.QtGui import QColor, QIcon, QPalette, QPixmap

ROOT = Path(__file__).resolve().parent.parent
_THEME = json.loads((ROOT / "resources" / "theme.json").read_text("utf-8"))
_ICONS = json.loads((ROOT / "data" / "icons.json").read_text("utf-8"))
LINE = _THEME["sizes"]["text_width"]  # widest line of running text, in pixels
_look = {"name": "light"}  # the look in use


def colour(name):
    """Return a colour of the look in use.

    Arguments:
    name -- a name in theme.json, e.g. "accent"

    Returns:
    For example "#2c6a4d".
    """
    return _THEME[_look["name"]][name]


def qcolour(name):
    """Return a colour of the look in use, for things that Qt draws.

    Arguments:
    name -- a name in theme.json
    """
    return QColor(colour(name))


def apply(app, look):
    """Give the whole app a look.

    Arguments:
    app -- the QApplication
    look -- "light" or "dark"
    """
    _look["name"] = look if look in ("light", "dark") else "light"
    style = (ROOT / "resources" / "theme.qss").read_text("utf-8")
    # A style sheet can't give links in a text their colour.
    paint = app.palette()
    paint.setColor(QPalette.ColorRole.Link, QColor(colour("accent")))
    app.setPalette(paint)
    app.setStyleSheet(
        style.format(
            **_THEME["sizes"],
            **_THEME[_look["name"]],
            pictures=(ROOT / "resources").as_posix(),
        )
    )


def icon(name, tone="ink", size=20):
    """Draw an icon in a colour of the look.

    Arguments:
    name -- a name in icons.json
    tone -- a colour name in theme.json
    size -- width and height in pixels

    Returns:
    A QIcon. It is empty if the system can't draw SVG pictures; every
    button also has words, so nothing is lost.
    """
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" '
        f'width="{size * 2}" height="{size * 2}" fill="none" '
        f'stroke="{colour(tone)}" stroke-width="1.8" '
        'stroke-linecap="round" stroke-linejoin="round">'
        f'<path d="{_ICONS[name]}"/></svg>'
    )
    picture = QPixmap()
    picture.loadFromData(QByteArray(svg.encode()), "SVG")
    # Drawn at double size, so it stays sharp on a high-density screen
    picture.setDevicePixelRatio(2)
    return QIcon(picture)


ICON_SIZE = QSize(20, 20)
