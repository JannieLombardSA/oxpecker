"""VIEW-MODEL: the paper that is being read."""

from pathlib import Path

from PyQt6.QtCore import QObject, pyqtSignal

from ..model import projects, reflow
from ..model.marking import Marking
from ..model.review import paper_key
from ..model.words import say

SMALLEST, LARGEST = 9, 28  # letter size in points


class ReaderViewModel(QObject):
    """Where the person is in a paper, and what it is made of."""

    book_ready = pyqtSignal()  # easy reading was worked out
    words_ready = pyqtSignal()  # text on the pages can be highlighted

    def __init__(self, app, projects_vm):
        """Start without a paper.

        Arguments:
        app -- the AppViewModel
        projects_vm -- the ProjectsViewModel
        """
        super().__init__()
        self.app, self.projects = app, projects_vm
        self.paper, self.path = None, ""
        self.blocks = None  # the parts of the paper, None until known
        self.pictures = {}  # number of the part -> file
        self.marking = Marking()  # the words, and what is highlighted
        # Where the person is: on the printed pages (14.5 is halfway page
        # 15), and in easy reading (from 0 to 1)
        self.page, self.spot = 0.0, 0.0
        app.laid_out.connect(self._laid_out)
        app.words_read.connect(self._words_read)

    def open(self, paper, path):
        """Open a paper where the person stopped last time.

        Arguments:
        paper -- the paper dictionary
        path -- its PDF

        Returns:
        True, or False if the PDF is gone.
        """
        if not Path(path).is_file():
            return False
        self.paper, self.path = paper, str(path)
        self.blocks, self.pictures = None, {}
        self.marking = Marking()
        self.page, self.spot = self.app.store.spot(self.path)
        self.app.store.save_settings(last_read=paper_key(paper))
        return True

    def load(self):
        """Work the paper out in the background."""
        self.app.read_words(self.path)
        self.app.lay_out(self.path)

    def remember(self):
        """Save where the person is now."""
        if self.path:
            self.app.store.save_spot(self.path, self.page, self.spot)

    def _words_read(self, path, pages):
        """Take the places of the words.

        Arguments:
        path -- the PDF they are in
        pages -- the words of each page
        """
        if path == self.path:
            self.marking = Marking(pages)
            self.words_ready.emit()

    def _laid_out(self, path, blocks, folder):
        """Take the paper for easy reading, once it is worked out.

        Arguments:
        path -- the PDF it is about
        blocks -- the parts of the paper
        folder -- where their pictures are
        """
        if path != self.path:
            return  # the person has opened another paper since
        self.blocks = blocks
        self.pictures = {
            i: str(folder / f"{i}.png")
            for i, b in enumerate(blocks)
            if b.kind == "picture"
        }
        self.book_ready.emit()

    def html(self, sizes, room):
        """Return the paper for easy reading.

        Arguments:
        sizes -- picture number -> (width, height)
        room -- how wide it may be, in pixels

        Returns:
        HTML. While there is no text yet, it says why.
        """
        if not self.blocks:
            key = "working" if self.blocks is None else "is_scan"
            return f"<p>{say('reader.' + key)}</p>"
        note = f"<p class='small'>{say('reader.from_pdf')}</p>"
        return note + reflow.to_html(self.blocks, sizes, room)

    def page_of(self, text):
        """Find the page of a text from easy reading.

        Arguments:
        text -- what is highlighted

        Returns:
        The page, from 1, or 0 if it is not known.
        """
        start = " ".join(text.split()[:6])
        for b in self.blocks or []:
            if start and start in b.text:
                return b.page
        return 0

    def quote(self, number, text, page, section=""):
        """Save highlighted text in a project.

        Arguments:
        number -- the project
        text -- the text, word for word
        page -- the page it stands on, or 0
        section -- one of its sections, or an empty text
        """
        self.projects.add_note(
            projects.PAPER, text, self.paper, page, number, section
        )
        self.app.told.emit(say("project.quote_saved"))

    # ---- how it looks ----
    @property
    def size(self):
        """Return the letter size of easy reading, in points."""
        return self.app.store.settings["reader_size"]

    def resize(self, step):
        """Make the letters larger or smaller.

        Arguments:
        step -- 1 or -1
        """
        size = max(SMALLEST, min(LARGEST, self.size + step))
        self.app.store.save_settings(reader_size=size)

    @property
    def look(self):
        """Return the name of the paper colour."""
        return self.app.store.settings["reader_theme"].lower()

    @look.setter
    def look(self, name):
        """Keep another paper colour.

        Arguments:
        name -- its name
        """
        self.app.store.save_settings(reader_theme=name)

    @property
    def way(self):
        """Return how the person reads: "book" or "pages"."""
        return self.app.store.settings["reader_view"]

    @way.setter
    def way(self, name):
        """Keep another way of reading.

        Arguments:
        name -- "book" or "pages"
        """
        self.app.store.save_settings(reader_view=name)
