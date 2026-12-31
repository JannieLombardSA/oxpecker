"""VIEW: asks before something is deleted, and shows what will be gone."""

from PyQt6.QtWidgets import QDialog, QMessageBox

from ..model.words import count, say
from ..viewmodel import removal
from .widgets import Page, button, column, label, points, row

SHOWN = 12  # files that are named; of the rest only the number is given


class DeleteForm(QDialog):
    """What is deleted, with every file. Cancel is the safe choice."""

    def __init__(self, parent, what):
        """Make the window.

        Arguments:
        parent -- the window it belongs to
        what -- the Removal
        """
        super().__init__(parent)
        self.setObjectName("page")
        self.setWindowTitle(say("remove.title"))
        page = Page(560)
        page.box.setSpacing(8)
        page.box.addWidget(label(say("remove.ask", name=what.name), "heading"))
        if what.lost:
            page.box.addLayout(points(what.lost))
        files = what.files
        if files:
            page.box.addWidget(label(count("remove.files", len(files))))
            for file in files[:SHOWN]:
                page.box.addWidget(label(str(file), wide=True))
            if len(files) > SHOWN:
                more = count("remove.more", len(files) - SHOWN)
                page.box.addWidget(label(more, "soft"))
            page.box.addWidget(label(say("remove.bin"), "soft"))
        else:
            page.box.addWidget(label(say("remove.no_files"), "soft"))
        page.box.addStretch(1)
        keep = button(say("word.cancel"), self.reject)
        self.go = button(say("remove.do"), self.accept, "danger")
        keep.setDefault(True)
        self.go.setAutoDefault(False)
        self.setLayout(column(page, row(None, keep, self.go)))
        self.resize(620, 420)

    @staticmethod
    def agrees(parent, what):
        """Ask the person.

        Arguments:
        parent -- the part of the window that asks
        what -- the Removal

        Returns:
        True if it may be deleted.
        """
        answer = DeleteForm(parent, what).exec()
        return answer == QDialog.DialogCode.Accepted


def delete(parent, what):
    """Delete something, if the person agrees.

    Arguments:
    parent -- the part of the window that asks
    what -- the Removal

    Returns:
    True if it is gone.
    """
    return DeleteForm.agrees(parent, what) and carry_out(parent, what)


def carry_out(parent, what):
    """Delete something to which the person agreed.

    Arguments:
    parent -- the part of the window that asked
    what -- the Removal

    Returns:
    True if it is gone.
    """
    left = removal.carry_out(what)
    if not left:
        parent.window().app.told.emit(say("remove.gone", name=what.name))
        return True
    names = "\n".join(map(str, left[:SHOWN]))
    sure = QMessageBox.warning(
        parent,
        say("remove.title"),
        say("remove.no_bin", files=names),
        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
        QMessageBox.StandardButton.Cancel,
    )
    if sure != QMessageBox.StandardButton.Yes:
        return False
    left = removal.carry_out(what, forever=True)
    if left:
        names = "\n".join(map(str, left[:SHOWN]))
        QMessageBox.warning(
            parent, say("remove.title"), say("remove.stuck", files=names)
        )
    return not left
