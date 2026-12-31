"""VIEW-MODEL: what the projects page can do."""

from PyQt6.QtCore import QObject, pyqtSignal

from ..model import filing, projects, references, sections, summary
from ..model.net import NetError
from ..model.review import paper_key
from ..model.words import count, raw, say
from .citations import Citations
from .cites_vm import CitesViewModel
from .removal import Removal
from .sections_vm import SectionsViewModel

MINE, AI, PAPER = projects.MINE, projects.AI, projects.PAPER
FOR, AGAINST = projects.FOR, projects.AGAINST


class ProjectsViewModel(QObject):
    """One open project, and what can be done with it."""

    changed = pyqtSignal()  # draw the open project again
    listed = pyqtSignal()  # draw the list of projects again

    def __init__(self, app):
        """Start without an open project.

        Arguments:
        app -- the AppViewModel
        """
        super().__init__()
        self.app = app
        self.store = projects.ProjectStore(app.store.db)
        self.citations = Citations()
        self.id, self.data, self.papers = None, None, {}
        self.offers = {}  # statement -> sentences that may fit
        self.sections = SectionsViewModel(self)
        self.cites = CitesViewModel(self)
        app.data_changed.connect(self._again)

    # ---- the list ----
    def names(self):
        """Return (id, name) of every project, newest first."""
        return [(i, data["name"]) for i, _, data in self.store.all()]

    def choices(self):
        """Return the projects to save something in, newest first.

        Returns:
        A list of (id, name, its sections). The sections are (id, name)
        pairs that end with "not sorted", or an empty list.
        """
        out = []
        for i, _, data in self.store.all():
            pairs = [(s["id"], s["name"]) for s in data["sections"]]
            if pairs:
                pairs.append((sections.NONE, say("section.none")))
            out.append((i, data["name"], pairs))
        return out

    def members(self):
        """Return (id, name, keys of its papers) of every project."""
        return [
            (i, name, list(self.store.papers(i))) for i, name in self.names()
        ]

    def overview(self):
        """Return what the list of projects shows.

        Returns:
        A list of (number, name, question, what is in it, last change).
        """
        out = []
        for number, changed, data in self.store.all():
            about = (
                count("project.n_papers", len(self.store.papers(number))),
                count("project.n_notes", len(data["notes"])),
                count("project.n_statements", len(data["statements"])),
            )
            when = say("guided.changed", when=changed[:10])
            what = " \u00b7 ".join(about)
            out.append((number, data["name"], data["question"], what, when))
        return out

    def removal(self, number):
        """Return what goes if a project is deleted.

        Arguments:
        number -- its number

        Returns:
        A Removal. The papers stay in the library.
        """
        name = dict(self.names())[number]
        others = [n for i, n in self.names() if i != number]
        place = filing.own_place(
            self.app.folder, filing.PROJECTS, name, others
        )

        def forget():
            """Delete it. Documents that belonged to it stay."""
            self.store.delete(number)
            self.app.store.leave_project(number)
            self.listed.emit()

        return Removal(name, forget, raw("remove.project"), place)

    def close(self):
        """Leave the open project, to show the list."""
        self.id = None

    def create(self, name):
        """Start a project and open it.

        Arguments:
        name -- what the person calls it

        Returns:
        Its number.
        """
        number = self.store.create(name)
        self.listed.emit()
        return number

    def open(self, number):
        """Open a project.

        Arguments:
        number -- its number
        """
        self.id, self.offers = number, {}
        self.sections.start()
        self.cites.start()
        self.reload()

    def _again(self):
        """Read the open project again if there is one."""
        if self.id is not None:
            self.reload()

    def reload(self):
        """Read the open project again."""
        self.data = self.store.load(self.id)
        self.papers = self.store.papers(self.id)
        self.changed.emit()

    def save(self, **values):
        """Change parts of the open project.

        Arguments:
        values -- the parts to change, by name
        """
        self.data.update(values)
        self.store.save(self.id, self.data)

    # ---- papers ----
    def name_of(self, key, page=0):
        """Return a short name for a paper, such as "Smit 2005, page 3".

        Arguments:
        key -- the paper's key
        page -- the page, or 0
        """
        name = projects.cite_short(self.papers[key][1])
        if not page:
            return name
        printed = self.cites.printed(key, page)
        words = "summary.page" if printed else "cite.file_page"
        return f"{name}, {say(words, n=printed or page)}"

    def has_pdf(self, key):
        """Return True if a paper can be read.

        Arguments:
        key -- the paper's key
        """
        entry = self.app.store.entry(key)
        return bool(entry and entry.pdf)

    @staticmethod
    def has_page(key):
        """Return True if there is more to show about a source.

        Arguments:
        key -- its key; a source that was typed in begins with "own:"
        """
        return not key.startswith("own:")

    def add_papers(self, number, papers, section=""):
        """Put papers in a project, and look up their exact details.

        Arguments:
        number -- the project
        papers -- paper dictionaries
        section -- the section they go in, or an empty text
        """
        for p in papers:
            facts = references.from_paper(p)
            self.store.add(number, paper_key(p), p, facts)
        if section:
            data = self.store.load(number)
            for p in papers:
                have = data["paper_sections"].setdefault(paper_key(p), [])
                if section not in have:
                    have.append(section)
            self.store.save(number, data)
        if number == self.id:
            self.reload()
        sources = self.app.sources
        wanted = [(paper_key(p), p["doi"]) for p in papers if p["doi"]]

        def work(job):
            """Ask Crossref about each paper.

            Arguments:
            job -- the running Job

            Returns:
            A generator of (key, facts).
            """
            for key, doi in wanted:
                if job.stop:
                    return
                try:
                    record = sources.crossref(doi)
                except NetError:
                    continue  # the first details stay
                yield key, references.from_crossref(record)

        self.app.jobs.start(
            "papers", work, lambda got: self._better(number, *got)
        )

    def _better(self, number, key, facts):
        """Use the details that the publisher gave.

        Arguments:
        number -- the project
        key -- the paper's key
        facts -- its CSL-JSON from Crossref
        """
        there = self.store.papers(number)
        if key in there:
            merged = references.better(facts, there[key][1])
            self.store.set_facts(number, key, merged)
            if number == self.id:
                self.reload()

    def add_source(self, facts):
        """Add a source that is not in any database, such as a book.

        Arguments:
        facts -- its CSL-JSON
        """
        key = f"own:{projects.new_id()}"
        paper = {
            "id": key,
            "doi": facts.get("DOI", ""),
            "title": facts["title"],
            "abstract": "",
            "authors": [
                f"{a.get('given', '')} {a['family']}".strip()
                for a in facts.get("author", [])
            ],
            "year": references.year_of(facts),
            "journal": facts.get("container-title")
            or facts.get("publisher", ""),
            "type": facts["type"],
            "status": "",
            "cited": 0,
            "free": False,
            "pdfs": [],
            "page": "",
            "copy": "",
            "sources": [],
        }
        self.store.add(self.id, key, paper, facts)
        self.reload()

    def set_facts(self, key, facts):
        """Correct the details of a source.

        Arguments:
        key -- the paper's key
        facts -- its CSL-JSON
        """
        self.store.set_facts(self.id, key, facts)
        self.reload()

    def remove_paper(self, key):
        """Take a paper out of the project. It stays in the library.

        Arguments:
        key -- the paper's key
        """
        used = [n for n in self.data["notes"] if n.get("key") == key]
        if used:
            # A quote must be able to say where it comes from.
            kept = {**self.data["kept"], key: self.papers[key][1]}
            self.save(kept=kept)
        self.store.remove(self.id, key)
        self.reload()

    # ---- notes ----
    def add_note(
        self, kind, text, paper=None, page=0, number=None, section=""
    ):
        """Add a note.

        Arguments:
        kind -- projects.MINE, AI or PAPER
        text -- the note
        paper -- the paper it is about, or None
        page -- the page of a quote, or 0
        number -- the project, or None for the open one
        section -- the section it goes in, or an empty text
        """
        number = number or self.id
        data = self.store.load(number)
        note = {
            "id": projects.new_id(),
            "kind": kind,
            "text": text.strip(),
            "key": paper_key(paper) if paper else "",
            "page": page,
            "section": section,
        }
        data["notes"] = [note] + data["notes"]
        self.store.save(number, data)
        if paper:
            self.add_papers(number, [paper])
        elif number == self.id:
            self.reload()

    def change_note(self, note_id, text):
        """Change the text of a note.

        Arguments:
        note_id -- its name
        text -- the new text; an empty text removes the note
        """
        notes = self.data["notes"]
        if text.strip():
            for n in notes:
                if n["id"] == note_id:
                    n["text"] = text.strip()
        else:
            notes = [n for n in notes if n["id"] != note_id]
        self.save(notes=notes)
        self.changed.emit()

    # ---- statements ----
    def add_statement(self, text):
        """Add a statement.

        Arguments:
        text -- what the person wants to say
        """
        one = {
            "id": projects.new_id(),
            "text": text.strip(),
            "evidence": [],
            "section": self.sections.for_new,
        }
        self.save(statements=self.data["statements"] + [one])
        self.changed.emit()

    def change_statement(self, statement_id, text):
        """Change or remove a statement.

        Arguments:
        statement_id -- its name
        text -- the new text; an empty text removes it
        """
        out = []
        for s in self.data["statements"]:
            if s["id"] == statement_id:
                if not text.strip():
                    continue
                s["text"] = text.strip()
            out.append(s)
        self.save(statements=out)
        self.changed.emit()

    def add_evidence(self, statement_id, key, page, quote, side):
        """Hang a sentence of a paper under a statement.

        Arguments:
        statement_id -- the statement
        key -- the paper's key
        page -- the page the sentence stands on, or 0
        quote -- the sentence, word for word
        side -- projects.FOR or AGAINST
        """
        for s in self.data["statements"]:
            if s["id"] == statement_id:
                s["evidence"].append(
                    {
                        "id": projects.new_id(),
                        "key": key,
                        "page": page,
                        "quote": quote,
                        "side": side,
                    }
                )
        self.save()
        self.changed.emit()

    def drop_evidence(self, statement_id, evidence_id):
        """Take a sentence away from a statement.

        Arguments:
        statement_id -- the statement
        evidence_id -- the sentence
        """
        for s in self.data["statements"]:
            if s["id"] == statement_id:
                s["evidence"] = [
                    e for e in s["evidence"] if e["id"] != evidence_id
                ]
        self.save()
        self.changed.emit()

    def health(self, statement):
        """Return how well a statement stands.

        Arguments:
        statement -- the statement

        Returns:
        A list of (tone, words).
        """
        reports = {}
        for key in self.papers:
            entry = self.app.store.entry(key)
            reports[key] = entry.report if entry else None
        return projects.health(statement, self.papers, reports)

    def evidence(self, statement, side):
        """Return the sentences on one side of a statement.

        Arguments:
        statement -- the statement
        side -- FOR or AGAINST
        """
        return [
            e
            for e in statement["evidence"]
            if e["side"] == side and e["key"] in self.papers
        ]

    def quotes(self, statement):
        """Return the saved quotes that a statement does not use yet.

        Only a paper's own words can be evidence. A summary by the model
        can't.

        Arguments:
        statement -- the statement
        """
        have = {e["quote"] for e in statement["evidence"]}
        return [
            n
            for n in self.data["notes"]
            if n["kind"] == PAPER
            and n["key"] in self.papers
            and n["text"] not in have
        ]

    def unused(self):
        """Return the names of papers that no statement uses yet."""
        if not self.data["statements"]:
            return []
        left = projects.unused(self.data, self.papers)
        return [self.name_of(key) for key in left]

    def offered(self, statement):
        """Return the sentences that were found and may fit.

        Arguments:
        statement -- the statement

        Returns:
        A list of (key, page, sentence).
        """
        found = self.offers.get(statement["id"], [])
        return [one for one in found if one[0] in self.papers]

    def judge(self, statement, one, side):
        """Use a sentence that was found, or put it aside.

        Arguments:
        statement -- the statement
        one -- (key, page, sentence)
        side -- FOR, AGAINST, or an empty text for not relevant
        """
        name = statement["id"]
        self.offers[name] = [o for o in self.offers[name] if o != one]
        if side:
            self.add_evidence(name, *one, side)
        else:
            self.changed.emit()

    def _looked(self, name, found):
        """Offer the sentences that may fit.

        Arguments:
        name -- the name of the statement
        found -- a list of (key, page, sentence)
        """
        self.offers[name] = found
        if not found:
            self.app.told.emit(say("project.found_nothing"))
        self.changed.emit()

    def look(self, statement):
        """Look in the papers of the project for sentences that may fit.

        Arguments:
        statement -- the statement. The app only compares words. Whether a
            sentence supports or contradicts it, the person decides.
        """
        texts, sentences = [], self.app.model.sentences
        have = {(e["key"], e["quote"]) for e in statement["evidence"]}
        for key in self.papers:
            entry = self.app.store.entry(key)
            if entry and entry.pdf:
                texts.append((key, entry.pdf))

        def work(_job):
            """Read the papers and choose the closest sentences.

            Arguments:
            _job -- the running Job, which is not needed

            Returns:
            A generator of one list: (key, page, sentence).
            """
            out = []
            for key, path in texts:
                found = sentences(path)
                for s in summary.closest(statement["text"], found, 4):
                    if (key, s.text) not in have:
                        out.append((key, s.page, s.text))
            yield out

        self.app.told.emit(say("project.looking"))
        self.app.jobs.start(
            "papers", work, lambda got: self._looked(statement["id"], got)
        )

    # ---- references ----
    def styles(self, words):
        """Return the citation styles that fit what was typed.

        Arguments:
        words -- what was typed; without words the usual ones are given

        Returns:
        A list of Style. The style in use is always among the usual ones.
        """
        return references.offered(words, self.data["style"])

    def written(self):
        """Return every reference with its citation for in the text.

        Returns:
        A list of (key, reference, citation, what is missing in it).
        """
        keys = list(self.papers)
        listed, cited = self.references([(k, 0) for k in keys])
        cited = dict(zip(keys, cited))
        return [
            (
                key,
                references.tidy(html),
                cited[key],
                references.problems(self.papers[key][1]),
            )
            for key, html in listed
        ]

    def references(self, wanted=()):
        """Write the references of the project in its style.

        Arguments:
        wanted -- (key, page) pairs to make a citation in the text for

        Returns:
        (list, citations), as in Citations.write().
        """
        facts = {key: f for key, (_, f) in self.papers.items()}
        if not facts or not references.installed():
            return [], ["" for _ in wanted]
        return self.citations.write(self.data["style"], facts, wanted)

    def references_html(self):
        """Return the reference list as one HTML text."""
        written, _ = self.references()
        return "".join(
            f"<p>{references.tidy(html)}</p>" for _, html in written
        )

    def ready(self):
        """Return an empty text, or why references can't be written."""
        return "" if references.installed() else say("refs.not_installed")
