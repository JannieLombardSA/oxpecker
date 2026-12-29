"""VIEW: search for papers on a topic."""

from PyQt6.QtWidgets import (
    QComboBox,
    QLineEdit,
    QMessageBox,
    QSpinBox,
    QVBoxLayout,
)

from ...model import author
from ...model import topic as tp
from ...model.review import DIRECT, INDIRECT, UNCLEAR
from ...model.words import raw, say
from ..paper_card import PaperCard
from ..widgets import (
    SHOW,
    Cards,
    Chips,
    Flow,
    Fold,
    Page,
    button,
    clear,
    empty,
    label,
    more_button,
    row,
)

# How many answers of 100 papers to ask for, for each choice of depth
DEPTHS = (1, 2, 5, 10)


class FindPage(Page):
    """One search box, and the results as cards."""

    def __init__(self, app, nav):
        """Make the page.

        Arguments:
        app -- the AppViewModel
        nav -- the main window
        """
        super().__init__()
        self.app, self.nav = app, nav
        self.data, self.shown = None, SHOW
        self.own_words = False  # True once the person changed the words
        self.topic = QLineEdit(placeholderText=say("find.hint"))
        self.topic.setProperty("role", "big")
        self.topic.setClearButtonEnabled(True)
        self.go = button(say("find.button"), self.search, "main", "find")
        self.filters = Chips(
            [(n, say(f"find.{n}")) for n in self._filter_names()], "all"
        )
        self.list = QVBoxLayout()
        self.list.setSpacing(12)
        self.note = label("", "soft", wide=True)
        self.how = button(say("find.how"), self._explain, "link", "help")
        self.box.addWidget(label(say("find.title"), "title"))
        self.box.addLayout(row(self.topic, self.go))
        self.box.addWidget(self._options())
        self.box.addWidget(self.filters)
        self.box.addWidget(self.note)
        self.box.addWidget(self.how)
        self.box.addLayout(self.list)
        self.box.addStretch(1)
        self.topic.returnPressed.connect(self.search)
        self.topic.textEdited.connect(self._suggest)
        self.filters.changed.connect(self._filtered)
        app.results.connect(self.show_results)
        app.jobs.busy.connect(self._busy)
        self._start()

    @staticmethod
    def _filter_names():
        """Return the names of the filters, in the order they are shown."""
        return ("all", DIRECT, INDIRECT, UNCLEAR, "free")

    def _options(self):
        """Return the part with the search words, closed at first."""
        self.must, self.side = QLineEdit(), QLineEdit()
        self.by = QLineEdit(placeholderText=say("find.author_hint"))
        for box in (self.must, self.side, self.by):
            box.textEdited.connect(self._own)
            box.returnPressed.connect(self.search)
        self.year = QSpinBox()
        self.year.setRange(1800, 2100)
        self.year.setValue(1950)
        self.depth = QComboBox()
        self.depth.addItems(raw("find.many_choices"))
        return Fold(
            say("find.options"),
            say("find.options"),
            label(say("find.author"), "strong"),
            self.by,
            label(say("find.must"), "strong"),
            self.must,
            label(say("find.must_help"), "soft"),
            label(say("find.side"), "strong"),
            self.side,
            label(say("find.side_help"), "soft"),
            row(label(say("find.year")), self.year, None),
            row(label(say("find.many")), self.depth, None),
        )

    def _start(self):
        """Show what to do before anything was searched."""
        for part in (self.filters, self.note, self.how):
            part.hide()
        clear(self.list)
        self.list.addWidget(
            empty(say("find.empty_title"), say("find.empty_text"))
        )
        self._topics(say("find.try"), raw("find.examples"), self._example)
        earlier = self.app.store.searches()[:8]
        if earlier:
            self._topics(say("find.earlier"), earlier, self.app.open_search)

    def _topics(self, title, topics, action):
        """Show topics that can be clicked.

        Arguments:
        title -- the words above them
        topics -- the topics
        action -- what to do with the one that is clicked
        """
        self.list.addWidget(label(title, "strong"))
        chips = [button(t, lambda t=t: action(t), "chip") for t in topics]
        self.list.addLayout(Flow(*chips))

    def _example(self, topic):
        """Search for an example.

        Arguments:
        topic -- the example
        """
        self.topic.setText(topic)
        self._suggest(topic)
        self.search()

    def refresh(self):
        """Bring the page up to date before it is shown."""
        if self.data is None:
            self._start()
        self.topic.setFocus()

    # ---- searching ----
    def _own(self, *_):
        """Note that the person changed the search words."""
        self.own_words = True

    def _suggest(self, text):
        """Fill in the search words from the topic.

        Arguments:
        text -- what was typed
        """
        self.own_words = False
        writer, rest = author.split(text)
        must, side = tp.to_text(*tp.parse(rest))
        self.by.setText(str(writer) if writer else "")
        self.must.setText(must)
        self.side.setText(side)

    def search(self):
        """Start the search."""
        topic = " ".join(self.topic.text().split())
        if topic and not self.own_words:
            self._suggest(topic)
        by = self.by.text().strip()
        if not topic or not (self.must.text().strip() or by):
            QMessageBox.information(
                self, say("app.name"), say("find.need_words")
            )
            return
        self.data, self.shown = None, SHOW
        self.filters.choose("all")
        clear(self.list)
        depth = DEPTHS[self.depth.currentIndex()]
        words = (self.must.text(), self.side.text())
        self.app.search(topic, *words, self.year.value(), depth, by)

    def _busy(self, lane, on):
        """Show on the button that a search is running.

        Arguments:
        lane -- which lane started or stopped
        on -- True if it started
        """
        if lane == "search":
            self.go.setEnabled(not on)
            self.go.setText(say("find.busy" if on else "find.button"))
            if not on and self.data is None:
                self._start()  # nothing came of it, so start again

    def show_results(self, data):
        """Show what was found, also while the search goes on.

        Arguments:
        data -- the words, the papers and a note
        """
        self.data = data
        self.topic.setText(data["topic"])
        self.must.setText(data["must"])
        self.side.setText(data["side"])
        self.by.setText(data["by"])
        self.note.setText(data["note"])
        for part in (self.filters, self.note, self.how):
            part.show()
        for name in self._filter_names():
            n = len(self._chosen(name))
            self.filters.words(name, f"{say('find.' + name)} ({n})")
        self._draw()

    def _chosen(self, name):
        """Return the papers that a filter lets through.

        Arguments:
        name -- the filter
        """
        papers = self.data["papers"]
        if name == "all":
            return papers
        if name == "free":
            return [p for p in papers if p["free"]]
        return [p for p in papers if p["group"] == name]

    def _filtered(self, *_):
        """Show the papers for another filter."""
        self.shown = SHOW
        if self.data:
            self._draw()

    def _more(self):
        """Show more cards."""
        self.shown += SHOW
        self._draw()

    def _draw(self):
        """Draw the cards."""
        clear(self.list)
        papers = self._chosen(self.filters.value)
        if not self.data["papers"]:
            title, text = say("find.none_title"), say("find.none_text")
            self.list.addWidget(empty(title, text))
            return
        if not papers:
            self.list.addWidget(label(say("find.nothing"), "soft"))
        topic = self.data["topic"]
        cards = [
            PaperCard(p, self.app, self.nav, topic)
            for p in papers[: self.shown]
        ]
        self.list.addWidget(Cards(cards))
        left = len(papers) - self.shown
        if left > 0:
            self.list.addLayout(row(more_button(left, self._more), None))

    def _explain(self):
        """Say how the match is worked out."""
        QMessageBox.information(self, say("find.how"), say("find.how_text"))
