"""VIEW-MODEL: where every note comes from, and how to cite it."""

from html import escape

from ..model import page_numbers, projects, references, word_file
from ..model.words import say
from .sections_vm import ALL


class CitesViewModel:
    """Citations for the notes and quotes of the open project."""

    def __init__(self, project):
        """Start without anything worked out.

        Arguments:
        project -- the ProjectsViewModel
        """
        self.project = project
        self.start()

    def start(self):
        """Forget what was worked out, because another project was opened."""
        self._numbers = {}  # (paper, page of the file) -> printed number
        self._made = {}  # what was asked -> what the style gave

    # ---- pages ----
    def printed(self, key, page):
        """Return the number that is printed on a page, or an empty text.

        Arguments:
        key -- the paper's key
        page -- the place of the page in the file, from 1
        """
        if (key, page) not in self._numbers:
            facts = self.sources().get(key, {})
            text = self.project.app.store.full_text(key)
            self._numbers[key, page] = (
                page_numbers.printed(text, page, facts.get("page", ""))
                if text
                else ""
            )
        return self._numbers[key, page]

    def page_of(self, item):
        """Return the page to cite for a note or quote, or an empty text.

        Arguments:
        item -- the note or quote. A number that the person typed in goes
            before the one that the app found.
        """
        if item.get("printed"):
            return item["printed"]
        page = item.get("page")
        return self.printed(item["key"], page) if page else ""

    def is_unsure(self, item):
        """Return True if the page is known in the file, but not in print.

        Arguments:
        item -- the note or quote
        """
        return bool(item.get("page")) and not self.page_of(item)

    def set_page(self, note_id, number):
        """Save the page number that the person read in the paper.

        Arguments:
        note_id -- the name of the note
        number -- what is printed there; an empty text brings back what the
            app found
        """
        for n in self.project.data["notes"]:
            if n["id"] == note_id:
                n["printed"] = number.strip()
        self.project.save()
        self.project.changed.emit()

    # ---- sources ----
    def sources(self):
        """Return the facts of everything that a note can come from.

        Returns:
        A dictionary: key -> CSL-JSON. A paper that was taken out of the
        project is still there if a note quotes it.
        """
        vm = self.project
        out = {key: facts for key, (_, facts) in vm.papers.items()}
        for n in vm.data["notes"]:
            key = n.get("key")
            if not key or key in out:
                continue
            entry = vm.app.store.entry(key)
            if key in vm.data["kept"]:
                out[key] = vm.data["kept"][key]
            elif entry and entry.paper:
                out[key] = references.from_paper(entry.paper)
        return out

    def _write(self, facts, wanted):
        """Write references and citations in the style of the project.

        Arguments:
        facts -- key -> CSL-JSON
        wanted -- (key, page) pairs to make a citation for

        Returns:
        (key -> reference, pair -> citation), as HTML. Without the style
        files, or with a damaged style, it is a plain author, year and page.
        """
        style = self.project.data["style"]
        wanted = list(dict.fromkeys(wanted))
        asked = repr((style, facts, wanted))
        if asked in self._made:
            return self._made[asked]
        listed, cited = {}, {}
        try:
            if facts and references.installed():
                made, texts = self.project.citations.write(
                    style, facts, wanted
                )
                listed = {k: references.tidy(html) for k, html in made}
                cited = dict(zip(wanted, texts))
        except ValueError:
            listed = {}  # the plain form below is better than nothing
        for key, page in wanted:
            if not cited.get((key, page)):
                name = projects.cite_short(facts[key])
                where = f", {say('summary.page', n=page)}" if page else ""
                cited[key, page] = f"({escape(name + where)})"
        for key, one in facts.items():
            if key not in listed:
                name = f"{projects.cite_short(one)}. {one.get('title', '')}"
                listed[key] = escape(name)
        self._made = {asked: (listed, cited)}  # only the last one is needed
        return listed, cited

    def for_notes(self, notes):
        """Work out where notes come from.

        Arguments:
        notes -- notes of the project

        Returns:
        A dictionary: name of the note -> (citation, reference), as HTML.
        Notes that are not about a paper are left out.
        """
        facts = self.sources()
        mine = [n for n in notes if n.get("key") in facts]
        pairs = [(n["key"], self.page_of(n)) for n in mine]
        used = {key: facts[key] for key, _ in pairs}
        listed, cited = self._write(used, pairs)
        return {
            n["id"]: (cited[pair], listed[pair[0]])
            for n, pair in zip(mine, pairs)
        }

    def second_hand(self, note):
        """Return the studies of others that a quote reports.

        Arguments:
        note -- the note

        Returns:
        A list such as ["Clark et al. 2005"]. Only a paper's own words are
        looked at.
        """
        facts = self.sources().get(note.get("key"))
        if note["kind"] != projects.PAPER or not facts:
            return []
        return projects.second_hand(note["text"], facts)

    # ---- documents ----
    def document(self, parts, section=ALL):
        """Write the project, or a section of it, as a document.

        Arguments:
        parts -- "statements" and "notes", or one of them
        section -- the section, or ALL

        Returns:
        HTML. With notes alone, only the works that they cite are listed.
        """
        vm, facts = self.project, self.sources()
        places = vm.sections
        items = []
        for kind in parts:
            for item in vm.data[kind]:
                if section in (ALL, places.of(item)):
                    items += item.get("evidence", [item])
        items = [i for i in items if i.get("key") in facts]
        used = {i["key"] for i in items}
        if "statements" in parts and section == ALL:
            used |= set(vm.papers)
        pairs = [(i["key"], self.page_of(i)) for i in items]
        listed, cited = self._write({k: facts[k] for k in used}, pairs)

        def cite(item):
            """Return the citation for a note or quote.

            Arguments:
            item -- the note or quote
            """
            if item.get("key") not in facts:
                return ""
            return cited[item["key"], self.page_of(item)]

        return projects.written(
            vm.data,
            facts,
            cite,
            "".join(f"<p>{html}</p>" for html in listed.values()),
            parts,
            section,
        )

    @staticmethod
    def heading_sizes():
        """Return the sizes of the headings of a document, as a style sheet."""
        return word_file.heading_sizes()

    @staticmethod
    def save_word(path, html):
        """Save a document for Word.

        Arguments:
        path -- where to save it
        html -- the document

        Returns:
        True if it was saved.
        """
        try:
            word_file.write(path, html)
        except OSError:
            return False
        return True
