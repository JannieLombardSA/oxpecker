"""VIEW: one paper as a card, the same everywhere in the app.

A card answers four questions at a glance: what is it, who wrote it, does it
fit, and what can I do with it. The main button is always the next step:
Download, then Read.
"""

from pathlib import Path

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtWidgets import (
    QWIDGETSIZE_MAX,
    QCheckBox,
    QFileDialog,
    QMenu,
    QMessageBox,
    QSizePolicy,
)

from ..model.words import say
from ..viewmodel import paper_vm
from .removing import delete
from .widgets import (
    Button,
    Card,
    Flow,
    Meter,
    badge,
    button,
    clear,
    column,
    fill,
    label,
    open_folder,
    row,
)

# How much of the summary a card shows, in characters
TEASER = 260
STRIP_HEIGHT = 64  # pixels; the same with and without buttons
STRIP_WIDTH = 760  # pixels; in a narrower strip the buttons go below
_MATCH_TONE = {"direct": "", "indirect": "soft", "unclear": "soft"}


def attach_pdf(parent, app, paper):
    """Let the person choose the PDF of a paper.

    Arguments:
    parent -- the window
    app -- the AppViewModel
    paper -- the paper dictionary
    """
    path, _ = QFileDialog.getOpenFileName(
        parent, say("card.attach_title"), "", say("card.pdf_files")
    )
    problem = app.fetcher.attach(paper, path) if path else ""
    if problem:
        QMessageBox.warning(parent, say("app.name"), problem)


def badges(tags):
    """Return tags as labels.

    Arguments:
    tags -- (words, tone) pairs from the view-model
    """
    return [badge(words, tone) for words, tone in tags]


def action_buttons(card_owner, app, nav, paper, state):
    """Return the buttons that fit the state of a paper.

    Arguments:
    card_owner -- the widget the buttons are on
    app -- the AppViewModel
    nav -- the main window
    paper -- the paper dictionary
    state -- its State

    Returns:
    A list of buttons, the next step first.
    """
    # What to press: words, action, role and icon
    known = {
        "read": ("card.read", lambda: nav.read(paper), "main", "read"),
        "busy": ("card.downloading", None, "main", ""),
        "download": (
            "card.download",
            lambda: app.fetcher.download(paper),
            "main",
            "download",
        ),
        "web": ("card.publisher", lambda: nav.browse(paper), "", "web"),
        "attach": (
            "card.attach",
            lambda: attach_pdf(card_owner, app, paper),
            "",
            "file",
        ),
        "key": (
            "card.get_key",
            lambda: nav.settings("search"),
            "",
            "settings",
        ),
        "saved": ("card.saved", None, "", "done"),
        "save": ("card.save", lambda: app.keep(paper), "", "save"),
    }
    out = []
    for step in paper_vm.steps(paper, state):
        words, action, role, sign = known[step]
        one = button(say(words), action or (lambda: None), role, sign)
        one.setEnabled(bool(action))
        out.append(one)
    return out


class PaperCard(Card):
    """A card that keeps itself up to date."""

    def __init__(self, paper, app, nav, on_tick=None):
        """Make the card.

        Arguments:
        paper -- the paper dictionary
        app -- the AppViewModel
        nav -- the main window, which opens papers and pages
        on_tick -- for the library: called with the paper's key and True
            or False when the person ticks the card
        """
        super().__init__()
        self.paper, self.app, self.nav = paper, app, nav
        self.on_tick, self.ticked = on_tick, False
        self.key = paper_vm.key_of(paper)
        app.paper_changed.connect(self._news)
        self.show_paper()

    def _news(self, key):
        """Draw the card again if it is about this paper.

        Arguments:
        key -- the key of the paper that changed
        """
        if key == self.key:
            self.show_paper()

    def _tick(self, on):
        """Remember that the card was ticked, and tell the page.

        Arguments:
        on -- True if it is ticked now
        """
        self.ticked = on
        self.on_tick(self.key, on)

    def _title(self, gone):
        """Return the title, with a tick box in the library.

        Arguments:
        gone -- True if the paper was just taken out
        """
        title = label(self.paper["title"], "gone" if gone else "heading")
        if not self.on_tick or gone:
            return row(title)
        self.tick = QCheckBox()
        self.tick.setToolTip(say("card.select"))
        self.tick.setChecked(self.ticked)
        self.tick.toggled.connect(self._tick)
        line = row(self.tick, title)
        line.setStretch(1, 1)
        line.setAlignment(self.tick, Qt.AlignmentFlag.AlignTop)
        return line

    def _buttons(self, state, gone):
        """Return the buttons.

        Arguments:
        state -- the State of the paper
        gone -- True if the paper was just taken out
        """
        p = self.paper
        if gone:
            back = button(say("card.put_back"), lambda: self.app.put_back([p]))
            return [back, label(say("card.taken_out"), "soft")]
        out = action_buttons(self, self.app, self.nav, p, state)
        out.append(
            button(say("card.details"), lambda: self.nav.open_paper(p), "link")
        )
        if self.on_tick:
            out.append(
                button(
                    say("card.remove"), lambda: self.app.take_out([p]), "link"
                )
            )
        return out

    def show_paper(self):
        """Draw the card."""
        clear(self.box)
        p, state = self.paper, self.app.state(self.paper)
        # A paper that is taken out keeps its place until the page is opened
        # again. Then nothing moves under the person's mouse.
        gone = bool(self.on_tick) and not state.saved
        fill(
            self.box,
            self._title(gone),
            label(paper_vm.authors(p), "names"),
            label(paper_vm.byline(p), "soft"),
        )
        if "percent" in p:
            self.box.addLayout(self._match())
        self.box.addLayout(Flow(*badges(paper_vm.tags(p, state))))
        if p["abstract"]:
            text = p["abstract"]
            short = text[:TEASER].rsplit(" ", 1)[0] + "\u2026"
            self.box.addWidget(
                label(text if len(text) <= TEASER else short, "soft")
            )
        self.box.addStretch(1)  # buttons at the bottom of a high card
        self.box.addLayout(Flow(*self._buttons(state, gone)))
        if state.message:
            role = "good" if state.pdf else "warn"
            self.box.addWidget(label(state.message, role))

    def _match(self):
        """Return the line that says how well the paper fits the topic."""
        p = self.paper
        group = p["group"]
        words = badge(say(f"match.{group}"), _MATCH_TONE[group])
        words.setToolTip(say("match.explain"))
        percent = say("match.percent", n=p["percent"])
        return row(Meter(p["percent"]), label(percent, "strong"), words, None)


class PaperStrip(PaperCard):
    """A paper as one line across the page, for long lists.

    What it is stands on the left, what can be done on the right. In a
    narrow window the buttons go below.
    """

    def __init__(self, paper, app, nav, on_tick, on_move, ticked=False):
        """Make the strip.

        Arguments:
        paper -- the paper dictionary
        app -- the AppViewModel
        nav -- the main window
        on_tick -- called with the paper's key and True or False
        on_move -- called with a menu to fill and the paper's key
        ticked -- True if it is ticked already
        """
        self.on_move, self.narrow = on_move, False
        self.first_ticked = ticked
        super().__init__(paper, app, nav, on_tick=on_tick)
        self.setProperty("role", "strip")

    def resizeEvent(self, event):
        """Put the buttons below in a narrow window (called by Qt).

        Arguments:
        event -- the new size
        """
        super().resizeEvent(event)
        narrow = event.size().width() < STRIP_WIDTH
        if narrow != self.narrow:
            self.narrow = narrow
            # Not now: Qt is still busy with the old layout.
            QTimer.singleShot(0, self.show_paper)

    def show_paper(self):
        """Draw the strip."""
        if self.first_ticked:
            self.ticked, self.first_ticked = True, False
        clear(self.box)
        p, state = self.paper, self.app.state(self.paper)
        gone = not state.saved
        # A strip that was taken out keeps its height, so nothing moves.
        if gone and self.isVisible():
            self.setFixedHeight(self.height())
        else:
            self.setMinimumHeight(STRIP_HEIGHT)
            self.setMaximumHeight(QWIDGETSIZE_MAX)
        edge = 4 if gone else 8
        self.box.setContentsMargins(14, edge, 12, edge)
        self.box.setSpacing(6)
        title = label(p["title"], "gone" if gone else "strong", True)
        about = " \u00b7 ".join((paper_vm.authors(p), paper_vm.byline(p)))
        left = column(title, label(about, "aside", True))
        left.setContentsMargins(0, 0, 0, 0)
        left.setSpacing(2)
        line = row()
        if not gone:
            self.tick = QCheckBox()
            self.tick.setToolTip(say("card.select"))
            self.tick.setChecked(self.ticked)
            self.tick.toggled.connect(self._tick)
            still = QSizePolicy.Policy.Fixed
            self.tick.setSizePolicy(still, still)
            line.addWidget(self.tick)
        line.addLayout(left, 1)
        right = self._gone_buttons() if gone else self._strip_buttons(state)
        if self.narrow:
            self.box.addLayout(line)
            self.box.addLayout(Flow(*right))
        else:
            for widget in right:
                fixed = widget.sizePolicy().verticalPolicy()
                widget.setSizePolicy(QSizePolicy.Policy.Fixed, fixed)
                line.addWidget(widget)
            self.box.addLayout(line)
        if state.message:
            role = "good" if state.pdf else "warn"
            self.box.addWidget(label(state.message, role))

    def _gone_buttons(self):
        """Return what is shown for a paper that was just taken out."""
        p = self.paper
        back = button(say("card.put_back"), lambda: self.app.put_back([p]))
        return [label(say("card.taken_out"), "soft"), back]

    def _strip_buttons(self, state):
        """Return the tags that matter in a list, and the buttons.

        Arguments:
        state -- the State of the paper
        """
        p = self.paper
        tags = badges(paper_vm.short_tags(p, state))
        actions = action_buttons(self, self.app, self.nav, p, state)
        more = Button("\u22ef")
        more.setProperty("role", "more")
        more.setAccessibleName(say("library.more"))
        more.setToolTip(say("library.more"))
        menu = QMenu(more)
        menu.aboutToShow.connect(lambda: self._fill(menu))
        more.setMenu(menu)
        return tags + actions[:1] + [more]

    def _fill(self, menu):
        """Fill the menu of the strip.

        Arguments:
        menu -- the menu
        """
        p = self.paper
        menu.clear()
        menu.addAction(say("card.details"), lambda: self.nav.open_paper(p))
        if not self.app.state(p).pdf:
            menu.addAction(
                say("card.attach"), lambda: attach_pdf(self, self.app, p)
            )
            menu.addAction(say("card.publisher"), lambda: self.nav.browse(p))
        pdf = self.app.pdf_of(p)
        if pdf:
            menu.addAction(
                say("places.show"), lambda: open_folder(Path(pdf).parent)
            )
        self.on_move(menu.addMenu(say("library.move")), [self.key])
        menu.addSeparator()
        menu.addAction(say("card.remove"), lambda: self.app.take_out([p]))
        menu.addAction(
            say("library.delete"), lambda: delete(self, self.app.removal([p]))
        )
