"""VIEW: one row of the database, with every value in it."""

from PyQt6.QtCore import QAbstractTableModel, QModelIndex, Qt
from PyQt6.QtWidgets import QDialog, QHeaderView

from ...model.words import say
from ..widgets import Note, button, column, label, row, set_role, table_view


class Fields(QAbstractTableModel):
    """The names and values of a row, for Qt to show."""

    def __init__(self, fields):
        """Keep the fields.

        Arguments:
        fields -- a list of Field
        """
        super().__init__()
        self.fields = fields

    def rowCount(self, parent=QModelIndex()):
        """Return how many fields there are (called by Qt).

        Arguments:
        parent -- only for trees
        """
        return 0 if parent.isValid() else len(self.fields)

    def columnCount(self, parent=QModelIndex()):
        """Return 2: the name and the value (called by Qt).

        Arguments:
        parent -- only for trees
        """
        return 0 if parent.isValid() else 2

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        """Return a name or a value (called by Qt).

        Arguments:
        index -- which cell
        role -- what Qt wants to know about it
        """
        if role != Qt.ItemDataRole.DisplayRole:
            return None
        field = self.fields[index.row()]
        if index.column() == 0:
            return field.name
        text = "" if field.value is None else str(field.value)
        return text[:300].replace("\n", " ")

    def headerData(self, i, way, role=Qt.ItemDataRole.DisplayRole):
        """Return the name of a column (called by Qt).

        Arguments:
        i -- the number of the column
        way -- whether it is a column or a row
        role -- what Qt wants to know about it
        """
        across = way == Qt.Orientation.Horizontal
        if role == Qt.ItemDataRole.DisplayRole and across:
            return say("data.value" if i else "data.field")
        return None


class RowForm(QDialog):
    """Every value of a row. What may be changed can be typed below."""

    def __init__(self, parent, vm, number):
        """Make the window.

        Arguments:
        parent -- the page it belongs to
        vm -- the DataViewModel
        number -- the number of the row
        """
        super().__init__(parent)
        self.setObjectName("page")
        self.setWindowTitle(say(f"data.tables.{vm.table}.name"))
        self.vm, self.number, self.field = vm, number, None
        self.view = table_view()
        self.view.setAccessibleName(say("data.field"))
        self.view.verticalHeader().hide()
        self.name = label(say("data.choose_field"), "strong")
        self.why = label("", "soft")
        self.box = Note("", "", 3)
        self.box.setAccessibleName(say("data.value"))
        self.news = label("", "warn")
        self.news.hide()
        self.keep = button(say("data.change"), self._change, "main", "save")
        self.keep.setAutoDefault(False)
        whole = column(
            label(say("data.row_help"), "soft"),
            self.view,
            self.name,
            self.why,
            self.box,
            self.news,
            row(None, button(say("word.close"), self.accept), self.keep),
        )
        whole.setStretch(1, 1)
        whole.setContentsMargins(20, 18, 20, 18)
        self.setLayout(whole)
        self.resize(820, 640)
        self._show(0)

    def _show(self, line):
        """Read the row again.

        Arguments:
        line -- the field to choose
        """
        self.model = Fields(self.vm.fields(self.number))
        self.view.setModel(self.model)
        head = self.view.horizontalHeader()
        head.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        head.resizeSection(0, 260)
        self.view.selectionModel().currentRowChanged.connect(self._choose)
        self.view.selectRow(line)

    def _choose(self, index, _before=None):
        """Show one value in full.

        Arguments:
        index -- the line that is chosen
        _before -- the line that was chosen before
        """
        if not index.isValid():
            return
        self.field = self.model.fields[index.row()]
        value = self.field.value
        why = self.vm.why_locked(self.field)
        self.name.setText(self.field.name)
        self.why.setText(why)
        self.why.setVisible(bool(why))
        self.news.hide()
        self.box.setPlainText("" if value is None else str(value))
        self.box.setReadOnly(bool(why))
        self.keep.setEnabled(not why)

    def _change(self):
        """Save the value that was typed."""
        text = self.box.toPlainText()
        old = "" if self.field.value is None else str(self.field.value)
        if text == old:
            return
        problem = self.vm.change(self.number, self.field, text)
        if not problem:
            self._show(self.view.currentIndex().row())
        set_role(self.news, "warn" if problem else "good")
        self.news.setText(problem or say("data.changed"))
        self.news.show()
