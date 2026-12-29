"""MODEL: write a paper as one flowing page, for easy reading."""

import hashlib
import json
from dataclasses import asdict
from html import escape
from pathlib import Path

from . import layout
from .words import say

VERSION = 4  # raise this when layout.py finds other things than before
# The HTML around each kind of block
_AROUND = {
    "title": "<h1>{}</h1>",
    "head": "<h2>{}</h2>",
    "sub": "<h3>{}</h3>",
    "text": "<p>{}</p>",
    "small": "<p class='small'>{}</p>",
    "caption": "<p class='caption'>{}</p>",
}


def _folder(path, store):
    """Return the folder for one paper. Another one if its PDF changes.

    Arguments:
    path -- the PDF
    store -- the folder for what was worked out
    """
    facts = Path(path).stat()
    name = f"{path}|{facts.st_size}|{facts.st_mtime}|{VERSION}"
    return Path(store) / hashlib.sha256(name.encode()).hexdigest()[:20]


def is_ready(path, store):
    """Return True if a paper was worked out before.

    Arguments:
    path -- the PDF
    store -- the folder for what was worked out
    """
    return (_folder(path, store) / "blocks.json").exists()


def prepare(path, store):
    """Work out a paper, or fetch what was worked out before.

    Arguments:
    path -- the PDF
    store -- the folder for what was worked out

    Returns:
    (blocks, folder): a list of Block, and the folder with their pictures,
    which are called "0.png", "1.png" and so on.
    """
    folder = _folder(path, store)
    file = folder / "blocks.json"
    try:
        saved = json.loads(file.read_text("utf-8"))
        return [layout.Block(**b) for b in saved], folder
    except (OSError, ValueError, TypeError):
        pass  # not worked out before, or by another version
    blocks = layout.analyse(path)
    folder.mkdir(parents=True, exist_ok=True)
    for i, b in enumerate(blocks):
        if b.kind == "picture":
            (folder / f"{i}.png").write_bytes(
                layout.cut_out(path, b.page, b.box)
            )
    file.write_text(json.dumps([asdict(b) for b in blocks]), "utf-8")
    return blocks, folder


def to_text(blocks):
    """Return the text of a paper in the order in which it is read.

    Arguments:
    blocks -- from prepare()

    Returns:
    Text with a form feed after each page, as pdftotext gives it, but
    without running titles, page numbers, figures and tables.
    """
    pages = {b.page: [] for b in blocks}
    for b in blocks:
        if b.kind not in ("picture", "caption"):
            pages[b.page].append(b.text)
    last = max(pages, default=0)
    return "\f".join("\n\n".join(pages.get(n, [])) for n in range(1, last + 1))


def to_html(blocks, sizes, room):
    """Write the paper for the easy-reading view.

    Arguments:
    blocks -- from prepare()
    sizes -- for each number of a block with a picture, its width and height
        in pixels
    room -- how wide a picture may be, in pixels

    Returns:
    HTML. A picture has the address "picture:3", and so has the link around
    it. Every page of the paper starts with an anchor, "page4".
    """
    out, page = [], 0
    for i, b in enumerate(blocks):
        mark = ""
        if b.page != page:
            page = b.page
            mark = f"<a name='page{page}'></a>"
        if b.kind != "picture":
            out.append(_AROUND[b.kind].format(mark + b.html))
            continue
        wide = sizes.get(i, (0, 0))[0]
        if wide:
            # As wide as on paper, but never wider than the text.
            shown = min(room, round((b.box[2] - b.box[0]) * 1.7))
            out.append(
                f"<p class='picture'>{mark}<a href='picture:{i}'>"
                f"<img src='picture:{i}' width='{shown}' "
                f"alt='{escape(say('reader.picture'))}'></a></p>"
            )
    return "".join(out)
