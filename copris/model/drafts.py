"""MODEL: the fixed places of the documents that the person writes.

    05_Writing/Bush-clearing/2026-12-31_Bush-clearing_v01.docx
    05_Writing/Bush-clearing/2026-12-31_Bush-clearing_v01_Finished.docx
    05_Writing/Bush-clearing/2026-12-31_Bush-clearing_v01.pdf
    05_Writing/Bush-clearing/Earlier-versions/..._v01_20261231-140500.docx

Each document has a folder, with everything that is made from it. A document
that the person opened from somewhere else stays there, but its earlier
versions are kept here too, so there is one place to look.
"""

import glob
import hashlib
import re
from datetime import date, datetime
from pathlib import Path

from . import filing

VERSIONS = "Earlier-versions"
FINISHED = "Finished"
MADE = (".pdf", ".odt", ".doc")  # kinds of copies that the app makes
STAMP = "%Y%m%d-%H%M%S"
_STAMPED = "????????-??????"
# Up to 1.15 documents were in "Writing", beside the folder of the app, and
# their earlier versions in "versions", among the data of the app.
OLD_PLACE, OLD_VERSIONS = "Writing", "versions"
_OLD_FINISHED = " - finished"
DOCUMENT, COPY = "document", "copy"  # kinds of Move


def place(root):
    """Return the folder for everything that is written.

    Arguments:
    root -- the folder of the app
    """
    return Path(root) / filing.WRITING


def is_filed(root, path):
    """Return True if a document is in the folder of the app.

    Arguments:
    root -- the folder of the app
    path -- the document
    """
    return place(root) in Path(path).parents


def new_path(root, title, day=None):
    """Return where a new document goes.

    Arguments:
    root -- the folder of the app
    title -- what the person calls it
    day -- the date for its name, or None for today
    """
    name = filing.clean(title) or filing.say("filing.no_title")
    return filing.dated(place(root) / name, [name], ".docx", day)


def next_path(path):
    """Return the name of the next version of a document.

    Arguments:
    path -- the document

    Returns:
    "..._v02.docx" for "..._v01.docx", or the first that is free after it.
    """
    path = Path(path)
    m = re.fullmatch(r"(.+_v)(\d+)", path.stem)  # its name, and its number
    if not m:
        return filing.free(path)
    n = int(m[2]) + 1
    while (out := path.with_name(f"{m[1]}{n:02d}{path.suffix}")).exists():
        n += 1
    return out


def _code(path):
    """Return a few letters that belong to one path only.

    Arguments:
    path -- the path
    """
    return hashlib.sha256(str(path).encode()).hexdigest()[:8]


def versions_folder(root, path):
    """Return where the earlier versions of a document are kept.

    Arguments:
    root -- the folder of the app
    path -- the document
    """
    path = Path(path)
    if is_filed(root, path):
        return path.parent / VERSIONS
    # Two documents elsewhere can have one name: the code keeps them apart.
    name = f"{filing.clean(path.stem)}-{_code(path)}"
    return place(root) / name / VERSIONS


def version_path(root, path, when):
    """Return the file for an earlier version.

    Arguments:
    root -- the folder of the app
    path -- the document
    when -- its date and time
    """
    name = f"{Path(path).stem}_{when.strftime(STAMP)}.docx"
    return versions_folder(root, path) / name


def _old_versions(data, path):
    """Return where versions up to 1.15 kept the earlier versions.

    Arguments:
    data -- the folder with the library
    path -- the document
    """
    path = Path(path)
    return Path(data) / OLD_VERSIONS / f"{path.stem}-{_code(path)}"


def versions(root, data, path):
    """Return the earlier versions of a document.

    Arguments:
    root -- the folder of the app
    data -- the folder with the library
    path -- the document

    Returns:
    A list of (when, file), newest first.
    """
    name = f"{glob.escape(Path(path).stem)}_{_STAMPED}.docx"
    files = list(versions_folder(root, path).glob(name))
    files += _old_versions(data, path).glob(f"{_STAMPED}.docx")
    dated = [(datetime.strptime(f.stem[-15:], STAMP), f) for f in files]
    return sorted(dated, reverse=True)


def finished_path(path):
    """Return the name for a finished copy of a document.

    Arguments:
    path -- the document
    """
    path = Path(path)
    return filing.free(path.with_name(f"{path.stem}_{FINISHED}.docx"))


def copies(root, path):
    """Return what was made from a document: finished copies and PDFs.

    Arguments:
    root -- the folder of the app
    path -- the document

    Returns:
    A list of files. For a document elsewhere only the finished copies: a
    PDF beside it can be from the person.
    """
    path = Path(path)
    name = glob.escape(path.stem)
    # "-2" is what a second finished copy ends in.
    out = sorted(path.parent.glob(f"{name}_{FINISHED}*.docx"))
    if is_filed(root, path):
        for ending in MADE:
            out += sorted(path.parent.glob(f"{name}{ending}"))
            out += sorted(path.parent.glob(f"{name}_{FINISHED}*{ending}"))
    return out


def _is_document(path):
    """Return True for a document, and False for a copy or a lock file.

    Arguments:
    path -- a .docx file
    """
    copy = f"_{FINISHED}" in path.stem or _OLD_FINISHED in path.stem
    return not copy and not path.name.startswith((".", "~"))


def found(root):
    """Return every document in the folder of the app, and in the old place.

    Arguments:
    root -- the folder of the app
    """
    here = place(root)
    files = [*here.glob("*.docx"), *here.glob("*/*.docx"), *old_ones(root)]
    return [f for f in files if _is_document(f)]


def old_ones(root):
    """Return the documents that are still in the place used up to 1.15.

    Arguments:
    root -- the folder of the app
    """
    old = Path(root).parent / OLD_PLACE
    return sorted(f for f in old.glob("*.docx") if _is_document(f))


def _move(kind, old, new):
    """Return a Move of something that was written.

    Arguments:
    kind -- DOCUMENT or COPY
    old, new -- the paths
    """
    return filing.Move("", str(old), str(new), kind=kind)


def plan(root, data, known):
    """Work out what must move to its proper place. Nothing moves.

    Arguments:
    root -- the folder of the app
    data -- the folder with the library
    known -- the paths of the documents on the list

    Returns:
    A list of Move. Documents that the person opened from elsewhere stay.
    """
    out, taken, seen = [], set(), set()
    before = old_ones(root)
    for old in before:
        day = date.fromtimestamp(old.stat().st_mtime)
        new = new_path(root, old.stem, day)
        while new in taken:
            new = _after(new)
        taken.add(new)
        out.append(_move(DOCUMENT, old, new))
        for ending in MADE:
            made = old.with_suffix(ending)
            if made.exists():
                out.append(_move(COPY, made, new.with_suffix(ending)))
        name = f"{glob.escape(old.stem + _OLD_FINISHED)}*.docx"
        for i, made in enumerate(sorted(old.parent.glob(name))):
            more = f"-{i + 1}" if i else ""
            to = new.with_name(f"{new.stem}_{FINISHED}{more}.docx")
            out.append(_move(COPY, made, to))
        out += _versions_of(root, data, old, new, seen)
    for path in map(Path, known):
        if path not in before:
            out += _versions_of(root, data, path, path, seen)
    # What is left belongs to documents that were taken off the list.
    for folder in sorted((Path(data) / OLD_VERSIONS).glob("*")):
        if folder.is_dir() and folder not in seen:
            for file in sorted(folder.glob("*.docx")):
                to = place(root) / folder.name / VERSIONS / file.name
                out.append(_move(COPY, file, to))
    return out


def _after(path):
    """Return the next version of a name, also if no file has it.

    Arguments:
    path -- a path that ends in "_v01.docx" or the like
    """
    head, _, n = path.stem.rpartition("_v")
    return path.with_name(f"{head}_v{int(n) + 1:02d}{path.suffix}")


def _versions_of(root, data, old, new, seen):
    """Return the Moves for the earlier versions of one document.

    Arguments:
    root -- the folder of the app
    data -- the folder with the library
    old, new -- where the document is, and where it goes
    seen -- the folders that were dealt with. This one is added.
    """
    folder = _old_versions(data, old)
    seen.add(folder)
    return [
        _move(
            COPY,
            f,
            version_path(root, new, datetime.strptime(f.stem, STAMP)),
        )
        for f in sorted(folder.glob(f"{_STAMPED}.docx"))
    ]
