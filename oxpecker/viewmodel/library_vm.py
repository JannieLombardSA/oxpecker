"""VIEW-MODEL: what the library page can do."""

from pathlib import Path

from PyQt6.QtCore import QObject, pyqtSignal

from ..model import categories, imports
from ..model.findings import Level
from ..model.review import paper_key
from ..model.words import say

WAYS = categories.WAYS  # how the library can be divided
FEW = 15  # a library this small starts with all its groups open


class LibraryViewModel(QObject):
    """The library in groups, with a search and a filter."""

    changed = pyqtSignal()  # draw the groups again

    def __init__(self, app, projects):
        """Start with all papers.

        Arguments:
        app -- the AppViewModel
        projects -- the ProjectsViewModel
        """
        super().__init__()
        self.app, self.projects = app, projects
        self.words, self.filter = "", "all"
        self.ticked = set()

    @property
    def way(self):
        """Return how the papers are divided, one of categories.WAYS."""
        way = self.app.store.settings["group_by"]
        return way if way in categories.WAYS else categories.WAYS[0]

    def set_way(self, way):
        """Divide the papers in another way.

        Arguments:
        way -- one of categories.WAYS
        """
        self.app.store.save_settings(group_by=way)
        self.changed.emit()

    def total(self):
        """Return how many papers there are in the library."""
        return len(self.app.store.library())

    def entries(self):
        """Return the entries that fit the search and the filter."""
        out = []
        for e in self.app.store.library():
            p = e.paper
            text = f"{p['title']} {' '.join(p['authors'])} {p['journal']}"
            warned = e.report and e.report.level >= Level.CAUTION
            fits = {
                "all": True,
                "pdf": bool(e.pdf),
                "no_pdf": not e.pdf,
                "warned": bool(warned),
            }
            if self.words.lower() in text.lower() and fits[self.filter]:
                out.append(e)
        return out

    def groups(self):
        """Return a list of (name, entries)."""
        inside = {}
        for _, name, keys in self.projects.members():
            for key in keys:
                inside.setdefault(key, []).append(name)
        own = self.app.store.categories()
        return categories.group(self.entries(), self.way, own, inside)

    def is_open(self, name):
        """Return True if a group must be shown open.

        Arguments:
        name -- the name of the group
        """
        if self.words or self.filter != "all":
            return True  # the person is looking for something
        saved = self.app.store.settings["groups"].get(f"{self.way}:{name}")
        return self.total() <= FEW if saved is None else saved

    def set_open(self, name, on):
        """Remember that a group was opened or closed.

        Arguments:
        name -- the name of the group
        on -- True if it is open now
        """
        groups = dict(self.app.store.settings["groups"])
        groups[f"{self.way}:{name}"] = on
        self.app.store.save_settings(groups=groups)

    # ---- the ticked papers ----
    def tick(self, keys, on):
        """Tick papers, or take the ticks away.

        Arguments:
        keys -- the keys of the papers
        on -- True to tick them
        """
        self.ticked = (
            self.ticked | set(keys) if on else self.ticked - set(keys)
        )

    def chosen(self):
        """Return the paper dictionaries that are ticked."""
        library = self.app.store.library()
        return [e.paper for e in library if e.key in self.ticked]

    def to_export(self):
        """Return the papers that are ticked, or all if none is ticked."""
        return [
            e.paper
            for e in self.entries()
            if not self.ticked or e.key in self.ticked
        ]

    def bring_in(self, path):
        """Put the papers of a reference list in the library.

        Arguments:
        path -- a file from Zotero, Scopus and others

        Returns:
        (message, went well).
        """
        path, store = Path(path), self.app.store
        try:
            papers = imports.read(path, path.stem)
        except (ValueError, OSError) as e:
            return str(e), False
        new, pdfs, before = {}, {}, self.total()
        for paper in papers:
            key = paper_key(paper)
            if store.entry(key):
                store.put_back(key)  # what the app knows of it is better
                continue
            pdf = imports.pdf_of(paper, path.parent)
            paper.pop("file", None)
            new[key] = paper
            if pdf:
                pdfs[key] = str(pdf)
        store.keep_all(new.values(), pdfs)
        self.changed.emit()
        added = self.total() - before
        return (
            say("library.imported", n=len(papers), new=added, pdfs=len(pdfs)),
            True,
        )

    # ---- papers of an older version ----
    def old_count(self):
        """Return how many papers an older version added by itself."""
        return self.app.store.old_count()

    def settle_old(self, keep):
        """Keep those papers, or take them out.

        Arguments:
        keep -- True to keep them
        """
        self.app.store.settle_old(keep)

    # ---- categories ----
    def category_names(self):
        """Return the names of all categories, to choose from."""
        own = self.app.store.categories()
        library = self.app.store.library()
        named = categories.group(library, "subject", own, {})
        return [name for name, _ in named if name]

    def move(self, name, keys=None):
        """Put papers in a category.

        Arguments:
        name -- the category, or an empty text to let the app choose again
        keys -- the papers, or None for those that are ticked
        """
        self.app.store.set_category(keys or self.ticked, name.strip())
        self.ticked = set()
        self.changed.emit()
