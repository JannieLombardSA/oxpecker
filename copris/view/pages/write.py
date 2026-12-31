"""VIEW: the page for writing a document."""

from functools import partial
from html import escape
from pathlib import Path

from PyQt6.QtCore import QEventLoop, Qt, QTimer, QUrl
from PyQt6.QtGui import QDesktopServices, QKeySequence, QShortcut
from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QLineEdit,
    QMenu,
    QMessageBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from ...model.words import count, raw, say
from ...viewmodel import light_vm
from ...viewmodel.write_vm import WriteViewModel, office
from ..editor_view import EditorView
from ..light_view import LightView
from ..place import Place
from ..removing import DeleteForm, carry_out, delete
from ..second_screen import SecondScreen
from ..split import Split
from ..widgets import (
    Card,
    Flow,
    MenuButton,
    Page,
    button,
    clear,
    column,
    label,
    named,
    open_folder,
    row,
)
from .write_panel import WritePanel

SETTLE = 120  # milliseconds for the last letters to reach the editor
LAST_SAVE = 20000  # milliseconds to wait for the editor when the app closes
SHARES = (68, 32)  # percent of the room for the text and for the panel


class NewDocument(QDialog):
    """Asks what the document is called and which headings it gets."""

    def __init__(self, parent, vm):
        """Make the form.

        Arguments:
        parent -- the window it belongs to
        vm -- the WriteViewModel
        """
        super().__init__(parent)
        self.setObjectName("page")
        self.setWindowTitle(say("write.new"))
        self.name = QLineEdit(placeholderText=say("write.name_hint"))
        self.kind, self.project = QComboBox(), QComboBox()
        for name, words in raw("write.kinds").items():
            self.kind.addItem(words, name)
        self.project.addItem(say("write.no_project"), 0)
        for number, name in vm.projects.names():
            self.project.addItem(name, number)
        self.make = button(say("write.make"), self.accept, "main")
        self.make.setEnabled(False)
        self.make.setDefault(True)
        self.name.textChanged.connect(
            lambda text: self.make.setEnabled(bool(text.strip()))
        )
        whole = column(
            label(say("write.new"), "heading"),
            named(say("write.name"), self.name),
            named(say("write.kind"), self.kind, say("write.kind_help")),
            named(say("write.project"), self.project),
            label(say("write.where", folder=str(vm.folder)), "soft"),
        )
        whole.addLayout(
            row(None, button(say("word.cancel"), self.reject), self.make)
        )
        whole.setContentsMargins(20, 18, 20, 18)
        self.setLayout(whole)
        self.setMinimumWidth(440)

    @property
    def answers(self):
        """Return the title, the kind and the number of the project."""
        return (
            self.name.text().strip(),
            self.kind.currentData(),
            self.project.currentData(),
        )


class Documents(Page):
    """The documents of the person, to go on with one or start another."""

    def __init__(self, vm, page):
        """Make the list.

        Arguments:
        vm -- the WriteViewModel
        page -- the WritePage
        """
        super().__init__()
        self.vm, self.page = vm, page
        self.list = QVBoxLayout()
        self.list.setSpacing(10)
        self.box.addWidget(label(say("write.title"), "title"))
        self.box.addWidget(label(say("write.text")))
        self.box.addLayout(
            Flow(
                button(say("write.new"), page.new, "main", "add"),
                button(say("write.open"), page.choose, "", "file"),
            )
        )
        self.box.addWidget(label(say("write.advice"), "soft"))
        self.box.addLayout(self.list)
        self.box.addStretch(1)

    def refresh(self):
        """Show the documents, the last one first."""
        clear(self.list)
        documents = self.vm.documents()
        old = self.vm.old_ones()
        if old:
            go = button(
                say("filing.go"),
                lambda: self.page.nav.settings("files"),
                "",
                "library",
            )
            self.list.addWidget(
                Card(label(count("write.old_place", old)), row(go, None))
            )
        if documents:
            self.list.addWidget(label(say("write.yours"), "heading"))
        for path, name, when, there, ours in documents:
            card = Card(
                label(name, "strong"),
                label(say("write.last", when=when), "soft"),
                label(str(path), "soft", wide=True),
            )
            if there and not ours:
                card.box.addWidget(label(say("write.elsewhere"), "soft"))
            card.box.setSpacing(4)
            if there:
                go = button(
                    say("write.go_on"),
                    lambda p=path: self.page.open(p),
                    "main",
                    "write",
                )
            else:
                go = label(say("write.gone"), "warn")
            line = Flow(go)
            if not there:
                seek = partial(self._find_again, path)
                line.addWidget(button(say("write.seek"), seek, "", "find"))
            forget = partial(self.vm.forget, path)
            if not there:
                line.addWidget(button(say("write.unlist"), forget, "link"))
            elif not ours:
                # One in the folder of the app would only be hidden by this.
                line.addWidget(button(say("write.forget"), forget, "link"))
            if there:
                erase = partial(self._delete, path)
                line.addWidget(button(say("write.delete"), erase, "link"))
            card.box.addLayout(line)
            self.list.addWidget(card)

    def _find_again(self, path):
        """Let the person show where a document went.

        Arguments:
        path -- where it was
        """
        place = path.parent if path.parent.is_dir() else self.vm.app.folder
        new, _ = QFileDialog.getOpenFileName(
            self, say("write.seek"), str(place), say("write.files")
        )
        if new:
            self.vm.found_again(path, new)

    def _delete(self, path):
        """Delete a document, if the person agrees.

        Arguments:
        path -- the document
        """
        delete(self, self.vm.removal(path))


class WritePage(Place, QWidget):
    """Either the list of documents, or the one that is open."""

    def __init__(self, app, nav):
        """Make the page, without the editor itself.

        Arguments:
        app -- the AppViewModel
        nav -- the main window
        """
        super().__init__()
        self.setObjectName("page")
        self.nav, self.vm = nav, WriteViewModel(app, nav.projects)
        self.app = app
        self.answered = False  # True once the editor said what is typed
        self.loop = None  # runs while the document is saved to close it
        self.reader = None  # the paper beside the text
        self.documents = Documents(self.vm, self)
        self.full, self.light = EditorView(), LightView()
        self.editors = QStackedWidget()
        self.editors.addWidget(self.full)
        self.editors.addWidget(self.light)
        self.panel = WritePanel(self.vm)
        self._make_bar()
        self.split = Split(self.editors, self.panel)
        self.split.setStretchFactor(0, 1)
        self.desk = QWidget()  # everything that goes to a second screen
        self.desk.setObjectName("page")
        self.desk.setLayout(column(self.bar, self.split))
        self.desk.layout().setContentsMargins(0, 0, 0, 0)
        self.desk.layout().setStretch(1, 1)
        self.away = QWidget()
        self.away.setLayout(
            column(
                label(say("write.away"), "heading"),
                Flow(button(say("write.screen_back"), self._switch, "main")),
                None,
            )
        )
        self.place = QWidget()
        self.home = QVBoxLayout(self.place)
        self.home.setContentsMargins(16, 8, 16, 12)
        self.home.addWidget(self.away)
        self.home.addWidget(self.desk, 1)
        self.stack = QStackedWidget()
        self.stack.addWidget(self.documents)
        self.stack.addWidget(self.place)
        whole = column(self.stack)
        whole.setContentsMargins(0, 0, 0, 0)
        self.setLayout(whole)
        self.screens = SecondScreen(self.desk, self.home, self.vm)
        self._connect()
        self._screens_changed()

    def _make_bar(self):
        """Make the row above the text."""
        self.name = label("", "strong", wide=True)
        self.state = label("", "soft", wide=True)
        self.state.setWordWrap(False)
        self.insert, self.output = MenuButton(), MenuButton()
        for one, name, fill in (
            (self.insert, "write.insert", self._fill_insert),
            (self.output, "write.output", self._fill_output),
        ):
            one.setText(say(name))
            menu = QMenu(one)
            menu.aboutToShow.connect(lambda m=menu, f=fill: f(m))
            one.setMenu(menu)
        self.beside = button(say("write.beside_hide"), self._toggle)
        self.leave = button("", self._switch)
        self.find = QLineEdit(placeholderText=say("write.find_text"))
        self.find.setAccessibleName(say("write.find_text"))
        self.find.setMaximumWidth(220)
        self.find.returnPressed.connect(
            lambda: self.editor.find(self.find.text())
        )
        self.titles = QWidget()  # only on another screen: there is no path
        self.titles.setLayout(row(self.name, self.state))
        self.titles.layout().setContentsMargins(0, 0, 0, 0)
        self.bar = QWidget()
        self.bar.setLayout(
            column(
                self.titles,
                Flow(
                    self.beside,
                    self.insert,
                    self.output,
                    self.leave,
                    self.find,
                ),
            )
        )
        self.bar.layout().setContentsMargins(0, 0, 0, 0)
        self.bar.layout().setSpacing(6)
        self.keys = []  # for another screen, where the toolbar is not
        for keys, action in (
            (QKeySequence.StandardKey.Save, self.vm.save),
            (QKeySequence.StandardKey.Print, self.save_pdf),
            (QKeySequence.StandardKey.Find, self.find.setFocus),
        ):
            short = QShortcut(keys, self.bar)
            short.setContext(Qt.ShortcutContext.WindowShortcut)
            short.activated.connect(action)
            self.keys.append(short)

    def _connect(self):
        """Connect the editor, the panel and the view-model."""
        vm = self.vm
        for one in (self.full, self.light):
            one.bridge.changed.connect(vm.touched)
            one.bridge.given.connect(vm.take)
            one.bridge.codes.connect(vm.cited)
            one.bridge.at_page.connect(vm.paged)
            one.bridge.link.connect(self._follow)
            one.failed.connect(self._problem)
            one.crashed.connect(self._crashed)
        self.light.refused.connect(self.nav.tell)
        # The one that is open may change, so it is asked for each time.
        vm.want_save.connect(lambda n: self.editor.ask(n))
        vm.citations.connect(lambda *a: self.editor.write(*a))
        vm.reload.connect(self._show)
        vm.italics.connect(lambda n: self.editor.write_names(n))
        vm.news.connect(self._news)
        vm.changed.connect(self._changed)
        vm.problem.connect(self._problem)
        self.panel.cite.connect(self.cite)
        self.panel.note.connect(self._use_note)
        self.panel.read.connect(self._read)
        self.panel.rules.lay_out.connect(self._lay_out)
        self.screens.changed.connect(self._screens_changed)

    @property
    def editor(self):
        """Return the editor that is used now: the full or the light one."""
        return self.editors.currentWidget()

    def _choose_editor(self, light):
        """Use the light or the full editor from now on.

        Arguments:
        light -- True for the light one
        """
        self.editor.release()
        self.editors.setCurrentWidget(self.light if light else self.full)

    def _change_editor(self):
        """Go on in the other editor with the same document."""
        to_light = self.editor is self.full
        if not to_light and light_vm.reason():
            sure = QMessageBox.question(
                self, say("app.name"), say("light.full_ask")
            )
            if sure != QMessageBox.StandardButton.Yes:
                return
        if self._saved():
            self._choose_editor(to_light)
            self._show(self.vm.data)

    # ---- for the bars at the top ----
    @property
    def has_tools(self):
        """Return True while a document is open."""
        return self.vm.is_open

    def spot(self):
        """Return the document that is open."""
        path = str(self.vm.path) if self.vm.is_open else None
        return path, path

    def go_to(self, load):
        """Open a document again, or the list.

        Arguments:
        load -- its path, or None for the list

        Returns:
        False if the file is gone.
        """
        if self.spot()[0] == load:
            return True
        if load and not Path(load).is_file():
            return False
        if self.vm.is_open:
            self.close_document()
        if load and not self.vm.is_open:
            self.open(load)
        return True

    def path(self):
        """Return the name of the document."""
        return [(self.vm.name, None)] if self.vm.is_open else []

    def can(self):
        """Return what can be done with the document."""
        if not self.vm.is_open:
            return {}
        return {
            "undo": lambda: self.editor.edit("undo"),
            "redo": lambda: self.editor.edit("redo"),
            "edit": self.editor.edit,
            "print": self.save_pdf,
            "delete": self._delete,
            "find": self.find.setFocus,
        }

    def _delete(self):
        """Delete the open document, if the person agrees."""
        path = self.vm.path
        if self._saved() and DeleteForm.agrees(self, self.vm.removal(path)):
            self.close_document()
            carry_out(self, self.vm.removal(path))

    def saved_state(self):
        """Return whether it is saved, with the words and pages."""
        return self.vm.state() if self.vm.is_open else ""

    def keep(self):
        """Save the document."""
        if self.vm.is_open:
            self.vm.save()

    def start_new(self):
        """Start another document, for the menu."""
        if self._put_away():
            self.new()

    def choose_other(self):
        """Open another document, for the menu."""
        if self._put_away():
            self.choose()

    def _put_away(self):
        """Close the open document.

        Returns:
        False if the person wants to stay in it.
        """
        if self.vm.is_open:
            self.close_document()
        return not self.vm.is_open

    # ---- the list of documents ----
    def refresh(self):
        """Show the list, or go on with the document that is open."""
        if self.vm.is_open:
            self.panel.refresh()
        else:
            self.documents.refresh()

    def new(self):
        """Start a new document."""
        form = NewDocument(self.window(), self.vm)
        if form.exec() == QDialog.DialogCode.Accepted:
            self.vm.create(*form.answers)

    def choose(self):
        """Open a Word document that is on this computer."""
        path, _ = QFileDialog.getOpenFileName(
            self, say("write.open"), str(self.vm.folder), say("write.files")
        )
        if path:
            self.open(path)

    def open(self, path):
        """Open a document.

        Arguments:
        path -- the .docx file
        """
        problem = self.vm.open(path)
        if problem:
            self._problem(problem)

    def _changed(self):
        """Show the document that was opened, or the list."""
        if not self.vm.is_open:
            self.documents.refresh()
            self.stack.setCurrentWidget(self.documents)
            return
        self.stack.setCurrentWidget(self.place)
        why = light_vm.reason()
        self._choose_editor(bool(why))
        if why:
            self._problem(f"{why}\n\n{say('light.what')}")
        self._show(self.vm.data)
        self.panel.refresh()
        self.screens.start()
        room = max(600, self.split.width())
        self.split.setSizes([room * part // 100 for part in SHARES])

    def _show(self, data):
        """Show a document in the editor.

        Arguments:
        data -- its content
        """
        if not self.editor.open(data, say("write.author")):
            self.vm.close()
            self._problem(say("browser.missing"))

    def _news(self):
        """Show whether everything is saved."""
        self.name.setText(self.vm.name)
        self.state.setText(self.vm.state())

    def _problem(self, text):
        """Say what went wrong.

        Arguments:
        text -- the words
        """
        QMessageBox.warning(self, say("app.name"), text)

    def _crashed(self):
        """Go on with what was saved last."""
        if self.vm.is_open:
            self.vm.saving = False
            self._show(self.vm.data)
            self.nav.tell(say("write.crashed"))

    # ---- closing ----
    def _saved(self):
        """Save the document and wait until that is done.

        Returns:
        True if nothing would be lost.
        """
        vm = self.vm
        if not vm.is_open or not self.editor.is_ready:
            return True
        self.loop = QEventLoop()
        QTimer.singleShot(LAST_SAVE, self.loop.quit)
        self.answered = False
        # Keys and questions reach the editor by different ways. On a busy
        # computer a question at once can overtake the last letters.
        QTimer.singleShot(SETTLE, lambda: self.editor.has_changes(self._typed))
        self.loop.exec()
        if not (vm.dirty or vm.saving):
            self.loop = None
            return self.answered
        vm.news.connect(self._look)
        QTimer.singleShot(LAST_SAVE, self.loop.quit)
        vm.save()
        if vm.saving:
            self.loop.exec()
        vm.news.disconnect(self._look)
        self.loop = None
        return not (vm.dirty or vm.saving)

    def _typed(self, on):
        """Note whether something must be saved.

        Arguments:
        on -- True if something was typed since the last save
        """
        self.answered = True
        self.vm.dirty = self.vm.dirty or bool(on)
        if self.loop:
            self.loop.quit()

    def _look(self):
        """Stop waiting once the document is saved, or could not be."""
        if self.loop and not self.vm.saving:
            self.loop.quit()

    def _may_close(self):
        """Return True if the document is saved, or may be left as it is."""
        if self._saved():
            return True
        sure = QMessageBox.question(
            self, say("app.name"), say("write.close_unsaved")
        )
        return sure == QMessageBox.StandardButton.Yes

    def close_document(self):
        """Save the document and go back to the list."""
        if self._may_close():
            self.screens.come_back()
            self.editor.release()
            self._end_reader()
            self.vm.close()

    def close_down(self):
        """Save everything, because the app closes.

        Returns:
        False if the person wants to stay.
        """
        if not self._may_close():
            return False
        self.screens.come_back()
        self.editor.release()
        return True

    # ---- citing ----
    def cite(self, keys, page, by_name):
        """Put a citation at the cursor.

        Arguments:
        keys -- the sources
        page -- the page, or an empty text
        by_name -- True to make the author part of the sentence
        """
        code, text = self.vm.cite(keys, page, by_name)
        if code:
            self.editor.cite(code, text, self._cited)

    def _cited(self, well):
        """Say so if the citation could not be put in the text.

        Arguments:
        well -- True if it is there, or "title" if the cursor is in the
            title of the document
        """
        if well == "title":
            self.nav.tell(say("write.in_title"))
            return
        if not well:
            self.nav.tell(say("write.click_first"))
            return
        self.editor.has_list(self._offer_list)

    def _offer_list(self, there):
        """Offer a reference list for a document that has none.

        Arguments:
        there -- True if it has one
        """
        if there or self.vm.facts.get("asked_list"):
            return
        self.vm.facts["asked_list"] = True
        yes = QMessageBox.question(
            self, say("app.name"), say("write.ask_list")
        )
        if yes == QMessageBox.StandardButton.Yes:
            self._add_list()

    def _add_list(self):
        """Put the reference list at the end of the document."""
        if self._saved():
            self.vm.add_list()

    def _lay_out(self):
        """Give the document the layout that is asked."""
        if self._saved():
            self.vm.lay_out()
            self.nav.tell(say("rules.laid_out"))

    def _use_note(self, text, page, paper):
        """Put a note in the text, with a citation if it has a source.

        Arguments:
        text -- the note
        page -- the page, or 0
        paper -- the paper dictionary, or None
        """
        self.editor.type_text(f"{text.strip()} ")
        if paper:
            key = self.vm.key_of(paper)
            self.cite([key], str(page) if page else "", False)

    # ---- the paper beside the text ----
    def _read(self, paper):
        """Show a paper beside the text.

        Arguments:
        paper -- the paper dictionary
        """
        path = self.app.pdf_of(paper)
        if self.reader is None:
            from .reader import ReaderPage  # only when it is needed

            self.reader = QWidget()
            self.reader.setObjectName("page")
            self.reader.page = ReaderPage(self.app, self.nav)
            back = button(say("write.reader_close"), self._end_reader)
            self.reader.setLayout(column(row(back, None), self.reader.page))
            self.reader.layout().setContentsMargins(0, 0, 0, 0)
            self.reader.layout().setStretch(1, 1)
            self.split.addWidget(self.reader)
        self._show_panel(False)
        self.reader.show()
        self.reader.page.open(paper, path)
        half = self.split.width() // 2
        self.split.setSizes([half, 0, half])

    def _end_reader(self):
        """Take the paper away and show the sources again."""
        if self.reader:
            self.reader.page.remember()
            self.reader.hide()
            self.reader.deleteLater()
            self.reader = None
        self._show_panel(True)

    def _show_panel(self, on):
        """Show or hide the sources, and say on the button what it does.

        Arguments:
        on -- True to show them
        """
        self.panel.setVisible(on)
        self.beside.setText(say("write.beside_hide" if on else "write.beside"))

    def _toggle(self):
        """Show or hide what is beside the text."""
        if self.reader:
            self._end_reader()
        else:
            self._show_panel(self.panel.isHidden())

    # ---- menus ----
    def _fill_insert(self, menu):
        """Offer the things that can be put in the text.

        Arguments:
        menu -- the menu to fill
        """
        menu.clear()
        menu.addAction(say("write.add_list"), self._list_wanted)
        menu.addAction(say("write.add_contents"), self.editor.add_contents)
        menu.addSeparator()
        menu.addAction(say("write.refresh"), self.editor.refresh_fields)

    def _list_wanted(self):
        """Add the reference list if the document has none."""

        def look(there):
            """Add it, or say that it is there.

            Arguments:
            there -- True if the document has one
            """
            if there:
                self.nav.tell(say("write.list_there"))
            else:
                self._add_list()

        self.editor.has_list(look)

    def _fill_output(self, menu):
        """Offer the ways to save, print and go back.

        Arguments:
        menu -- the menu to fill
        """
        menu.clear()
        menu.addAction(say("write.pdf"), self.save_pdf)
        menu.addAction(say("write.copy_as"), self._copy_as)
        menu.addAction(say("write.in_office"), self._open_elsewhere)
        menu.addAction(
            say("places.show"), lambda: open_folder(self.vm.path.parent)
        )
        menu.addSeparator()
        other = "light.to_light" if self.editor is self.full else "light.full"
        menu.addAction(say(other), self._change_editor)
        older = menu.addMenu(say("write.versions"))
        for when, file in self.vm.versions():
            older.addAction(
                f"{when:%Y-%m-%d %H:%M}", lambda f=file: self._go_back_to(f)
            )
        older.setEnabled(not older.isEmpty())

    def _advise(self):
        """Advise a last check in Word or LibreOffice.

        Returns:
        False if the person does not want to go on.
        """
        if self.vm.advised:
            return True
        box = QMessageBox(self)
        box.setWindowTitle(say("app.name"))
        box.setText(say("write.advice"))
        role = QMessageBox.ButtonRole
        go = box.addButton(say("write.advice_go"), role.AcceptRole)
        box.addButton(say("word.cancel"), role.RejectRole)
        never = QCheckBox(say("write.advice_never"))
        box.setCheckBox(never)
        box.exec()
        if never.isChecked():
            self.vm.advised = True
        return box.clickedButton() is go

    def save_pdf(self):
        """Save the pages as a PDF, to print or to send."""
        if not self.vm.is_open or not self._advise():
            return
        start = str(self.vm.path.with_suffix(".pdf"))
        path, _ = QFileDialog.getSaveFileName(
            self, say("write.pdf"), start, say("card.pdf_files")
        )
        if path:
            self.write_pdf(path)

    def write_pdf(self, path):
        """Write the pages to a file, and offer to look at it.

        Arguments:
        path -- the file
        """

        def done(well):
            """Show the PDF, where it can also be printed.

            Arguments:
            well -- True if it was written
            """
            if well:
                self.nav.tell(say("write.pdf_done", name=Path(path).name))
                self._elsewhere(path)
            else:
                self._problem(say("write.pdf_failed"))

        self.editor.print_to(path, done)

    @staticmethod
    def _elsewhere(path):
        """Open a file in the program that the computer uses for it.

        Arguments:
        path -- the file
        """
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    def _open_elsewhere(self):
        """Open the document, or a finished copy, in another program."""
        if not self._saved():
            return
        box = QMessageBox(self)
        box.setWindowTitle(say("write.in_office"))
        box.setText(say("write.which_copy"))
        role = QMessageBox.ButtonRole
        box.addButton(say("word.cancel"), role.RejectRole)
        own = box.addButton(say("write.itself"), role.ActionRole)
        copy = box.addButton(say("write.finished"), role.AcceptRole)
        box.setDefaultButton(copy)
        box.exec()
        if box.clickedButton() is own:
            self._elsewhere(self.vm.path)
        elif box.clickedButton() is copy:
            path = self.vm.finish()
            if path:
                self._elsewhere(path)

    def _copy_as(self):
        """Save a copy for LibreOffice or for an older Word."""
        if not office():
            self._problem(say("write.no_office"))
            return
        if not self._saved():
            return
        start = str(self.vm.path.with_suffix(".odt"))
        path, _ = QFileDialog.getSaveFileName(
            self, say("write.copy_as"), start, say("write.copy_files")
        )
        if path:
            self.vm.export(path)

    def _go_back_to(self, file):
        """Open an earlier version beside the newest one.

        Arguments:
        file -- the version
        """
        if self._saved():
            self.vm.go_back_to(file)
            self.nav.tell(say("write.version_open", name=self.vm.name))

    def _follow(self, address):
        """Open a link in the text, if the person wants that.

        Arguments:
        address -- where it leads
        """
        sure = QMessageBox.question(
            self,
            say("app.name"),
            say("write.follow", address=escape(address[:200])),
        )
        if sure == QMessageBox.StandardButton.Yes:
            QDesktopServices.openUrl(QUrl(address))

    # ---- the second screen ----
    def _switch(self):
        """Go to the other screen, or come back."""
        self.screens.switch()

    def _screens_changed(self):
        """Offer what is possible with the screens there are."""
        out = self.screens.is_out
        self.away.setVisible(out)
        self.titles.setVisible(out)
        for short in self.keys:
            short.setEnabled(out)
        self.leave.setVisible(out or bool(self.screens.other()))
        self.leave.setText(
            say("write.screen_back" if out else "write.screen_out")
        )

    def show_look(self):
        """Use the colours of the app, after they were changed."""
        self.editor.show_look()
