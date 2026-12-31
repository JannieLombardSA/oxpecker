"""VIEW: the light editor, for a computer with little memory free.

It is an ordinary text box of Qt, without the web engine. It has the same
signals and functions as the full editor in editor_view.py, so the page does
not need to know which of the two is open.
"""

from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtGui import (
    QFont,
    QKeySequence,
    QTextBlockFormat,
    QTextCharFormat,
    QTextCursor,
)
from PyQt6.QtWidgets import QComboBox, QTextEdit, QWidget

from ..model.words import raw, say
from ..viewmodel import light_vm as light
from . import theme
from .editor_view import Bridge
from .widgets import Flow, button, column

# Our own properties of letters and paragraphs. The numbers are free to use.
_KEPT, _BASE, _SOURCE, _STYLE = (
    QTextCharFormat.Property.UserProperty + i for i in range(1, 5)
)
_SIZES = {"Title": 18, "Heading1": 15, "Heading2": 13, "Heading3": 12}
_TEXT = 12  # points
_SHUT = -1  # the source of a paragraph that is new
_REST = 400  # milliseconds without typing before the app is told
_MOVES = (
    QKeySequence.StandardKey.Copy,
    QKeySequence.StandardKey.SelectAll,
    QKeySequence.StandardKey.Save,
    QKeySequence.StandardKey.Print,
    QKeySequence.StandardKey.Undo,
    QKeySequence.StandardKey.Redo,
)
_REMOVERS = (Qt.Key.Key_Backspace, Qt.Key.Key_Delete)
_SCALES = {
    "superscript": QTextCharFormat.VerticalAlignment.AlignSuperScript,
    "subscript": QTextCharFormat.VerticalAlignment.AlignSubScript,
}


class _Box(QTextEdit):
    """The text box. It does not let the closed parts be damaged."""

    refused = pyqtSignal()
    divided = pyqtSignal()  # Enter was pressed

    def _shut(self):
        """Return True if an edit here would damage a closed part."""
        cursor = self.textCursor()
        start = self.document().findBlock(cursor.selectionStart())
        end = self.document().findBlock(cursor.selectionEnd())
        while True:
            if start.blockFormat().property(_STYLE) == light.KEPT:
                return True
            if start == end:
                return False
            start = start.next()

    def _next_to(self, key):
        """Return True if a key would join text to a closed part.

        Arguments:
        key -- the event
        """
        cursor = self.textCursor()
        if cursor.hasSelection():
            return False
        block = cursor.block()
        if key.key() == Qt.Key.Key_Backspace:
            near = block.previous() if cursor.atBlockStart() else None
        elif key.key() == Qt.Key.Key_Delete:
            near = block.next() if cursor.atBlockEnd() else None
        else:
            near = None
        return bool(
            near
            and near.isValid()
            and near.blockFormat().property(_STYLE) == light.KEPT
        )

    def _leave_kept(self):
        """Move out of a citation, because nothing is typed inside one.

        Returns:
        The number of the kept part before the cursor, or None.
        """
        cursor = self.textCursor()
        doc = self.document()

        def kept(at):
            """Return the number of the kept part at a place, or None.

            Arguments:
            at -- the place of the letter
            """
            if at < 0:
                return None
            look = QTextCursor(doc)
            look.setPosition(at)
            if look.atBlockEnd():
                return None
            look.setPosition(at + 1)
            return look.charFormat().property(_KEPT)

        at = cursor.position()
        here = kept(at)
        if here is not None and here == kept(at - 1):
            while kept(at) == here:
                at += 1
            cursor.setPosition(at)
            self.setTextCursor(cursor)
        return kept(at - 1)

    def keyPressEvent(self, event):
        """Refuse a key that would damage a closed part (called by Qt).

        Arguments:
        event -- the key
        """
        types = event.key() in _REMOVERS or (
            bool(event.text()) and not any(event.matches(k) for k in _MOVES)
        )
        if types and (self._shut() or self._next_to(event)):
            self.refused.emit()
            return
        if types and not self.textCursor().hasSelection():
            before = self._leave_kept()
            back = event.key() == Qt.Key.Key_Backspace
            if before is not None and back:
                self._take_out(before)
                return
            if before is not None:
                self.setCurrentCharFormat(QTextCharFormat())
        super().keyPressEvent(event)
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.divided.emit()

    def _take_out(self, number):
        """Delete a kept part before the cursor as a whole.

        Arguments:
        number -- its number
        """
        cursor = self.textCursor()
        left = QTextCursor.MoveOperation.Left
        keep = QTextCursor.MoveMode.KeepAnchor
        while cursor.charFormat().property(_KEPT) == number:
            if not cursor.movePosition(left, keep):
                break
            if cursor.atBlockStart():
                break
        cursor.removeSelectedText()

    def insertFromMimeData(self, source):
        """Paste only letters (called by Qt).

        Arguments:
        source -- what is pasted
        """
        if self._shut():
            self.refused.emit()
        elif source.hasText():
            self._leave_kept()
            self.textCursor().insertText(source.text(), QTextCharFormat())


class LightView(QWidget):
    """The light editor with its few buttons."""

    failed = pyqtSignal(str)
    crashed = pyqtSignal()  # never: it is here because the other one has it
    refused = pyqtSignal(str)

    def __init__(self):
        """Make the editor without a document."""
        super().__init__()
        self.setObjectName("page")
        self.bridge = Bridge(self)
        self.is_ready, self.vm = False, None
        self.clean = True  # False if something was typed since the last save
        self.box = _Box()
        self.box.setCursorWidth(3)  # pixels: easy to find on a page
        self.box.setProperty("role", "writing")
        self.box.setAcceptRichText(False)
        self.box.setUndoRedoEnabled(True)
        self.style = QComboBox()
        for name, words in raw("light.styles").items():
            self.style.addItem(words, name)
        self.style.activated.connect(self._set_style)
        bold = button(say("light.bold"), self._bold)
        italic = button(say("light.italic"), self._italic)
        whole = column(Flow(self.style, bold, italic), self.box)
        whole.setContentsMargins(0, 0, 0, 0)
        whole.setStretch(1, 1)
        self.setLayout(whole)
        self.rest = QTimer(self, singleShot=True, interval=_REST)
        self.rest.timeout.connect(self.bridge.touched)
        self.box.document().contentsChanged.connect(self._typed)
        self.box.cursorPositionChanged.connect(self._moved)
        self.box.divided.connect(self._after_heading)
        self.box.refused.connect(
            lambda: self.refused.emit(say("light.only_full"))
        )

    def edit(self, what):
        """Undo, redo, cut, copy, paste, or choose everything.

        Arguments:
        what -- "undo", "redo", "cut", "copy", "paste" or "all"
        """
        self.box.setFocus()
        getattr(self.box, "selectAll" if what == "all" else what)()

    def find(self, text):
        """Show the next place with some words, from the top after the last.

        Arguments:
        text -- the words
        """
        if text and not self.box.find(text):
            self.box.moveCursor(QTextCursor.MoveOperation.Start)
            self.box.find(text)

    @property
    def web(self):
        """Return the text box, as the other editor returns its page."""
        return self.box if self.is_ready else None

    # ---- opening ----
    def open(self, data, _author):
        """Show a document.

        Arguments:
        data -- the content of a .docx file
        _author -- the name for comments, which are not made here

        Returns:
        True.
        """
        self.is_ready = False
        self.vm = light.LightViewModel(data)
        self.box.clear()
        cursor = self.box.textCursor()
        cursor.beginEditBlock()
        for i, block in enumerate(self.vm.blocks):
            if i:
                cursor.insertBlock()
            self._show_block(cursor, block, i)
        cursor.endEditBlock()
        self.box.document().clearUndoRedoStacks()
        self.box.moveCursor(QTextCursor.MoveOperation.Start)
        self.is_ready = self.clean = True
        self.rest.stop()
        QTimer.singleShot(0, lambda: self.bridge.pages(1, 1))
        return True

    def _show_block(self, cursor, block, number):
        """Write one block at the cursor.

        Arguments:
        cursor -- where it goes
        block -- the Block
        number -- its place in the document
        """
        shut = block.style == light.KEPT
        look = QTextBlockFormat()
        look.setProperty(_SOURCE, number)
        look.setProperty(_STYLE, block.style)
        look.setBottomMargin(8)
        if shut:
            look.setBackground(theme.qcolour("line"))
        cursor.setBlockFormat(look)
        # Letters typed in an empty paragraph get this look.
        plain = self._letters(light.Piece(""), block.style)
        cursor.setBlockCharFormat(plain)
        for piece in block.pieces:
            text = piece.text.replace("\n", "\u2028")  # a line, not a block
            cursor.insertText(text, self._letters(piece, block.style))

    def _letters(self, piece, style):
        """Return the look of a piece.

        Arguments:
        piece -- the Piece
        style -- the style of its paragraph
        """
        look = QTextCharFormat()
        head = style in _SIZES
        look.setFontPointSize(_SIZES.get(style, _TEXT))
        weight = QFont.Weight.Bold if piece.bold or head else None
        if weight:
            look.setFontWeight(weight)
        look.setFontItalic(piece.italic)
        look.setFontUnderline(piece.under)
        if piece.raised in _SCALES:
            look.setVerticalAlignment(_SCALES[piece.raised])
        if piece.kept is not None:
            look.setProperty(_KEPT, self.vm.keep(piece))
            look.setForeground(theme.qcolour("accent"))
        if piece.base is not None:
            look.setProperty(_BASE, self.vm.keep_base(piece))
        return look

    # ---- giving it back ----
    def _blocks(self):
        """Return what is in the box as a list of Block."""
        out, block = [], self.box.document().firstBlock()
        while block.isValid():
            out.append(self._read(block))
            block = block.next()
        return out

    def _read(self, block):
        """Return one paragraph of the box as a Block.

        Arguments:
        block -- the QTextBlock
        """
        look = block.blockFormat()
        number, style = look.property(_SOURCE), look.property(_STYLE) or ""
        source = None
        if number is not None and number != _SHUT:
            source = self.vm.blocks[number].source
        made = light.Block(style, [], source)
        if style == light.KEPT:
            return made
        last = None
        parts = block.begin()
        while not parts.atEnd():
            fragment = parts.fragment()
            letters = fragment.charFormat()
            kept = letters.property(_KEPT)
            text = fragment.text().replace("\u2028", "\n")
            if kept is None:
                made.pieces.append(self._piece(text, letters, style))
            elif kept != last:
                made.pieces.append(light.Piece(text, kept=self.vm.kept[kept]))
            else:
                made.pieces[-1].text += text
            last = kept
            parts += 1
        return made

    def _piece(self, text, letters, style):
        """Return letters of the box as a Piece.

        Arguments:
        text -- the letters
        letters -- their look
        style -- the style of the paragraph
        """
        base = letters.property(_BASE)
        raised = {v: k for k, v in _SCALES.items()}
        bold = letters.fontWeight() >= QFont.Weight.Bold
        return light.Piece(
            text,
            bold and style not in _SIZES,  # a heading is bold by its style
            letters.fontItalic(),
            letters.fontUnderline(),
            raised.get(letters.verticalAlignment(), ""),
            base=None if base is None else self.vm.bases[base],
        )

    def ask(self, ticket):
        """Give the document through the bridge.

        Arguments:
        ticket -- a number that comes back with it
        """
        self.clean = True
        self.rest.stop()
        try:
            data = self.vm.write(self._blocks())
        except (ValueError, OSError) as e:
            self.failed.emit(str(e))
            data = b""
        self.bridge.given.emit(ticket, data)

    def release(self):
        """Forget the document."""
        self.is_ready = False
        self.rest.stop()
        self.box.clear()
        self.vm = None

    # ---- typing ----
    def _typed(self):
        """Tell the app that something changed, once the typing rests."""
        if self.is_ready:
            self.clean = False
            self.rest.start()

    def _moved(self):
        """Show the style of the paragraph with the cursor."""
        look = self.box.textCursor().blockFormat()
        found = self.style.findData(look.property(_STYLE) or "")
        self.style.setCurrentIndex(found)

    def _set_style(self, i):
        """Give the paragraph another style.

        Arguments:
        i -- its place in the list
        """
        cursor = self.box.textCursor()
        look, style = cursor.blockFormat(), self.style.itemData(i)
        if look.property(_STYLE) == light.KEPT:
            self._moved()
            return
        look.setProperty(_STYLE, style)
        cursor.beginEditBlock()
        cursor.setBlockFormat(look)
        cursor.movePosition(QTextCursor.MoveOperation.StartOfBlock)
        cursor.movePosition(
            QTextCursor.MoveOperation.EndOfBlock,
            QTextCursor.MoveMode.KeepAnchor,
        )
        letters = QTextCharFormat()
        letters.setFontPointSize(_SIZES.get(style, _TEXT))
        heavy = QFont.Weight.Bold if style in _SIZES else QFont.Weight.Normal
        letters.setFontWeight(heavy)
        cursor.mergeCharFormat(letters)
        cursor.mergeBlockCharFormat(letters)
        cursor.endEditBlock()
        self.box.setFocus()

    def _after_heading(self):
        """Go on with ordinary text after a heading."""
        look = self.box.textCursor().blockFormat()
        if look.property(_STYLE) in _SIZES:
            self._set_style(self.style.findData(""))

    def _bold(self):
        """Make the text bold, or not."""
        heavy = self.box.fontWeight() >= QFont.Weight.Bold
        self.box.setFontWeight(
            QFont.Weight.Normal if heavy else QFont.Weight.Bold
        )
        self.box.setFocus()

    def _italic(self):
        """Make the text italic, or not."""
        self.box.setFontItalic(not self.box.fontItalic())
        self.box.setFocus()

    # ---- what the app asks ----
    def has_changes(self, answer):
        """Look whether something was typed since the last save.

        Arguments:
        answer -- called with True or False
        """
        QTimer.singleShot(0, lambda: answer(not self.clean))

    def _is_shut(self):
        """Return True if nothing can be put at the cursor."""
        look = self.box.textCursor().blockFormat()
        return look.property(_STYLE) == light.KEPT

    def cite(self, code, text, answer):
        """Put a citation at the cursor.

        Arguments:
        code -- its code
        text -- what it shows
        answer -- called with True if it is there
        """
        if self._is_shut():
            answer(False)
            return
        cursor = self.box.textCursor()
        style = cursor.blockFormat().property(_STYLE) or ""
        if style == "Title":
            answer("title")
            return
        before = cursor.block().text()[: cursor.positionInBlock()][-1:]
        plain = self._letters(light.Piece(""), style)
        if before and before not in " ([\u2014-":
            cursor.insertText(" ", plain)
        piece = light.citation(code, text)
        cursor.insertText(text, self._letters(piece, style))
        self.box.setTextCursor(cursor)
        self.box.setCurrentCharFormat(plain)
        self.box.setFocus()
        self._tell_codes()
        answer(True)

    def _tell_codes(self):
        """Tell the app which citations are in the text."""
        codes = [
            code
            for block in self._blocks()
            for piece in block.pieces
            if (code := light.code_of(piece))
        ]
        self.bridge.told_codes(codes)

    def write(self, codes, texts, listed):
        """Show what the citations and the reference list say now.

        Arguments:
        codes -- their codes, which are in the document already
        texts -- a text for each
        listed -- the paragraphs of the reference list
        """
        if not self.is_ready:
            return
        left, document = iter(texts), self.box.document()
        change = QTextCursor(document)
        change.beginEditBlock()
        block = document.firstBlock()
        while block.isValid():
            self._write_block(change, block, left, listed)
            block = block.next()
        change.endEditBlock()

    def _write_block(self, change, block, left, listed):
        """Bring one paragraph up to date.

        Arguments:
        change -- a cursor to write with
        block -- the QTextBlock
        left -- the texts of the citations that are still to come
        listed -- the paragraphs of the reference list
        """
        number = block.blockFormat().property(_SOURCE)
        style = block.blockFormat().property(_STYLE)
        keep = QTextCursor.MoveMode.KeepAnchor
        if style == light.KEPT:
            text = self.vm.list_text(number, listed)
            if text is not None:
                change.setPosition(block.position())
                end = block.position() + block.length() - 1
                change.setPosition(end, keep)
                look = self._letters(light.Piece(""), "")
                change.insertText(text.replace("\n", "\u2028"), look)
            return
        places, parts = [], block.begin()
        while not parts.atEnd():
            fragment = parts.fragment()
            kept = fragment.charFormat().property(_KEPT)
            if kept is not None:
                if self.vm.code(kept):
                    places.append((fragment, kept, next(left, None)))
            parts += 1
        for fragment, kept, text in reversed(places):
            if text is None or text == fragment.text():
                continue
            self.vm.change_citation(kept, text)
            look = fragment.charFormat()
            change.setPosition(fragment.position())
            change.setPosition(fragment.position() + fragment.length(), keep)
            change.insertText(text, look)

    def write_names(self, names):
        """Write scientific names in italics.

        Arguments:
        names -- the names
        """
        if not self.is_ready:
            return
        slanted = QTextCharFormat()
        slanted.setFontItalic(True)
        exact = self.box.document().FindFlag.FindCaseSensitively
        for name in names:
            words = name.removesuffix(" spp.").removesuffix(" sp.")
            found = self.box.document().find(words, 0, exact)
            while not found.isNull():
                shut = found.blockFormat().property(_STYLE) == light.KEPT
                if not shut and not found.charFormat().fontItalic():
                    found.mergeCharFormat(slanted)
                found = self.box.document().find(words, found, exact)

    def has_list(self, answer):
        """Look for the place of the reference list.

        Arguments:
        answer -- called with True or False
        """
        answer(self.vm.has_list)

    def add_contents(self):
        """Say that this needs the full editor."""
        self.refused.emit(say("light.only_full"))

    refresh_fields = add_contents

    def type_text(self, text):
        """Put text at the cursor.

        Arguments:
        text -- plain text
        """
        if not self._is_shut():
            style = self.box.textCursor().blockFormat().property(_STYLE)
            look = self._letters(light.Piece(""), style or "")
            self.box.textCursor().insertText(text, look)
            self.box.setFocus()

    def print_to(self, path, done):
        """Let LibreOffice make a PDF, because there are no pages here.

        Arguments:
        path -- the file
        done -- called with True if it was written
        """
        problem = self.vm.to_pdf(self._blocks(), path)
        if problem:
            self.refused.emit(problem)
        done(not problem)

    def show_look(self):
        """Use the colours of the app. Qt does it by itself."""
