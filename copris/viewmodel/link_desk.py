"""VIEW-MODEL: the tools of an assistant that need no window.

They read the library and the projects, and add notes.
"""

from ..model import documents, projects
from ..model.review import paper_key
from ..model.words import say

PER_LIST = 50  # papers in one answer
LONGEST = 40_000  # letters of a paper in one answer
FACTS = ("authors", "year", "journal", "doi", "abstract")


class Desk:
    """Finds what an assistant asks for."""

    def __init__(self, app, projects_vm):
        """Prepare.

        Arguments:
        app -- the AppViewModel
        projects_vm -- the ProjectsViewModel
        """
        self.app, self.projects = app, projects_vm

    @property
    def tools(self):
        """Return the methods of this class by the name of their tool."""
        names = (
            "list_papers",
            "read_paper",
            "list_projects",
            "read_project",
            "add_note",
        )
        return {name: getattr(self, name) for name in names}

    def list_papers(self, words="", start=0):
        """List the papers in the library.

        Arguments:
        words -- words that must all occur
        start -- how many papers to skip

        Returns:
        The list as text.
        """
        wanted = str(words).lower().split()
        found = []
        for entry in self.app.store.library():
            paper = entry.paper
            text = f"{paper.get('title')} {paper.get('authors')} "
            text = f"{text}{paper.get('abstract')}".lower()
            if all(w in text for w in wanted):
                found.append(entry)
        start = max(0, int(start))
        lines = [f"{len(found)} papers, shown from {start + 1}:"]
        for e in found[start : start + PER_LIST]:
            names = e.paper.get("authors") or []
            who = f"{names[0]} et al." if len(names) > 2 else ", ".join(names)
            has = "PDF" if e.pdf else "no PDF"
            lines.append(
                f"- {e.paper['title']} ({who}, {e.paper.get('year')}) "
                f"[{has}] key: {e.key}"
            )
        return "\n".join(lines)

    def _entry(self, key):
        """Return a paper the app knows, or raise ValueError.

        Arguments:
        key -- its key
        """
        entry = self.app.store.entry(key)
        if not entry:
            raise ValueError(f"There is no paper with the key {key}.")
        return entry

    def read_paper(self, key, page=1, pages=3):
        """Read a paper.

        Arguments:
        key -- its key
        page -- the first page
        pages -- how many pages

        Returns:
        What is known about it, and the text of those pages.
        """
        entry = self._entry(key)
        paper = entry.paper
        lines = [f"Title: {paper['title']}"]
        for name in FACTS:
            value = paper.get(name)
            if value:
                text = ", ".join(value) if isinstance(value, list) else value
                lines.append(f"{name.capitalize()}: {text}")
        text = self.app.store.full_text(key)
        if not text and entry.pdf:
            text = documents.read_text(entry.pdf)
        if not text:
            return "\n".join([*lines, "", "There is no text of this paper."])
        every = text.rstrip("\f").split("\f")
        first = max(1, int(page))
        last = min(len(every), first + max(1, int(pages)) - 1)
        lines.append(f"\nPages {first} to {last} of {len(every)}:")
        for number in range(first, last + 1):
            lines.append(f"\n--- page {number} ---\n{every[number - 1]}")
        return "\n".join(lines)[:LONGEST]

    def list_projects(self):
        """List the projects.

        Returns:
        The list as text.
        """
        lines = []
        choices = {i: parts for i, _, parts in self.projects.choices()}
        for number, name, question, about, _ in self.projects.overview():
            lines.append(f"- {number}: {name} ({about})")
            if question:
                lines.append(f"  Question: {question}")
            for one, words in choices.get(number, []):
                lines.append(f"  Section {one}: {words}")
        return "\n".join(lines) or "There are no projects."

    def _data(self, number):
        """Return the content of a project, or raise ValueError.

        Arguments:
        number -- its number
        """
        if int(number) not in [i for i, _ in self.projects.names()]:
            raise ValueError(f"There is no project {number}.")
        return self.projects.store.load(int(number))

    def read_project(self, project):
        """Read a project.

        Arguments:
        project -- its number

        Returns:
        Its papers, notes and statements as text.
        """
        data = self._data(project)
        lines = [f"Project: {data['name']}", f"Question: {data['question']}"]
        lines.append("\nPapers:")
        for key, held in self.projects.store.papers(int(project)).items():
            title = held[0].get("title") or key
            lines.append(f"- {title} (key: {key})")
        lines.append("\nNotes, newest first:")
        for n in data["notes"]:
            about = f", about {n['key']}" if n.get("key") else ""
            page = f", page {n['page']}" if n.get("page") else ""
            lines.append(f"- [{n['kind']}{about}{page}] {n['text']}")
        lines.append("\nStatements:")
        lines += [f"- {s['text']}" for s in data["statements"]]
        return "\n".join(lines)[:LONGEST]

    def add_note(self, project, text, key="", page=0, section=""):
        """Add a note that is marked as written by a language model.

        Arguments:
        project -- the number of the project
        text -- the note
        key -- the key of the paper it is about, or an empty text
        page -- the page it is about, or 0
        section -- the id of a section, or an empty text

        Returns:
        What was done, in words.
        """
        data = self._data(project)
        if not str(text).strip():
            raise ValueError("The note is empty.")
        if section and section not in [s["id"] for s in data["sections"]]:
            raise ValueError(f"There is no section {section}.")
        paper = self._entry(key).paper if key else None
        if paper and paper_key(paper) != key:
            raise ValueError(f"The key {key} does not fit its paper.")
        self.projects.add_note(
            projects.AI,
            str(text),
            paper=paper,
            page=int(page),
            number=int(project),
            section=section,
        )
        self.app.told.emit(say("link.noted", name=data["name"]))
        return f"The note was added to {data['name']}."
