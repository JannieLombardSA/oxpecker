"""VIEW-MODEL: the sections of the open project."""

from ..model import sections
from ..model.words import say

ALL, NONE = sections.ALL, sections.NONE


class SectionsViewModel:
    """Which section is shown, and what stands in each."""

    def __init__(self, project):
        """Start with everything shown.

        Arguments:
        project -- the ProjectsViewModel
        """
        self.project = project
        self.chosen = ALL
        self.ticked = set()  # notes that will be moved together

    def start(self):
        """Show everything, because another project was opened."""
        self.chosen, self.ticked = ALL, set()

    @property
    def list(self):
        """Return the sections as (id, name) pairs, in order."""
        return [(s["id"], s["name"]) for s in self.project.data["sections"]]

    @property
    def places(self):
        """Return where a note can go: every section, and "not sorted"."""
        return [*self.list, (NONE, say("section.none"))]

    @property
    def for_new(self):
        """Return the section for something new: the one that is shown."""
        return self.chosen if self.chosen in dict(self.list) else NONE

    def name(self, section):
        """Return the name of a section.

        Arguments:
        section -- its id, NONE or ALL
        """
        return {**dict(self.places), ALL: say("section.all")}[section]

    def choose(self, section):
        """Show one section.

        Arguments:
        section -- its id, NONE or ALL
        """
        self.chosen, self.ticked = section, set()
        self.project.changed.emit()

    def arrange(self, wanted):
        """Make, rename, order and remove sections.

        Arguments:
        wanted -- a list of (id or an empty text for a new one, name)
        """
        data = self.project.data
        self.project.save(sections=sections.arrange(data, wanted))
        if self.chosen not in {i for i, _ in self.places}:
            self.start()
        self.project.changed.emit()

    def make(self, name):
        """Add a section at the end.

        Arguments:
        name -- its name

        Returns:
        Its id. A section with this name is used if there is one.
        """
        name = " ".join(name.split())
        for one, words in self.list:
            if words.lower() == name.lower():
                return one
        self.arrange([*self.list, ("", name)])
        return self.list[-1][0]

    # ---- what stands where ----
    def _things(self, kind):
        """Return everything of one kind, and how to find its sections.

        Arguments:
        kind -- "papers", "notes" or "statements"
        """
        data = self.project.data
        if kind == "papers":
            keys = list(self.project.papers)
            return keys, lambda key: sections.of_paper(data, key)
        return data[kind], lambda item: [sections.of_note(data, item)]

    def shown(self, kind):
        """Return what is on the page now.

        Arguments:
        kind -- "papers", "notes" or "statements"

        Returns:
        A list of (section, its items).
        """
        items, places = self._things(kind)
        return sections.grouped(self.project.data, items, places, self.chosen)

    def how_many(self, kind, section):
        """Return how many things stand in a section.

        Arguments:
        kind -- "papers", "notes" or "statements"
        section -- its id, NONE or ALL
        """
        items, places = self._things(kind)
        if section == ALL:
            return len(items)
        return sum(section in places(i) for i in items)

    def of(self, item):
        """Return the section of a note or statement, or NONE.

        Arguments:
        item -- the note or statement
        """
        return sections.of_note(self.project.data, item)

    def of_paper(self, key):
        """Return the sections of a paper.

        Arguments:
        key -- the paper's key
        """
        return sections.of_paper(self.project.data, key)

    # ---- moving ----
    def move(self, ids, section):
        """Put notes or statements in a section.

        Arguments:
        ids -- their names
        section -- the section, or NONE
        """
        data = self.project.data
        for item in data["notes"] + data["statements"]:
            if item["id"] in ids:
                item["section"] = section
        self.ticked -= set(ids)
        self.project.save()
        self.project.changed.emit()

    def switch_paper(self, key, section):
        """Put a paper in a section, or take it out if it is there.

        Arguments:
        key -- the paper's key
        section -- the section
        """
        every = dict(self.project.data["paper_sections"])
        have = [s for s in self.of_paper(key) if s != NONE]
        every[key] = (
            [s for s in have if s != section]
            if section in have
            else [*have, section]
        )
        self.project.save(paper_sections=every)
        self.project.changed.emit()

    def tick(self, note, on):
        """Tick a note, to move several at once.

        Arguments:
        note -- its name
        on -- True to tick it
        """
        if on:
            self.ticked.add(note)
        else:
            self.ticked.discard(note)

    def tick_all(self):
        """Tick every note on the page, or none if all were ticked."""
        ids = {n["id"] for _, items in self.shown("notes") for n in items}
        self.ticked = set() if ids <= self.ticked else ids
        self.project.changed.emit()
