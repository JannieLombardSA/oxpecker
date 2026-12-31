"""VIEW: sources, notes and requirements beside the text."""

from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QLineEdit,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from ...model.words import say
from ..style_picker import StylePicker
from ..widgets import (
    SHOW,
    Card,
    Chips,
    Flow,
    Fold,
    Page,
    button,
    clear,
    column,
    label,
    more_button,
    named,
    row,
)
from .rules_panel import NameList, RulesList
from .similar_panel import SimilarList

SOURCES, NOTES, RULES, NAMES = "sources", "notes", "rules", "names"
SIMILAR = "similar"
TABS = (SOURCES, NOTES, RULES, NAMES, SIMILAR)


class SourceList(Page):
    """The papers that can be cited, with a box to find one."""

    def __init__(self, vm, cite, read):
        """Make the list.

        Arguments:
        vm -- the WriteViewModel
        cite -- called with the keys, the page and True for Smit (2014)
        read -- called with a paper to show it beside the text
        """
        super().__init__(620)
        self.vm, self.cite, self.read = vm, cite, read
        self.ticked, self.shown = [], SHOW
        self.find = QLineEdit(placeholderText=say("write.find"))
        self.find.setClearButtonEnabled(True)
        self.find.textChanged.connect(self._search)
        self.at = QLineEdit(placeholderText=say("write.at_hint"))
        self.at.setMaximumWidth(130)
        self.by_name = QCheckBox(say("write.by_name"))
        self.by_name.setToolTip(say("write.by_name_help"))
        self.together = button("", self._cite_ticked, "main")
        self.list = QVBoxLayout()
        self.list.setSpacing(8)
        self.style = StylePicker(vm.styles, vm.style)
        self.style.chosen.connect(vm.set_style)
        self.box.setContentsMargins(14, 6, 12, 14)
        self.box.setSpacing(8)
        self.find.setAccessibleName(say("write.find"))
        self.at.setAccessibleName(say("write.at"))
        name = say("write.style_fold")
        # Above the list: below it, nobody would find it.
        self.box.addWidget(
            Fold(
                name,
                name,
                self.style,
                label(say("write.style_help"), "soft"),
            )
        )
        self.box.addWidget(self.find)
        self.box.addLayout(row(label(say("write.at")), self.at, None))
        self.box.addWidget(self.by_name)
        self.box.addLayout(Flow(self.together))
        self.box.addLayout(self.list)
        self.box.addStretch(1)

    def refresh(self):
        """Show the sources of the document that is open."""
        self.style.show_style(self.vm.style)
        self._draw()

    def _search(self):
        """Show what fits the words that were typed."""
        self.shown = SHOW
        self._draw()

    def _more(self):
        """Show more of a long list."""
        self.shown += SHOW
        self._draw()

    def _draw(self):
        """Draw the list."""
        clear(self.list)
        found = self.vm.sources(self.find.text())
        for key, title, about, paper in found[: self.shown]:
            self.list.addWidget(self._card(key, title, about, paper))
        if len(found) > self.shown:
            left = len(found) - self.shown
            self.list.addLayout(Flow(more_button(left, self._more)))
        if not found:
            typed = self.find.text().strip()
            words = "write.none_found" if typed else "write.no_sources"
            self.list.addWidget(label(say(words), "soft"))
        self._show_ticked()

    def _card(self, key, title, about, paper):
        """Return one source.

        Arguments:
        key -- its key
        title -- its title
        about -- who wrote it, and when
        paper -- the paper dictionary
        """
        tick = QCheckBox()
        tick.setToolTip(say("write.tick_help"))
        tick.setChecked(key in self.ticked)
        tick.toggled.connect(lambda on: self._tick(key, on))
        buttons = [button(say("write.cite"), lambda: self._cite([key]))]
        if self.vm.app.pdf_of(paper):
            buttons.append(
                button(say("card.read"), lambda: self.read(paper), "link")
            )
        head = row(tick, label(about, "names"))
        head.setStretch(1, 1)
        card = Card(head, label(title, "aside"), Flow(*buttons))
        card.box.setSpacing(4)
        return card

    def _tick(self, key, on):
        """Choose a source to cite together with others.

        Arguments:
        key -- its key
        on -- True if it is ticked now
        """
        if on:
            self.ticked.append(key)
        else:
            self.ticked.remove(key)
        self._show_ticked()

    def _show_ticked(self):
        """Offer to cite the ticked sources in one citation."""
        n = len(self.ticked)
        self.together.setVisible(n > 1)
        self.together.setText(say("write.cite_together", n=n))
        self.at.setEnabled(n < 2)

    def _cite_ticked(self):
        """Cite every source that is ticked."""
        keys, self.ticked = self.ticked, []
        self._cite(keys)

    def _cite(self, keys):
        """Cite sources, and be ready for the next citation.

        Arguments:
        keys -- the sources
        """
        by_name = self.by_name.isChecked() and len(keys) == 1
        self.cite(keys, self.at.text().strip(), by_name)
        self.at.clear()
        if len(keys) > 1:
            self._draw()


class NoteList(Page):
    """The notes of a project, to put in the text."""

    def __init__(self, vm, use):
        """Make the list.

        Arguments:
        vm -- the WriteViewModel
        use -- called with the text, the page and the paper or None
        """
        super().__init__(620)
        self.vm, self.use = vm, use
        self.project = QComboBox()
        self.project.setMinimumContentsLength(12)
        self.project.activated.connect(self._choose)
        self.list = QVBoxLayout()
        self.list.setSpacing(8)
        self.box.setContentsMargins(14, 6, 12, 14)
        self.box.addLayout(named(say("write.project"), self.project))
        self.box.addLayout(self.list)
        self.box.addStretch(1)

    def refresh(self):
        """Show the notes of the project of this document."""
        self.project.clear()
        self.project.addItem(say("write.no_project"), 0)
        for number, name in self.vm.projects.names():
            self.project.addItem(name, number)
        now = self.project.findData(self.vm.facts.get("project", 0))
        self.project.setCurrentIndex(max(0, now))
        self._draw()

    def _choose(self, i):
        """Show the notes of another project.

        Arguments:
        i -- its place in the list
        """
        self.vm.set_project(self.project.itemData(i))
        self._draw()

    def _draw(self):
        """Draw the notes."""
        clear(self.list)
        notes = self.vm.notes()
        for text, page, paper in notes:
            use = button(
                say("write.use_note" if paper else "write.use_text"),
                lambda t=text, n=page, p=paper: self.use(t, n, p),
            )
            card = Card(label(text), Flow(use))
            card.box.setSpacing(4)
            self.list.addWidget(card)
        if not notes:
            self.list.addWidget(label(say("write.no_notes"), "soft"))


class WritePanel(QWidget):
    """Shows sources, notes, requirements, names or similar text."""

    cite = pyqtSignal(list, str, bool)
    note = pyqtSignal(str, int, object)
    read = pyqtSignal(dict)

    def __init__(self, vm):
        """Make the panel.

        Arguments:
        vm -- the WriteViewModel
        """
        super().__init__()
        self.setObjectName("page")
        self.sources = SourceList(vm, self.cite.emit, self.read.emit)
        self.notes = NoteList(vm, self.note.emit)
        self.rules, self.names = RulesList(vm), NameList(vm)
        self.similar = SimilarList(vm, self.read.emit)
        self.tabs = Chips([(n, say(f"write.tabs.{n}")) for n in TABS], SOURCES)
        self.stack = QStackedWidget()
        self.stack.addWidget(self.sources)
        self.stack.addWidget(self.notes)
        self.stack.addWidget(self.rules)
        self.stack.addWidget(self.names)
        self.stack.addWidget(self.similar)
        top = row(self.tabs, None)
        top.setContentsMargins(14, 0, 12, 0)
        whole = column(top, self.stack)
        whole.setContentsMargins(0, 0, 0, 0)
        whole.setStretch(1, 1)
        self.setLayout(whole)
        self.tabs.changed.connect(self._show)

    def _show(self, name):
        """Show one of the five.

        Arguments:
        name -- its name
        """
        self.stack.setCurrentIndex(TABS.index(name))
        self.stack.currentWidget().refresh()

    def refresh(self):
        """Show what belongs to the document that is open."""
        self.sources.refresh()
        self.notes.refresh()
        self.rules.refresh()
        self.names.refresh()
        self.similar.refresh()
