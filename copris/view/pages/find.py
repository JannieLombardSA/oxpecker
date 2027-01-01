"""VIEW: search for papers on a topic."""

from PyQt6.QtWidgets import (
    QComboBox,
    QLineEdit,
    QMessageBox,
    QSpinBox,
    QVBoxLayout,
)

from ...model.words import raw, say
from ...viewmodel.find_vm import FILTERS, FindViewModel
from .. import privacy
from ..paper_card import PaperCard
from ..place import Place
from ..widgets import (
    SHOW,
    Card,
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
    named,
    row,
)
from .string_form import StringForm


class FindPage(Place, Page):
    """One search box, and the results as cards."""

    def __init__(self, app, nav):
        """Make the page.

        Arguments:
        app -- the AppViewModel
        nav -- the main window
        """
        super().__init__()
        self.app, self.nav = app, nav
        self.vm, self.shown = FindViewModel(app), SHOW
        self.own_words = False  # True once the person changed the words
        self.topic = QLineEdit(placeholderText=say("find.hint"))
        self.topic.setAccessibleName(say("find.title"))
        self.topic.setClearButtonEnabled(True)
        self.go = button(say("find.button"), self.search, "main", "find")
        self.filters = Chips([(n, say(f"find.{n}")) for n in FILTERS], "all")
        self.list = QVBoxLayout()
        self.list.setSpacing(12)
        self.note = label("", "soft", wide=True)
        self.how = button(say("find.how"), self._explain, "link", "help")
        self.box.addWidget(label(say("find.title"), "title"))
        self.box.addLayout(row(self.topic, self.go))
        self.box.addLayout(privacy.told("search"))
        self.box.addWidget(self._options())
        self.box.addWidget(self.filters)
        self.box.addWidget(self.note)
        self.box.addWidget(self.how)
        self.box.addLayout(self.list)
        self.box.addStretch(1)
        self.topic.returnPressed.connect(self.search)
        self.topic.textEdited.connect(self._suggest)
        self.filters.changed.connect(self._filtered)
        self.vm.changed.connect(self.show_results)
        self.vm.busy.connect(self._busy)
        self._start()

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
            Card(
                named(say("find.author"), self.by),
                named(say("find.must"), self.must, say("find.must_help")),
                named(say("find.side"), self.side, say("find.side_help")),
                row(
                    named(say("find.year"), self.year),
                    named(say("find.many"), self.depth),
                    None,
                ),
                Flow(button(say("string.button"), self._string, "", "file")),
            ),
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
        earlier = self.vm.earlier()
        if earlier:
            self._topics(say("find.earlier"), earlier, self.vm.open_earlier)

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

    def can(self):
        """Return the way to the words of the search."""
        return {"find": self.must.setFocus}

    def refresh(self):
        """Bring the page up to date before it is shown."""
        if self.vm.data is None:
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
        by, must, side = self.vm.suggest(text)
        self.by.setText(by)
        self.must.setText(must)
        self.side.setText(side)

    def _string(self):
        """Bring in a search string, or take this search elsewhere."""
        form = StringForm(self, self.app, self.must.text(), self.side.text())
        if form.exec() != form.DialogCode.Accepted:
            return
        self.must.setText(form.words[0])
        self.side.setText(form.words[1])
        self.own_words = True
        if form.vm.year:
            self.year.setValue(form.vm.year)
        if not self.topic.text().strip():
            self.topic.setText(form.words[0].partition(",")[0])
        if form.vm.notes:
            QMessageBox.information(
                self, say("string.title"), "\n\n".join(form.vm.notes)
            )

    def search(self):
        """Start the search."""
        topic = " ".join(self.topic.text().split())
        if topic and not self.own_words:
            self._suggest(topic)
        started = self.vm.search(
            topic,
            self.must.text(),
            self.side.text(),
            self.year.value(),
            self.depth.currentIndex(),
            self.by.text(),
        )
        if not started:
            QMessageBox.information(
                self, say("app.name"), say("find.need_words")
            )
            return
        self.shown = SHOW
        self.filters.choose("all")
        clear(self.list)

    def _busy(self, on):
        """Show on the button that a search is running.

        Arguments:
        on -- True if it started
        """
        self.go.setEnabled(not on)
        self.go.setText(say("find.busy" if on else "find.button"))
        if not on and self.vm.data is None:
            self._start()  # nothing came of it, so start again

    def show_results(self):
        """Show what was found, also while the search goes on."""
        data = self.vm.data
        self.topic.setText(data["topic"])
        self.must.setText(data["must"])
        self.side.setText(data["side"])
        self.by.setText(data["by"])
        self.note.setText(data["note"])
        for part in (self.filters, self.note, self.how):
            part.show()
        for name in FILTERS:
            n = len(self.vm.papers(name))
            self.filters.words(name, f"{say('find.' + name)} ({n})")
        self._draw()

    def _filtered(self, *_):
        """Show the papers for another filter."""
        self.shown = SHOW
        if self.vm.data:
            self._draw()

    def _more(self):
        """Show more cards."""
        self.shown += SHOW
        self._draw()

    def _draw(self):
        """Draw the cards."""
        clear(self.list)
        papers = self.vm.papers(self.filters.value)
        if not self.vm.data["papers"]:
            title, text = say("find.none_title"), say("find.none_text")
            self.list.addWidget(empty(title, text))
            return
        if not papers:
            self.list.addWidget(label(say("find.nothing"), "soft"))
        cards = [
            PaperCard(p, self.app, self.nav) for p in papers[: self.shown]
        ]
        self.list.addWidget(Cards(cards))
        left = len(papers) - self.shown
        if left > 0:
            self.list.addLayout(row(more_button(left, self._more), None))

    def _explain(self):
        """Say how the match is worked out."""
        QMessageBox.information(self, say("find.how"), say("find.how_text"))
