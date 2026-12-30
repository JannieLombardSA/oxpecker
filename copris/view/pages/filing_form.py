"""VIEW: shows which files will be moved, before anything moves."""

from ...model.words import say
from ..widgets import Card, label
from .record_form import Form


class FilingForm(Form):
    """Every file with its old and its new place."""

    def __init__(self, parent, lines):
        """Make the form.

        Arguments:
        parent -- the page it belongs to
        lines -- (old place, new place, True if the old one stays)
        """
        super().__init__(parent, say("filing.form"), say("filing.form_text"))
        for old, new, copied in lines:
            how = say("filing.copy" if copied else "filing.becomes")
            self.page.box.addWidget(
                Card(
                    label(old, "soft", wide=True),
                    label(how, "soft"),
                    label(new, "strong", wide=True),
                )
            )
        self.finish(say("filing.do"), self.accept)
        self.resize(860, 640)
