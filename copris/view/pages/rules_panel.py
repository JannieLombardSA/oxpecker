"""VIEW: what is asked of the document, and the species names in it."""

from datetime import date

from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QLineEdit,
    QMessageBox,
    QVBoxLayout,
)

from ...model.words import raw, say
from ..widgets import (
    Card,
    Flow,
    Note,
    Page,
    button,
    clear,
    column,
    label,
    row,
)

_ROLES = {"met": "", "not": "strong", "self": "soft"}


class RulesForm(QDialog):
    """Asks for the requirements of a person's own."""

    def __init__(self, parent, start):
        """Make the form.

        Arguments:
        parent -- the window it belongs to
        start -- requirements to begin with, or an empty dictionary
        """
        super().__init__(parent)
        self.setObjectName("page")
        self.setWindowTitle(say("rules.form.title"))
        self.style = start.get("style", "")
        self.name = QLineEdit(
            start.get("name", ""), placeholderText=say("rules.form.name_hint")
        )
        self.source = QLineEdit(start.get("source", ""))
        self.numbers = {}
        page = Page()
        page.box.setSpacing(8)
        for text, one in (
            ("rules.form.name", self.name),
            ("rules.form.source", self.source),
        ):
            page.box.addWidget(label(say(text), "strong"))
            page.box.addWidget(one)
        page.box.addWidget(label(say("rules.form.help"), "soft"))
        for name, words in raw("rules.numbers").items():
            value = start.get(name)
            field = QLineEdit("" if value is None else f"{value:g}")
            field.setMaximumWidth(120)
            self.numbers[name] = field
            line = row(label(words), field)
            line.setStretch(0, 1)
            page.box.addLayout(line)
        self.lists = {}
        for name in ("spacing", "fonts", "sizes"):
            values = [
                v if isinstance(v, str) else f"{v:g}"
                for v in start.get(name, [])
            ]
            field = QLineEdit(", ".join(values))
            self.lists[name] = field
            page.box.addWidget(label(say(f"rules.form.{name}"), "strong"))
            page.box.addWidget(field)
        self.numbered = QCheckBox(say("rules.form.line_numbers"))
        self.numbered.setChecked(bool(start.get("line_numbers")))
        page.box.addWidget(self.numbered)
        self.headings = Note("\n".join(start.get("headings", [])))
        self.notes = Note("\n".join(start.get("notes", [])))
        for name, field in (
            ("headings", self.headings),
            ("notes", self.notes),
        ):
            page.box.addWidget(label(say(f"rules.form.{name}"), "strong"))
            page.box.addWidget(field)
        self.save = button(say("word.save"), self.accept, "main", "save")
        self.save.setEnabled(bool(self.name.text().strip()))
        self.name.textChanged.connect(
            lambda text: self.save.setEnabled(bool(text.strip()))
        )
        self.setLayout(
            column(
                page,
                row(None, button(say("word.cancel"), self.reject), self.save),
            )
        )
        self.resize(560, 680)

    @staticmethod
    def _number(text):
        """Return a number that was typed, or None.

        Arguments:
        text -- with a point or a comma, and perhaps spaces
        """
        try:
            value = float(text.replace(" ", "").replace(",", "."))
        except ValueError:
            return None
        return int(value) if value == int(value) else value

    @property
    def answers(self):
        """Return the requirements as a dictionary."""
        numbers = {k: self._number(f.text()) for k, f in self.numbers.items()}
        lists = {
            k: [v.strip() for v in f.text().split(",") if v.strip()]
            for k, f in self.lists.items()
        }
        for name in ("spacing", "sizes"):
            found = [self._number(v) for v in lists[name]]
            lists[name] = [v for v in found if v]
        return {
            "name": self.name.text().strip(),
            "group": "own",
            "kind": "",
            "source": self.source.text().strip(),
            "issued": "",
            "checked": date.today().isoformat(),
            "style": self.style,
            **{k: v for k, v in numbers.items() if v is not None},
            **lists,
            "line_numbers": self.numbered.isChecked(),
            "headings": (
                self.headings.toPlainText().split("\n")
                if self.headings.toPlainText().strip()
                else []
            ),
            "notes": [
                n for n in self.notes.toPlainText().split("\n") if n.strip()
            ],
        }


class RulesList(Page):
    """What a journal, a university or the person asks."""

    lay_out = pyqtSignal()

    def __init__(self, vm):
        """Make the list.

        Arguments:
        vm -- the WriteViewModel
        """
        super().__init__(620)
        self.vm = vm
        self.choice = QComboBox()
        self.choice.setMinimumContentsLength(12)
        self.choice.activated.connect(
            lambda i: vm.set_rules(self.choice.itemData(i))
        )
        self.list = QVBoxLayout()
        self.list.setSpacing(6)
        self.box.setContentsMargins(14, 6, 12, 14)
        self.box.setSpacing(8)
        self.box.addWidget(label(say("rules.choose"), "strong"))
        self.box.addWidget(self.choice)
        self.box.addLayout(self.list)
        self.box.addStretch(1)
        vm.measured.connect(self.refresh)

    def refresh(self):
        """Show how the document stands."""
        if self.isHidden():
            return
        self.choice.clear()
        self.choice.addItem(say("rules.free"), "")
        for number, words, _ in self.vm.every_rules():
            self.choice.addItem(words, number)
        now = self.choice.findData(self.vm.facts.get("rules", ""))
        self.choice.setCurrentIndex(max(0, now))
        clear(self.list)
        rules = self.vm.rules
        if rules:
            self._show(rules)
        else:
            self.list.addWidget(label(say("rules.free_help"), "soft"))
            self.list.addLayout(
                Flow(
                    button(
                        say("rules.own"), lambda: self._form({}), "", "add"
                    ),
                    button(say("rules.bring"), self._bring),
                )
            )

    def _show(self, rules):
        """Show the requirements, each with its result.

        Arguments:
        rules -- the dictionary
        """
        marks, names = raw("rules.marks"), raw("rules.names")
        for state, words in self.vm.results():
            line = label(f"{marks[state]}  {words}", _ROLES[state])
            line.setToolTip(names[state])
            self.list.addWidget(line)
        self.list.addWidget(label(say("rules.counted"), "soft"))
        self.list.addLayout(
            Flow(button(say("rules.lay_out"), self.lay_out.emit, "main"))
        )
        self.list.addWidget(label(say("rules.lay_out_help"), "soft"))
        if rules.get("source"):
            when = say("rules.read_on", when=rules.get("checked", ""))
            about = [label(when, "soft"), label(rules["source"], "soft")]
            if rules.get("issued"):
                issued = say("rules.issued", when=rules["issued"])
                about.append(label(issued, "soft"))
            self.list.addWidget(Card(*about))
        self.list.addWidget(label(say("rules.first"), "soft"))
        own = rules.get("group") == "own"
        buttons = [
            button(say("rules.copy"), lambda: self._form(rules)),
            button(say("rules.share"), self._share),
        ]
        if own:
            buttons.append(button(say("rules.drop"), self.vm.drop_rules))
        self.list.addLayout(Flow(*buttons))

    def _form(self, start):
        """Let the person write requirements.

        Arguments:
        start -- requirements to begin with
        """
        form = RulesForm(self.window(), start)
        if form.exec() == QDialog.DialogCode.Accepted:
            self.vm.save_rules(form.answers)

    def _bring(self):
        """Open requirements that someone shared."""
        path, _ = QFileDialog.getOpenFileName(
            self, say("rules.bring"), "", say("rules.file")
        )
        problem = self.vm.bring_rules(path) if path else ""
        if problem:
            QMessageBox.warning(self, say("app.name"), problem)

    def _share(self):
        """Save the requirements for someone else."""
        path, _ = QFileDialog.getSaveFileName(
            self,
            say("rules.share"),
            f"{self.vm.rules['name']}.json",
            say("rules.file"),
        )
        if path:
            self.vm.share_rules(path)


class NameList(Page):
    """The scientific names in the document."""

    def __init__(self, vm):
        """Make the list.

        Arguments:
        vm -- the WriteViewModel
        """
        super().__init__(620)
        self.vm = vm
        self.switch = QCheckBox(say("latin.switch"))
        self.switch.setChecked(vm.latin)
        self.switch.toggled.connect(vm.set_latin)
        self.list = QVBoxLayout()
        self.list.setSpacing(6)
        self.box.setContentsMargins(14, 6, 12, 14)
        self.box.setSpacing(8)
        self.box.addWidget(self.switch)
        self.box.addWidget(label(say("latin.help"), "soft"))
        self.box.addLayout(self.list)
        self.box.addStretch(1)
        vm.measured.connect(self.refresh)

    def refresh(self):
        """Show the names, those to decide about first."""
        if self.isHidden():
            return
        clear(self.list)
        if not self.vm.latin:
            return
        if self.vm.asked:
            self.list.addWidget(label(say("latin.ask"), "strong"))
        for name in self.vm.asked:
            self.list.addLayout(
                Flow(
                    label(name),
                    button(
                        say("latin.yes"),
                        lambda n=name: self.vm.decide(n, True),
                    ),
                    button(
                        say("latin.no"),
                        lambda n=name: self.vm.decide(n, False),
                    ),
                )
            )
        whole = [n for n in self.vm.sure if "." not in n]
        if whole:
            self.list.addWidget(label(say("latin.found"), "strong"))
        for name in whole:
            self.list.addLayout(
                Flow(
                    label(name),
                    button(
                        say("latin.stop"),
                        lambda n=name: self.vm.decide(n, False),
                        "link",
                    ),
                )
            )
        if not whole and not self.vm.asked:
            self.list.addWidget(label(say("latin.none"), "soft"))
