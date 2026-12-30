"""VIEW: making sections in a project, and choosing one."""

from PyQt6.QtWidgets import (
    QInputDialog,
    QLineEdit,
    QMenu,
    QPushButton,
    QVBoxLayout,
)

from ...model.words import say
from ...viewmodel.sections_vm import NONE
from ..widgets import button, clear, row
from .record_form import Form


class SectionForm(Form):
    """The names of the sections, in order."""

    def __init__(self, parent, sections):
        """Make the form.

        Arguments:
        parent -- the page it belongs to
        sections -- the sections as (id, name) pairs
        """
        super().__init__(parent, say("section.title"), say("section.text"))
        # One empty line is ready, so a first section can be typed at once.
        self.rows = [list(s) for s in sections] or [["", ""]]
        self.list = QVBoxLayout()
        self.page.box.addLayout(self.list)
        add = button(say("section.add"), self._add, "", "add")
        self.page.box.addLayout(row(add, None))
        self._draw()
        self.finish(say("word.save"), self.accept)

    def _draw(self, focus=-1):
        """Show a line for every section.

        Arguments:
        focus -- the line to type in, counted from 0; -1 for none
        """
        clear(self.list)
        for i, (_, name) in enumerate(self.rows):
            box = QLineEdit(name)
            box.setPlaceholderText(say("section.hint"))
            box.setAccessibleName(say("section.name"))
            box.textEdited.connect(lambda t, n=i: self._typed(n, t))
            up = button(say("section.up"), lambda n=i: self._move(n))
            up.setEnabled(i > 0)
            away = button(say("section.remove"), lambda n=i: self._drop(n))
            line = row(box, up, away)
            line.setStretch(0, 1)
            self.list.addLayout(line)
            if i == focus:
                box.setFocus()

    def _typed(self, i, text):
        """Keep what was typed.

        Arguments:
        i -- the line
        text -- the name
        """
        self.rows[i][1] = text

    def _add(self):
        """Add an empty line."""
        self.rows.append(["", ""])
        self._draw(len(self.rows) - 1)

    def _move(self, i):
        """Move a section one line up.

        Arguments:
        i -- its line
        """
        self.rows[i - 1 : i + 1] = [self.rows[i], self.rows[i - 1]]
        self._draw()

    def _drop(self, i):
        """Take a section away.

        Arguments:
        i -- its line
        """
        del self.rows[i]
        self._draw()

    def wanted(self):
        """Return the sections as (id or an empty text, name) pairs."""
        return [(one, name) for one, name in self.rows]


def section_menu(page, vm, words, action, now=(), several=False):
    """Make a button that lets the person choose a section.

    Arguments:
    page -- the page it stands on
    vm -- the SectionsViewModel
    words -- the words on the button
    action -- called with the id of the section
    now -- the sections it is in
    several -- True if it can be in more than one

    Returns:
    A QPushButton with a menu, in which a new section can be made too.
    """
    out = QPushButton(words.replace("&", "&&"))
    menu = QMenu(out)
    for one, name in vm.places:
        if several and one == NONE:
            continue  # it is in none once every tick is gone
        line = menu.addAction(name.replace("&", "&&"))
        line.setCheckable(True)
        line.setChecked(one in now)
        line.triggered.connect(lambda _, s=one: action(s))

    def new():
        """Make a section, and use it at once."""
        name, ok = QInputDialog.getText(
            page, say("section.new"), say("section.name")
        )
        if ok and name.strip():
            action(vm.make(name))

    menu.addSeparator()
    menu.addAction(say("section.new"), new)
    out.setMenu(menu)
    return out
