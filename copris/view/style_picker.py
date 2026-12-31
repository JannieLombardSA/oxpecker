"""VIEW: choose the style of references from thousands."""

from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import QComboBox, QLineEdit, QWidget

from ..model.words import count, say
from .widgets import column


class StylePicker(QWidget):
    """A list with the usual styles, and a box to search all of them."""

    chosen = pyqtSignal(str)  # the name of the style

    def __init__(self, find, now):
        """Make the list.

        Arguments:
        find -- a function that returns the styles for what was typed
        now -- the name of the style in use
        """
        super().__init__()
        self.find, self.now = find, now
        self.list = QComboBox()
        # A long name must not make the page wider than the window.
        self.list.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.list.setMinimumContentsLength(8)
        self.search = QLineEdit(placeholderText=say("refs.search_style"))
        self.search.setClearButtonEnabled(True)
        self.list.setAccessibleName(say("refs.style"))
        self.search.setAccessibleName(say("refs.search_style"))
        self.search.textChanged.connect(self._fill)
        self.list.activated.connect(self._choose)
        box = column(self.list, self.search)
        box.setContentsMargins(0, 0, 0, 0)
        self.setLayout(box)
        self._fill("")

    def _fill(self, words):
        """Show the styles that fit what was typed.

        Arguments:
        words -- what was typed
        """
        found = self.find(words)
        self.list.clear()
        for s in found:
            self.list.addItem(s.title, s.name)
        if words.strip():
            # Nothing is chosen until the person picks one from the list.
            self.list.setPlaceholderText(
                count("refs.styles_found", len(found))
            )
            self.list.setCurrentIndex(-1)
        else:
            self.list.setCurrentIndex(self.list.findData(self.now))

    def _choose(self, i):
        """Use another style.

        Arguments:
        i -- its place in the list
        """
        self.now = self.list.itemData(i)
        self.chosen.emit(self.now)

    def show_style(self, name):
        """Show which style is in use.

        Arguments:
        name -- its name
        """
        self.now = name
        self.search.clear()
        self._fill("")
