"""VIEW: the references of the paper, beside the paper."""

from PyQt6.QtWidgets import (
    QCheckBox,
    QMenu,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
)

from ...model.words import say
from ...viewmodel import paper_vm
from ...viewmodel.cited_vm import ALL, FILTERS
from ..paper_card import action_buttons, badges
from ..widgets import (
    SHOW,
    Card,
    Chips,
    Flow,
    Page,
    badge,
    button,
    clear,
    label,
    more_button,
)


class CitedCard(Card):
    """One reference: what was found, and what is printed."""

    def __init__(self, vm, nav, place):
        """Make the card.

        Arguments:
        vm -- the CitedViewModel
        nav -- the main window
        place -- its place in the list
        """
        super().__init__()
        self.vm, self.nav, self.place = vm, nav, place
        self.box.setSpacing(6)
        self.draw()

    def draw(self):
        """Draw the card."""
        clear(self.box)
        one = self.vm.items[self.place]
        words, tone = self.vm.badge(one)
        if not one.paper:
            self.box.addWidget(label(one.text))
            self.box.addLayout(Flow(badge(words, tone)))
            return
        p, state = one.paper, self.vm.app.state(one.paper)
        self.box.addWidget(label(p["title"], "strong"))
        about = " \u00b7 ".join((paper_vm.authors(p, 3), paper_vm.byline(p)))
        self.box.addWidget(label(about, "soft"))
        tags = badges(paper_vm.short_tags(p, state))
        self.box.addLayout(Flow(badge(words, tone), *tags))
        self.box.addWidget(label(say("cited.printed", text=one.text), "soft"))
        if self.vm.doubtful(one):
            self.box.addLayout(Flow(*self._question()))
        else:
            self.box.addLayout(Flow(*self._actions(p, state)))
        if state.message:
            self.box.addWidget(label(state.message, "soft"))

    def _question(self):
        """Return the buttons to say whether the match is right."""
        vm, at = self.vm, self.place
        return [
            button(say("cited.right"), lambda: vm.settle(at, True), "main"),
            button(say("cited.wrong"), lambda: vm.settle(at, False)),
        ]

    def _actions(self, paper, state):
        """Return the buttons for a paper that was found.

        Arguments:
        paper -- the paper dictionary
        state -- its State
        """
        steps = action_buttons(self, self.vm.app, self.nav, paper, state)
        add = QPushButton(say("cited.add"))
        menu = QMenu(add)
        menu.aboutToShow.connect(lambda: self._fill(menu, paper))
        add.setMenu(menu)
        details = button(
            say("card.details"), lambda: self.nav.open_paper(paper), "link"
        )
        return [*steps[:1], *steps[-1:], add, details]

    def _fill(self, menu, paper):
        """Offer the projects and the literature reviews.

        Arguments:
        menu -- the menu to fill
        paper -- the paper dictionary
        """
        menu.clear()
        self.nav.project_menu(
            menu.addMenu(say("cited.to_project")),
            lambda n, s: self.vm.add_to_project(n, paper, s),
        )
        reviews = self.vm.guided.choices()
        if reviews:
            more = menu.addMenu(say("cited.to_review"))
            for number, name in reviews:
                more.addAction(
                    name,
                    lambda n=number: self.vm.add_to_review(n, paper),
                )


class CitedPanel(Page):
    """The list of references with a filter."""

    def __init__(self, vm, nav):
        """Make the panel.

        Arguments:
        vm -- the CitedViewModel
        nav -- the main window
        """
        super().__init__(760)
        self.vm, self.nav, self.shown = vm, nav, SHOW
        self.cards = {}  # place in the list -> CitedCard
        self.head = label("", "strong")
        self.filter = Chips(
            [(n, say(f"cited.show.{n}")) for n in FILTERS], ALL
        )
        self.look = button(say("cited.look_up"), vm.look_up, "main")
        self.help = label(say("cited.help"), "soft")
        self.list = QVBoxLayout()
        self.list.setSpacing(10)
        self.box.setContentsMargins(18, 6, 12, 18)
        self.box.addWidget(self.head)
        self.box.addWidget(self.filter)
        self.box.addLayout(Flow(self.look))
        self.box.addWidget(self.help)
        self.box.addLayout(self.list)
        self.box.addStretch(1)
        self.filter.changed.connect(self._filter)
        vm.changed.connect(self.draw)
        vm.one_changed.connect(self._one)
        vm.app.paper_changed.connect(self._paper)
        vm.ask.connect(self._ask)

    def _filter(self, name):
        """Show other references.

        Arguments:
        name -- which ones
        """
        self.shown = SHOW
        self.vm.set_show(name)

    def draw(self):
        """Draw the whole list."""
        if self.isHidden():
            return
        clear(self.list)
        self.cards = {}
        self._draw_head()
        places = self.vm.shown()
        for place in places[: self.shown]:
            card = CitedCard(self.vm, self.nav, place)
            self.cards[place] = card
            self.list.addWidget(card)
        if len(places) > self.shown:
            left = len(places) - self.shown
            self.list.addLayout(Flow(more_button(left, self._more)))

    def _draw_head(self):
        """Say how many references there are, and what can be done."""
        there = bool(self.vm.items)
        self.head.setText(self.vm.head())
        self.filter.setVisible(there)
        self.help.setVisible(there)
        self.look.setVisible(bool(self.vm.left) and not self.vm.busy)
        self.filter.show_chosen(self.vm.show)

    def _more(self):
        """Show more of a long list."""
        self.shown += SHOW
        self.draw()

    def _one(self, place):
        """Show what was found of one reference.

        Arguments:
        place -- its place in the list
        """
        self.head.setText(self.vm.head())
        if place in self.cards:
            self.cards[place].draw()

    def _paper(self, key):
        """Draw the card of a paper again, for example when it is saved.

        Arguments:
        key -- the key of the paper that changed
        """
        for card in self.cards.values():
            paper = self.vm.items[card.place].paper
            if paper and paper_vm.key_of(paper) == key:
                card.draw()

    def _ask(self, n):
        """Ask whether the references may be looked up.

        Arguments:
        n -- how many
        """
        box = QMessageBox(self)
        box.setWindowTitle(say("app.name"))
        box.setText(say("cited.ask", n=n))
        box.setInformativeText(say("cited.ask_more"))
        role = QMessageBox.ButtonRole
        yes = box.addButton(say("cited.ask_yes"), role.AcceptRole)
        box.addButton(say("cited.ask_no"), role.RejectRole)
        always = QCheckBox(say("cited.always"))
        box.setCheckBox(always)
        box.setDefaultButton(yes)
        box.exec()
        agreed = box.clickedButton() is yes
        self.vm.answer(agreed, agreed and always.isChecked())
