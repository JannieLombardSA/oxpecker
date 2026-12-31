"""VIEW: lets an assistant see and use the window, as the person allows.

It only does what a person can do: look, press, type and scroll. What removes
something is recognised by its words, which are listed in the language file.
What has the property "person_only" is left alone: an assistant can neither
change its own permissions nor answer a question that is put to the person.
"""

import base64

from PyQt6.QtCore import QBuffer, QEvent, QPoint, QPointF, Qt, QTimer
from PyQt6.QtGui import (
    QContextMenuEvent,
    QKeyEvent,
    QKeySequence,
    QMouseEvent,
    QShortcut,
    QTextCursor,
    QTextDocumentFragment,
)
from PyQt6.QtWidgets import (
    QAbstractButton,
    QAbstractItemView,
    QApplication,
    QComboBox,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QScrollArea,
    QTextEdit,
    QWidget,
)

from ..model.words import raw, say

WIDEST = 1400  # pixels of a picture that is sent
SETTLE = 450  # milliseconds for the window to react
ASK_FOR = 45  # seconds the person has to answer
MOST, LONGEST = 260, 400  # things in a list; letters of one text
PERSON = "person_only"
FIELDS = (QLineEdit, QPlainTextEdit, QTextEdit)
_PRESSES = (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space)


_HELD = {
    "ctrl": Qt.KeyboardModifier.ControlModifier,
    "shift": Qt.KeyboardModifier.ShiftModifier,
    "alt": Qt.KeyboardModifier.AltModifier,
}
_KEYS = {
    name.removeprefix("Key_").lower(): key
    for name, key in Qt.Key.__members__.items()
} | {"esc": Qt.Key.Key_Escape, "enter": Qt.Key.Key_Return}


def _key_of(words):
    """Find a key by its name.

    Arguments:
    words -- for example "PageDown" or "Ctrl+F"

    Returns:
    (the Qt key, the keys held down with it). ValueError is raised if there
    is no such key.
    """
    *others, name = [part.strip().lower() for part in words.split("+")]
    held = Qt.KeyboardModifier.NoModifier
    for one in others:
        if one not in _HELD:
            raise ValueError(f"There is no key {words}")
        held |= _HELD[one]
    if name not in _KEYS:
        raise ValueError(f"There is no key {words}")
    return _KEYS[name], held


def person_only(widget):
    """Mark a part of the window that an assistant may not use.

    Arguments:
    widget -- the part

    Returns:
    The same widget.
    """
    widget.setProperty(PERSON, True)
    return widget


def _is_closed(widget):
    """Return True if a widget is in a part for the person only.

    Arguments:
    widget -- the widget
    """
    while widget:
        if widget.property(PERSON):
            return True
        widget = widget.parentWidget()
    return False


class Hands:
    """Carries out the requests that need the window."""

    def __init__(self, window, vm):
        """Start to listen for requests.

        Arguments:
        window -- the main window
        vm -- the LinkViewModel
        """
        self.window, self.vm = window, vm
        self.items = []  # what the numbers of the last list stand for
        self.scale, self.pictured = 1.0, None  # of the last picture
        self.removing = {say(k).lower() for k in raw("link.removing")}
        self.question = None
        vm.wanted.connect(self._do)
        self.actions = {
            "look": self._look,
            "go_to_page": self._go,
            "press": self._press,
            "press_at": self._press_at,
            "type_text": self._type,
            "choose": self._choose,
            "press_key": self._key,
            "scroll": self._scroll,
            "resize_window": self._resize,
        }

    def _do(self, ticket):
        """Carry out a request.

        Arguments:
        ticket -- the Ticket
        """
        try:
            self.actions[ticket.tool](ticket, **ticket.args)
        except RuntimeError:  # Qt removed the item after the last list
            ticket.refuse(
                "The page changed after the last list. Look again and use "
                "the new numbers."
            )
        except Exception as e:  # an assistant must always get an answer
            ticket.refuse(f"{e}. Look again and use the new numbers.")

    # ---- seeing ----
    def _top(self):
        """Return the window that is in front: a menu, dialog or the app."""
        return (
            QApplication.activePopupWidget()
            or QApplication.activeModalWidget()
            or self.window
        )

    @staticmethod
    def _words(widget):
        """Return the words on a widget.

        Arguments:
        widget -- the widget
        """
        if isinstance(widget, QLabel):
            text = widget.text()
            if "<" in text and widget.textFormat() != Qt.TextFormat.PlainText:
                text = QTextDocumentFragment.fromHtml(text).toPlainText()
        elif isinstance(widget, QAbstractButton):
            # "&OK" is a button with OK on it; the sign marks its short key
            text = widget.text().replace("&", "")
            text = text or widget.accessibleName() or widget.toolTip()
        elif isinstance(widget, QLineEdit):
            hidden = widget.echoMode() != QLineEdit.EchoMode.Normal
            text = "(hidden)" if hidden and widget.text() else widget.text()
        elif isinstance(widget, (QPlainTextEdit, QTextEdit)):
            text = widget.toPlainText()
        elif isinstance(widget, QComboBox):
            text = widget.currentText()
        elif isinstance(widget, QProgressBar):
            text = f"{widget.value()} of {widget.maximum()}"
        else:
            text = widget.accessibleName() or widget.toolTip()
        text = " ".join(text.split())
        return text if len(text) <= LONGEST else f"{text[:LONGEST]}\u2026"

    def _kind(self, widget):
        """Return what a widget is, or an empty text if it is of no use.

        Arguments:
        widget -- the widget
        """
        kinds = (
            (QAbstractButton, "button"),
            (QComboBox, "list"),
            (FIELDS, "field"),
            (QProgressBar, "progress"),
            (QAbstractItemView, "table"),
            (QLabel, "text"),
        )
        for kind, name in kinds:
            if isinstance(widget, kind):
                if name == "button" and widget.isCheckable():
                    return "choice"
                return name
        inside = type(widget).__name__
        if inside == "QWebEngineView":
            return "web page"
        return "printed pages" if inside == "PrintedPages" else ""

    def _line(self, number, widget, kind):
        """Describe a widget in one line.

        Arguments:
        number -- its number
        widget -- the widget
        kind -- from _kind()

        Returns:
        The line.
        """
        notes = []
        if kind == "choice":
            notes.append("on" if widget.isChecked() else "off")
        if kind == "list":
            options = [widget.itemText(i) for i in range(widget.count())]
            notes.append(f"options: {' | '.join(options)[:LONGEST]}")
        if kind == "field":
            if widget.accessibleName():
                notes.append(f"name: {widget.accessibleName()}")
            hint = getattr(widget, "placeholderText", str)()
            if hint:
                notes.append(f"hint: {hint}")
            if widget.isReadOnly():
                notes.append("read only")
        if not widget.isEnabled():
            notes.append("cannot be used now")
        if widget.hasFocus():
            notes.append("has the keyboard")
        if widget.visibleRegion().isEmpty():
            notes.append("out of view")
        extra = f" ({'; '.join(notes)})" if notes else ""
        return f"{number}. {kind}: {self._words(widget)}{extra}"

    def _list(self, texts=True):
        """Number everything in the front window.

        Arguments:
        texts -- True to list plain texts too

        Returns:
        The list as text.
        """
        top, self.items, lines = self._top(), [], []
        if isinstance(top, QMenu):
            for action in top.actions():
                if action.isSeparator() or not action.isVisible():
                    continue
                self.items.append((top, action))
                more = " (opens a menu)" if action.menu() else ""
                off = "" if action.isEnabled() else " (cannot be used now)"
                n = len(self.items)
                lines.append(f"{n}. menu entry: {action.text()}{more}{off}")
            return "A menu is open:\n" + "\n".join(lines)
        if _is_closed(top):
            return "A question is open that only the person can answer."
        for widget in top.findChildren(QWidget):
            kind = self._kind(widget)
            if not kind or not widget.isVisibleTo(top):
                continue
            if _is_closed(widget) or widget.window() is not top:
                continue
            if isinstance(widget.parentWidget(), (QComboBox, FIELDS)):
                continue  # a part of a field that is listed already
            if kind == "text" and not (texts and self._words(widget)):
                continue
            self.items.append((widget, None))
            lines.append(self._line(len(self.items), widget, kind))
            if len(lines) >= MOST:
                lines.append("There is more. Scroll or open a part of it.")
                break
        name = top.windowTitle() or say("app.name")
        where = "" if top is not self.window else f", page {self.vm.here}"
        return f"In front: {name}{where}\n" + "\n".join(lines)

    def _picture(self):
        """Return a picture of the front window as MCP content."""
        top = self._top()
        shot = top.grab()
        real = shot.deviceIndependentSize()
        if shot.width() > WIDEST:
            smooth = Qt.TransformationMode.SmoothTransformation
            shot = shot.scaledToWidth(WIDEST, smooth)
        self.scale = real.width() / max(1, shot.width())
        self.pictured = top
        store = QBuffer()
        store.open(QBuffer.OpenModeFlag.WriteOnly)
        shot.save(store, "PNG")
        data = base64.b64encode(bytes(store.data())).decode()
        return {"type": "image", "data": data, "mimeType": "image/png"}

    def _look(self, ticket, picture=True, texts=True):
        """Show the window.

        Arguments:
        ticket -- the Ticket
        picture -- False to give only the list
        texts -- True to list plain texts too
        """
        content = [{"type": "text", "text": self._list(texts)}]
        if picture:
            content.insert(0, self._picture())
        ticket.answer({"content": content, "isError": False})

    def _after(self, ticket, did):
        """Answer once the window has reacted, with what is there now.

        Arguments:
        ticket -- the Ticket
        did -- what was done, in words
        """

        def tell():
            """Give the new list, without the plain texts."""
            text = did
            try:
                if self.vm.settings.may("see"):
                    if self.window.message.isVisible():
                        text += f"\nMessage: {self.window.said.text()}"
                    text += f"\n{self._list(texts=False)}"
            except RuntimeError as e:
                text += f"\nThe window is changing ({e}). Look again."
            ticket.answer(text)

        QTimer.singleShot(SETTLE, tell)

    # ---- using ----
    def _item(self, number):
        """Return what a number stands for, or raise ValueError.

        Arguments:
        number -- from the last list
        """
        if not 1 <= int(number) <= len(self.items):
            raise ValueError(f"There is no item {number}")
        widget, action = self.items[int(number) - 1]
        self._check(widget)
        if not (action or widget).isEnabled():
            raise ValueError(f"Item {number} cannot be used now")
        return widget, action

    def _check(self, widget):
        """Raise ValueError if a widget may not be used.

        Arguments:
        widget -- the widget
        """
        top = self._top()
        if _is_closed(widget) or _is_closed(top):
            raise ValueError("Only the person can use this")
        if widget.window() is not top and widget is not top:
            raise ValueError("Something else is in front of this item")

    def _removes(self, text):
        """Return True if something with these words removes something.

        Arguments:
        text -- the words on a button or menu entry
        """
        return text.strip().lower() in self.removing

    def _with_leave(self, ticket, words, go_on):
        """Go on at once, or first ask for permission to remove.

        Arguments:
        ticket -- the Ticket
        words -- the words on what is pressed
        go_on -- does it
        """
        leave = "yes"
        if self._removes(words):
            leave = self.vm.may_delete()
        if leave == "no":
            self.vm.record(ticket, "refused")
            ticket.refuse(
                f"\u201c{words}\u201d removes something, and the person has "
                "not allowed that. Tell them what you want to remove and why."
            )
        elif leave == "yes":
            go_on()
        else:
            self._ask(ticket, words, go_on)

    def _ask(self, ticket, words, go_on):
        """Ask the person whether something may be removed.

        Arguments:
        ticket -- the Ticket
        words -- the words on what is pressed
        go_on -- does it
        """
        if self.question:
            raise ValueError("The person is being asked something already")
        buttons = QMessageBox.StandardButton
        text = say("link.ask_remove", who=ticket.who, what=words)
        box = person_only(QMessageBox(self._top()))
        box.setWindowTitle(say("app.name"))
        box.setIcon(QMessageBox.Icon.Question)
        box.setText(text)
        box.setStandardButtons(buttons.Yes | buttons.No)
        box.setDefaultButton(buttons.No)
        self.question = box
        clock = QTimer(box, singleShot=True, interval=ASK_FOR * 1000)
        clock.timeout.connect(box.reject)
        clock.start()

        def answered(result):
            """Do it, or say that the person refused.

            Arguments:
            result -- the button that was pressed
            """
            self.question = None
            box.deleteLater()
            if result == buttons.Yes:
                self.vm.record(ticket, "approved")
                QTimer.singleShot(0, go_on)
                return
            self.vm.record(ticket, "refused")
            ticket.refuse("The person said no, or did not answer in time.")

        box.finished.connect(answered)
        box.open()

    def _go(self, ticket, page):
        """Open a page of the menu.

        Arguments:
        ticket -- the Ticket
        page -- its name
        """
        self._check(self.window)
        if page not in self.window.buttons:
            raise ValueError(f"There is no page {page}")
        self.window.go(page)
        self._after(ticket, f"The page {page} is open.")

    def _press(self, ticket, item, right=False):
        """Press an item.

        Arguments:
        ticket -- the Ticket
        item -- its number
        right -- True for the right mouse button
        """
        widget, action = self._item(item)
        if action:
            self._press_entry(ticket, widget, action)
            return
        words = self._words(widget)
        self._show(widget)

        def go_on():
            """Press it. What it opens may keep this function waiting."""
            self._after(ticket, f"Pressed: {words}")
            if isinstance(widget, QAbstractButton) and not right:
                QTimer.singleShot(0, widget.click)
            else:
                self._click(widget, widget.rect().center(), right)

        self._with_leave(ticket, words, go_on)

    def _press_entry(self, ticket, menu, action):
        """Choose an entry of a menu.

        Arguments:
        ticket -- the Ticket
        menu -- the QMenu
        action -- the entry
        """

        def go_on():
            """Choose it the way a mouse does, so that the menu closes."""
            self._after(ticket, f"Chosen: {action.text()}")
            self._click(menu, menu.actionGeometry(action).center())

        self._with_leave(ticket, action.text(), go_on)

    def _click(self, widget, place, right=False):
        """Send the events of a mouse click.

        Arguments:
        widget -- where to
        place -- the place in the widget
        right -- True for the right mouse button
        """
        inner = widget.childAt(place)
        if inner:
            place, widget = inner.mapFrom(widget, place), inner
        target = widget.focusProxy() or widget  # a web page has one
        kinds, buttons = QEvent.Type, Qt.MouseButton
        key = buttons.RightButton if right else buttons.LeftButton
        spot, there = QPointF(place), QPointF(widget.mapToGlobal(place))
        none = Qt.KeyboardModifier.NoModifier
        for kind, held in (
            (kinds.MouseMove, buttons.NoButton),
            (kinds.MouseButtonPress, key),
            (kinds.MouseButtonRelease, buttons.NoButton),
        ):
            one = buttons.NoButton if kind == kinds.MouseMove else key
            event = QMouseEvent(kind, spot, there, one, held, none)
            QApplication.postEvent(target, event)
        if right:
            mouse = QContextMenuEvent.Reason.Mouse
            event = QContextMenuEvent(mouse, place, there.toPoint())
            QApplication.postEvent(target, event)

    def _press_at(self, ticket, x, y, right=False):
        """Press a place in the last picture.

        Arguments:
        ticket -- the Ticket
        x, y -- the place, in pixels of the picture
        right -- True for the right mouse button
        """
        top = self._top()
        if self.pictured is not top:
            raise ValueError("The picture is out of date")
        place = QPoint(round(x * self.scale), round(y * self.scale))
        widget = top.childAt(place) or top
        self._check(widget)
        if isinstance(top, QMenu):
            action = top.actionAt(place)
            if not action:
                raise ValueError("There is nothing there")
            self._press_entry(ticket, top, action)
            return
        owner = widget
        while owner and not isinstance(owner, QAbstractButton):
            owner = owner.parentWidget()
        words = self._words(owner) if owner else ""

        def go_on():
            """Press there."""
            self._after(ticket, f"Pressed at {x}, {y}. {words}")
            self._click(widget, widget.mapFrom(top, place), right)

        self._with_leave(ticket, words, go_on)

    def _type(self, ticket, item, text, add=False, enter=False):
        """Type in a field.

        Arguments:
        ticket -- the Ticket
        item -- its number
        text -- what to type
        add -- True to keep what is there
        enter -- True to press Enter afterwards
        """
        widget, _ = self._item(item)
        if self._kind(widget) not in ("field", "list", "web page"):
            raise ValueError(f"Item {item} is no field to type in")
        self._show(widget)
        widget.setFocus()
        if isinstance(widget, QComboBox) and widget.isEditable():
            widget = widget.lineEdit()
        if isinstance(widget, FIELDS):
            if widget.isReadOnly():
                raise ValueError("This field can only be read")
            if not add:
                widget.selectAll()
            if isinstance(widget, QLineEdit):
                if add:
                    widget.end(False)
                widget.insert(text)
            else:
                if add:
                    widget.moveCursor(QTextCursor.MoveOperation.End)
                widget.insertPlainText(text)
        else:
            for letter in text:  # a web page has fields of its own
                self._send(widget.focusProxy() or widget, 0, letter)
        if enter:
            target = widget.focusProxy() or widget
            QTimer.singleShot(0, lambda: self._send(target, _PRESSES[0], "\r"))
        self._after(ticket, "Typed.")

    @staticmethod
    def _send(widget, key, text="", modifiers=Qt.KeyboardModifier(0)):
        """Send a key to a widget.

        Arguments:
        widget -- where to
        key -- the Qt key
        text -- the letter it gives
        modifiers -- the keys held down with it
        """
        for kind in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease):
            event = QKeyEvent(kind, int(key), modifiers, text)
            QApplication.postEvent(widget, event)

    def _choose(self, ticket, item, option):
        """Choose from a drop-down list.

        Arguments:
        ticket -- the Ticket
        item -- its number
        option -- the entry
        """
        widget, _ = self._item(item)
        if not isinstance(widget, QComboBox):
            raise ValueError(f"Item {item} is no drop-down list")
        place = widget.findText(option)
        if place < 0:
            raise ValueError(f"There is no entry {option}")

        def go_on():
            """Choose it, and tell the app as if a person did."""
            self._after(ticket, f"Chosen: {option}")
            widget.setCurrentIndex(place)
            widget.activated.emit(place)
            widget.textActivated.emit(option)

        self._with_leave(ticket, option, go_on)

    def _key(self, ticket, key):
        """Press a key.

        Arguments:
        ticket -- the Ticket
        key -- for example "Escape" or "Ctrl+F"
        """
        code, held = _key_of(key)
        top = self._top()
        self._check(top)
        target = QApplication.focusWidget()
        if not target or target.window() is not top:
            target = top.focusWidget() or top
        if not target.isVisible():
            target = top  # it is on a page that is not shown
        self._check(target)
        presses = code in _PRESSES
        words = ""
        if presses and isinstance(target, QMenu) and target.activeAction():
            words = target.activeAction().text()
        elif presses and isinstance(target, QAbstractButton):
            words = self._words(target)

        def go_on():
            """Press it."""
            self._after(ticket, f"Pressed the key {key}.")
            letter = " " if code == Qt.Key.Key_Space else ""
            if len(key) == 1:
                letter = key
            QApplication.instance().setActiveWindow(top)
            wanted = QKeySequence(key)
            types = isinstance(target, FIELDS) and not held
            for one in () if types else top.findChildren(QShortcut):
                there = one.parent() and one.parent().isVisible()
                if there and one.isEnabled() and one.key() == wanted:
                    one.activated.emit()
                    return
            self._send(target, code, letter, held)

        self._with_leave(ticket, words, go_on)

    @staticmethod
    def _show(widget):
        """Scroll until a widget is in view.

        Arguments:
        widget -- the widget
        """
        parent = widget.parentWidget()
        while parent:
            if isinstance(parent, QScrollArea):
                parent.ensureWidgetVisible(widget, 40, 80)
            parent = parent.parentWidget()

    def _scroll(self, ticket, item=0, screens=1):
        """Scroll the page, or bring an item into view.

        Arguments:
        ticket -- the Ticket
        item -- the number of an item, or 0
        screens -- how many screens down; less than 0 for up
        """
        if item:
            self._show(self._item(item)[0])
            self._after(ticket, "It is in view.")
            return
        top = self._top()
        self._check(top)
        # The largest part that can be scrolled is the page itself.
        best, size = None, 0
        for area in top.findChildren(QWidget):
            bar = getattr(area, "verticalScrollBar", None)
            if not bar or not area.isVisible() or _is_closed(area):
                continue
            room = area.width() * area.height()
            if bar().maximum() > 0 and room > size:
                best, size = bar(), room
        if not best:
            raise ValueError("There is nothing to scroll")
        best.setValue(best.value() + round(best.pageStep() * screens))
        self._after(ticket, f"At {best.value()} of {best.maximum()}.")

    def _resize(self, ticket, width, height):
        """Change the size of the window.

        Arguments:
        ticket -- the Ticket
        width, height -- in pixels, or 0 to fill the screen
        """
        self._check(self.window)
        if not width or not height:
            self.window.showMaximized()
        else:
            self.window.showNormal()
            self.window.resize(int(width), int(height))
        self._after(ticket, "The window has its new size.")
