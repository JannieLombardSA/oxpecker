"""VIEW: the page where a person sees every file and the whole database."""

from pathlib import Path

from PyQt6.QtCore import QDir, Qt, QTimer, QUrl
from PyQt6.QtGui import QDesktopServices, QFileSystemModel
from PyQt6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QStackedWidget,
    QTreeView,
    QWidget,
)

from ...model.words import count, say
from ...viewmodel.data_vm import (
    FILES,
    LIBRARY,
    SETTINGS,
    UNUSED,
    DataViewModel,
)
from ..place import Place
from ..removing import delete
from ..widgets import (
    Card,
    Chips,
    Flow,
    MenuButton,
    button,
    column,
    label,
    open_folder,
    set_role,
    table_view,
)
from .row_form import RowForm

DATABASE = "database"
WAIT = 250  # milliseconds after the last letter before the search starts


class FilesView(QWidget):
    """The files of the app, in their folders."""

    def __init__(self, vm):
        """Make the view.

        Arguments:
        vm -- the DataViewModel
        """
        super().__init__()
        self.vm, self.path = vm, None
        names = (FILES, UNUSED, LIBRARY, SETTINGS)
        self.places = Chips(
            [(n, say(f"data.places.{n}")) for n in names], FILES
        )
        self.places.changed.connect(self.refresh)
        self.about = label("", "soft")
        self.model = QFileSystemModel(self)
        self.model.setFilter(
            QDir.Filter.AllEntries
            | QDir.Filter.NoDotAndDotDot
            | QDir.Filter.Hidden
        )
        self.tree = QTreeView()
        self.tree.setModel(self.model)
        self.tree.setAccessibleName(say("data.tab.files"))
        self.tree.setSortingEnabled(True)
        self.tree.sortByColumn(0, Qt.SortOrder.AscendingOrder)
        self.tree.setColumnWidth(0, 420)
        self.tree.setColumnWidth(3, 190)
        self.tree.selectionModel().currentChanged.connect(
            lambda i, _: self._choose(self.model.filePath(i))
        )
        self.tree.doubleClicked.connect(lambda _: self._open(only_files=True))
        self.list = QListWidget()
        self.list.setAccessibleName(say("data.places.unused"))
        self.list.currentItemChanged.connect(
            lambda one, _: one and self._choose(one.toolTip())
        )
        self.stack = QStackedWidget()
        self.stack.addWidget(self.tree)
        self.stack.addWidget(self.list)
        self.where = label("", wide=True)
        self.what = label("", "soft")
        self.go = button(say("data.open"), self._open, "main", "file")
        self.show_it = button(
            say("places.show"),
            lambda: open_folder(self.path.parent),
            "",
            "project",
        )
        self.erase = button(say("write.delete"), self._delete)
        self.card = Card(
            self.where, self.what, Flow(self.go, self.show_it, self.erase)
        )
        whole = column(self.places, self.about, self.stack, self.card)
        whole.setStretch(2, 1)
        whole.setContentsMargins(0, 0, 0, 0)
        self.setLayout(whole)

    def refresh(self, *_):
        """Show the folder that is chosen."""
        name = self.places.value
        self.card.hide()
        self.about.setText(say(f"data.about.{name}"))
        if name != UNUSED:
            folder = str(self.vm.place(name))
            Path(folder).mkdir(parents=True, exist_ok=True)
            self.model.setRootPath(folder)
            self.tree.setRootIndex(self.model.index(folder))
            self.tree.clearSelection()
            self.stack.setCurrentWidget(self.tree)
            return
        self.list.clear()
        root = self.vm.place(FILES)
        files = self.vm.unused()
        for file in files:
            one = QListWidgetItem(str(file.relative_to(root)))
            one.setToolTip(str(file))
            self.list.addItem(one)
        self.about.setText(
            count("data.unused", len(files)) if files else say("data.tidy")
        )
        self.stack.setCurrentWidget(self.list)

    def _choose(self, path):
        """Say what a file is.

        Arguments:
        path -- the file or folder
        """
        self.path = Path(path)
        what, removal = self.vm.about(self.path)
        self.where.setText(path)
        self.what.setText(what)
        self.erase.setVisible(removal is not None)
        self.card.show()

    def can(self):
        """Return what can be done with the chosen file."""
        shown = not self.card.isHidden() and not self.erase.isHidden()
        return {"delete": self._delete} if shown else {}

    def _open(self, only_files=False):
        """Open the file in the program that the computer uses for it.

        Arguments:
        only_files -- True to leave folders to the tree
        """
        if self.path and not (only_files and self.path.is_dir()):
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.path)))

    def _delete(self):
        """Delete the file, if the person agrees."""
        _, removal = self.vm.about(self.path)
        if removal and delete(self, removal):
            self.refresh()


class DatabaseView(QWidget):
    """The tables of the database."""

    def __init__(self, vm, nav):
        """Make the view.

        Arguments:
        vm -- the DataViewModel
        nav -- the main window
        """
        super().__init__()
        self.vm, self.nav = vm, nav
        self.table = QComboBox()
        self.table.setAccessibleName(say("data.table"))
        self.table.activated.connect(self._look)
        self.search = QLineEdit(placeholderText=say("data.search"))
        self.search.setAccessibleName(say("data.search"))
        self.search.setMinimumWidth(240)
        self.wait = QTimer(self, singleShot=True, interval=WAIT)
        self.wait.timeout.connect(self._look)
        self.search.textChanged.connect(lambda _: self.wait.start())
        self.about = label("", "soft")
        self.view = table_view()
        self.view.setAccessibleName(say("data.table"))
        self.view.doubleClicked.connect(lambda _: self._open())
        self.go = button(say("data.open_row"), self._open, "main", "file")
        self.erase = button(say("data.delete_row"), self._delete)
        self.undo = button(say("data.undo"), vm.undo)
        self.copies = MenuButton(say("data.backups"))
        self.copies.setMenu(QMenu(self))
        self.copies.menu().aboutToShow.connect(self._fill)
        self.news = label("", "good")
        self.news.hide()
        whole = column(
            Flow(self.table, self.search),
            self.about,
            self.view,
            self.news,
            Flow(
                self.go,
                self.erase,
                self.undo,
                button(say("data.export"), self._export, "", "save"),
                button(say("data.check"), self._check, "", "done"),
                self.copies,
            ),
        )
        whole.setStretch(2, 1)
        whole.setContentsMargins(0, 0, 0, 0)
        self.setLayout(whole)
        vm.changed.connect(self._again)

    def _again(self):
        """Draw the table again, if it can be seen."""
        if self.isVisible():
            self.refresh()

    def _look(self, *_):
        """Show another table, or other rows of it."""
        self.news.hide()
        self.vm.look_at(self.table.currentData(), self.search.text())

    def refresh(self):
        """Show the table."""
        chosen = self.vm.table
        spot = self.view.verticalScrollBar().value()
        self.table.clear()
        for name, words in self.vm.names():
            self.table.addItem(words, name)
        self.table.setCurrentIndex(self.table.findData(chosen))
        self.about.setText(say(f"data.tables.{chosen}.text"))
        self.model = self.vm.rows()
        self.view.setModel(self.model)
        for i, name in enumerate(self.model.names):
            wide = name in ("title", "content", "detail", "file", "search")
            self.view.setColumnWidth(i, 380 if wide else 150)
        self.view.selectionModel().selectionChanged.connect(self._chosen)
        self.view.verticalScrollBar().setValue(spot)
        self.undo.setVisible(self.vm.can_undo)
        self._chosen()

    def can(self):
        """Return what can be done in the table."""
        out = {"find": self.search.setFocus}
        if self.row is not None:
            out["delete"] = self._delete
        if self.vm.can_undo:
            out["undo"] = self.vm.undo
        return out

    @property
    def row(self):
        """Return the number of the row that is chosen, or None."""
        chosen = self.view.selectionModel().selectedRows()
        return self.model.rows[chosen[0].row()][0] if chosen else None

    def _chosen(self, *_):
        """Offer what can be done with a row."""
        there = self.row is not None
        self.go.setEnabled(there)
        self.erase.setEnabled(there)

    def _open(self):
        """Show every value of the row."""
        if self.row is not None:
            RowForm(self, self.vm, self.row).exec()
            self.refresh()

    def _delete(self):
        """Delete the row, if the person agrees and nothing depends on it."""
        removal = self.vm.removal(self.row)
        if removal:
            delete(self, removal)
        else:
            self._tell(self.vm.why_kept(), "warn")

    def _export(self):
        """Save the rows that are shown as a table."""
        path, _ = QFileDialog.getSaveFileName(
            self,
            say("data.export"),
            self.vm.export_place(),
            say("data.csv"),
        )
        if path:
            self.vm.export(path)

    def _check(self):
        """Look for damage."""
        well, text = self.vm.check()
        self._tell(text, "good" if well else "warn")

    def _tell(self, text, role):
        """Show a line under the table.

        Arguments:
        text -- the words
        role -- "good" or "warn"
        """
        set_role(self.news, role)
        self.news.setText(text)
        self.news.show()

    def _fill(self):
        """Offer to make a backup, or to put one back."""
        menu = self.copies.menu()
        menu.clear()
        menu.addAction(say("data.backup"), self.vm.backup)
        older = menu.addMenu(say("data.put_back"))
        for name, path in self.vm.backups():
            older.addAction(name, lambda p=path: self._restore(p))
        older.setEnabled(not older.isEmpty())

    def _restore(self, path):
        """Put a backup back, if the person is sure.

        Arguments:
        path -- the backup
        """
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle(say("data.put_back"))
        box.setText(say("data.put_back_ask", name=path.stem))
        role = QMessageBox.ButtonRole
        stay = box.addButton(say("word.cancel"), role.RejectRole)
        go = box.addButton(say("data.put_back_do"), role.DestructiveRole)
        box.setDefaultButton(stay)
        box.exec()
        if box.clickedButton() is go and self.vm.restore(path):
            self.nav.start_again()


class DataPage(Place, QWidget):
    """My data: the files, and the database."""

    def __init__(self, app, nav):
        """Make the page.

        Arguments:
        app -- the AppViewModel
        nav -- the main window
        """
        super().__init__()
        self.setObjectName("page")
        self.nav = nav
        self.vm = DataViewModel(app, nav.pages["write"].vm)
        self.vm.problem.connect(
            lambda text: QMessageBox.warning(self, say("app.name"), text)
        )
        self.tabs = Chips(
            [(n, say(f"data.tab.{n}")) for n in (FILES, DATABASE)], FILES
        )
        self.tabs.changed.connect(self.refresh)
        self.stack = QStackedWidget()
        self.parts = {
            FILES: FilesView(self.vm),
            DATABASE: DatabaseView(self.vm, nav),
        }
        for part in self.parts.values():
            self.stack.addWidget(part)
        whole = column(
            label(say("data.title"), "title"),
            label(say("data.text")),
            self.tabs,
            self.stack,
        )
        whole.setStretch(3, 1)
        whole.setContentsMargins(28, 24, 28, 20)
        self.setLayout(whole)

    # ---- for the bars at the top ----
    def _inside(self):
        """Return the folder or the table that is shown."""
        files = self.tabs.value == FILES
        return self.parts[FILES].places.value if files else self.vm.table

    def spot(self):
        """Return the tab, with the folder or the table."""
        here = (self.tabs.value, self._inside())
        return here, here

    def go_to(self, load):
        """Show a folder or a table again.

        Arguments:
        load -- (tab, folder or table), or None for the start

        Returns:
        True.
        """
        tab, inside = load or (FILES, FILES)
        self.tabs.show_chosen(tab)
        if tab == FILES:
            self.parts[FILES].places.show_chosen(inside)
        else:
            self.vm.table = inside
        self.refresh()
        return True

    def path(self):
        """Return the name of the tab."""
        return [(say(f"data.tab.{self.tabs.value}"), None)]

    def can(self):
        """Return what can be done with the chosen file or row."""
        return self.parts[self.tabs.value].can()

    def refresh(self, *_):
        """Show the part that is chosen."""
        part = self.parts[self.tabs.value]
        self.stack.setCurrentWidget(part)
        part.refresh()
