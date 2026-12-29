"""VIEW: the summary beside the paper, and questions about it."""

from html import escape

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QGuiApplication
from PyQt6.QtWidgets import QLineEdit, QMenu, QPushButton, QVBoxLayout

from ...model import explain, projects, summary
from ...model.review import paper_key
from ...model.system import WINDOWS
from ...model.words import count, say
from .. import theme
from ..widgets import (
    Card,
    Chips,
    Flow,
    Meter,
    Page,
    button,
    clear,
    label,
    rich_label,
    row,
)

# On Windows the engine comes with the app.
NEED = "summary.need_size_windows" if WINDOWS else "summary.need_size"
QUICK, PLAIN = "quick", "plain"
# Text that can be highlighted, with links that can be clicked
READABLE = (
    Qt.TextInteractionFlag.TextSelectableByMouse
    | Qt.TextInteractionFlag.LinksAccessibleByMouse
)
SMALLEST, LARGEST = 13, 18  # letter size of a summary, in points


class SummaryPanel(Page):
    """What is it about, what did they do, find and say."""

    def __init__(self, app, nav, go_to):
        """Make the panel.

        Arguments:
        app -- the AppViewModel
        nav -- the main window
        go_to -- shows a sentence in the paper
        """
        super().__init__(760)
        self.app, self.nav, self.go_to = app, nav, go_to
        self.paper, self.path, self.found = None, "", None
        self.helper, self.asked = None, ""
        self.plain, self.dropped = {}, 0
        self.begun = False  # True once the model was asked for this paper
        self.kind = Chips(
            [(QUICK, say("summary.quick")), (PLAIN, say("summary.plain"))],
            PLAIN,
        )
        self.help = label("", "soft")
        self.parts = QVBoxLayout()
        self.parts.setSpacing(12)
        self.question = QLineEdit(placeholderText=say("summary.ask_hint"))
        self.ask_button = button(say("summary.ask_button"), self._ask, "main")
        self.to_project = QPushButton(say("project.add"))
        self.to_project.setMenu(QMenu(self))
        self.to_project.menu().aboutToShow.connect(self._fill_menu)
        self.answers = QVBoxLayout()
        self.told = QVBoxLayout()  # the explanation, if one was asked for
        self.box.setContentsMargins(18, 6, 12, 18)
        self.box.addLayout(self.told)
        self.box.addWidget(label(say("summary.title"), "heading"))
        self.setup = QVBoxLayout()  # how to get plain words, if needed
        self.box.addLayout(self.setup)
        self.box.addWidget(self.kind)
        self.box.addWidget(self.help)
        self.box.addLayout(self.parts)
        self.box.addLayout(
            Flow(
                button(say("summary.copy"), self._copy),
                button(say("summary.save"), self._keep, "", "save"),
                self.to_project,
            )
        )
        self.box.addWidget(label(say("explain.tip"), "soft"))
        self.box.addWidget(label(say("summary.ask"), "heading"))
        self.box.addLayout(row(self.question, self.ask_button))
        self.box.addLayout(self.answers)
        self.box.addStretch(1)
        self.kind.changed.connect(self.draw)
        self.question.returnPressed.connect(self._ask)
        app.laid_out.connect(self._laid_out)
        app.summarised.connect(self._part_ready)
        app.explained.connect(self._explained)
        app.answered.connect(self._answered)
        app.helper_news.connect(self._news)
        app.jobs.busy.connect(self._busy)

    def open(self, paper, path):
        """Prepare for another paper.

        Arguments:
        paper -- the paper dictionary
        path -- its PDF
        """
        self.paper, self.path, self.found = paper, path, None
        self.plain, self.dropped = {}, 0
        self.begun = False  # True once the model was asked for this paper
        clear(self.answers)
        clear(self.told)
        # A summary of the paper before this one may still be running. The
        # set-up may too, but that must go on.
        if self.helper:
            self.app.jobs.stop("helper")
        if not self.isHidden():
            self.start()

    def start(self):
        """Read the paper and show the summary."""
        if self.found is None:
            if not self.app.is_laid_out(self.path):
                # The reader is working it out. This goes on when it is done.
                clear(self.parts)
                self.help.setText(say("summary.working"))
                return
            self.found = self.app.sentences(self.path)
            self.helper = self.app.helper()
        self.draw()

    def _laid_out(self, path, *_):
        """Go on once the paper is worked out.

        Arguments:
        path -- the PDF it is about
        _ -- its parts and pictures, which are not needed here
        """
        if path == self.path and self.found is None and not self.isHidden():
            self.start()

    # ---- showing ----
    def draw(self, *_):
        """Draw the summary, in plain words if that is possible."""
        clear(self.parts)
        clear(self.setup)
        self.kind.setVisible(bool(self.helper and self.found))
        if not self.found:
            self.help.setText(say("summary.no_text"))
            return
        if not self.helper:
            self.setup.addWidget(self._set_up())
        kind = self.kind.value if self.helper else QUICK
        self.help.setText(say(f"summary.{kind}_help"))
        if kind == QUICK:
            for part, points in summary.quick(self.found).items():
                self._add_part(part, points)
            return
        if not self.begun:
            self.begun = True
            self.app.summarise(self.path, self.helper, self.found)
        self.draw_plain()

    def _add_part(self, part, points):
        """Add the answer to one question.

        Arguments:
        part -- one of summary.PARTS
        points -- a list of Point, or None while the model is busy
        """
        self.parts.addWidget(label(say(f"summary.{part}"), "heading"))
        if points is None:
            meter = Meter(0, 1, 60)
            meter.setRange(0, 0)  # moving stripes: the time is not known
            text = label(say("summary.working"), "soft")
            self.parts.addLayout(row(meter, text, None))
        elif not points:
            self.parts.addWidget(label(say("summary.nothing"), "soft"))
        else:
            self.parts.addWidget(self._text(points))

    def _text(self, points):
        """Show points as text that reads easily, with links to the pages.

        Arguments:
        points -- a list of Point

        Returns:
        A label. The letters follow the size the person chose for reading.
        """
        size = self.app.store.settings["reader_size"]
        size = max(SMALLEST, min(LARGEST, size))
        by_number, lines = {}, []
        for p in points:
            links = []
            for s in p.sources:
                by_number[str(s.number)] = s
                words = escape(say("summary.page", n=s.page))
                words = words.replace(" ", "&nbsp;")
                links.append(
                    f"<a href='{s.number}' style='color:"
                    f"{theme.colour('accent')}'>{words}</a>"
                )
            # Two sentences on one page need one link.
            unique = {x.split(">", 1)[1]: x for x in links}
            where = ", ".join(unique.values())
            lines.append(
                f"<p style='line-height:145%; margin:0 0 10px 0'>"
                f"<span style='font-size:{size}pt'>{escape(p.text)}</span> "
                f"<small>({where})</small></p>"
            )
        out = rich_label("".join(lines))
        out.setOpenExternalLinks(False)
        out.setTextInteractionFlags(READABLE)
        out.linkActivated.connect(
            lambda n: self.go_to(by_number[n].text, by_number[n].page)
        )
        return out

    # ---- explaining ----
    def explain(self, text, around):
        """Explain a text that was highlighted in the paper.

        Arguments:
        text -- what was highlighted
        around -- the paragraph it stands in
        """
        clear(self.told)
        self.asked = text
        short = text if len(text) <= 120 else text[:120] + "\u2026"
        self.told.addWidget(label(say("explain.title"), "heading"))
        self.told.addWidget(label(say("explain.about", text=short), "soft"))
        entries = explain.lookup(text)
        for e in entries:
            card = Card(
                label(e["title"], "strong"),
                label(e["text"], "reading"),
                role="good",
            )
            if e["watch"]:
                card.box.addWidget(label(say("explain.watch") + e["watch"]))
            card.box.addWidget(label(say("explain.glossary"), "soft"))
            self.told.addWidget(card)
        self.reply = label(say("explain.working"), "reading")
        if self.helper:
            self.told.addWidget(
                Card(
                    label(say("explain.plain"), "strong"),
                    self.reply,
                    label(say("explain.plain_help"), "soft"),
                )
            )
            title = self.paper["title"]
            self.app.explain(self.helper, text, around, title)
        elif not entries:
            self.told.addWidget(label(say("explain.nothing"), "warn"))
        close = button(
            say("explain.close"), lambda: clear(self.told), "link", "out"
        )
        self.told.addLayout(row(close, None))
        self.top()

    def _explained(self, asked, text):
        """Show what the model says about the highlighted text.

        Arguments:
        asked -- the highlighted text the answer is about
        text -- the explanation, or an empty text if there is none
        """
        if self.told.count() and asked == self.asked:
            self.reply.setText(text or say("explain.failed"))

    # ---- plain words ----
    def _set_up(self):
        """Return the card with the one button that sets up plain words."""
        self.get = button(
            say("summary.need_button"), self._start_set_up, "main", "download"
        )
        again = button(say("summary.have_one"), self._have_one)
        self.progress = label(say(NEED), "soft")
        self.bar = Meter(0, 100, 0)
        self.bar.hide()
        self._show_busy("helper" in self.app.jobs.running)
        return Card(
            label(say("summary.need_title"), "heading"),
            label(say("summary.need_text")),
            row(self.get, again, None),
            self.bar,
            self.progress,
            role="good",
        )

    def _show_busy(self, on):
        """Block the button while the set-up runs.

        Arguments:
        on -- True if it runs
        """
        self.get.setEnabled(not on)
        self.bar.setVisible(on)
        if on:
            self.bar.setRange(0, 0)  # moving stripes until we can count

    def _have_one(self):
        """Look for a model that the person already has in Ollama."""
        if self.app.look_for_ollama():
            self._news(True)
        else:
            self.progress.setText(say("summary.no_ollama"))

    def _start_set_up(self):
        """Install and download what is missing."""
        self._show_busy(True)
        self.app.set_up_helper()

    def _news(self, news):
        """Show how the set-up goes.

        Arguments:
        news -- words, (done, total) in MB, True when it is ready, or False
        """
        if news is True:
            self.helper = self.app.helper()
            self.app.told.emit(say("summary.got"))
            if self.found is not None:
                self.draw()
        elif self.setup.count():
            if news is False:
                self._show_busy(False)
                self.progress.setText(say("summary.not_got"))
            elif isinstance(news, str):
                self.progress.setText(news)
            else:
                done, total = news
                self.bar.setRange(0, total)
                self.bar.setValue(done)
                text = say("summary.getting", done=done, total=total)
                self.progress.setText(text)

    def _part_ready(self, path, part, points, dropped):
        """Show the answer to one question as soon as it is there.

        Arguments:
        path -- the PDF the answer is about
        part -- one of summary.PARTS
        points -- the points that passed the check
        dropped -- how many did not
        """
        if path != self.path:
            return  # the person has opened another paper since
        self.plain[part] = points
        self.dropped += dropped
        if self.kind.value == PLAIN:
            self.draw_plain()

    def draw_plain(self):
        """Draw the plain summary again without starting a new one."""
        clear(self.parts)
        for part in summary.PARTS:
            self._add_part(part, self.plain.get(part))
        if self.dropped:
            text = count("summary.dropped", self.dropped)
            self.parts.addWidget(label(text, "soft"))

    # ---- questions ----
    def _ask(self):
        """Ask the question that was typed."""
        question = self.question.text().strip()
        if question and self.found:
            clear(self.answers)
            self.answers.addWidget(label(say("summary.working"), "soft"))
            self.app.ask(self.helper, self.found, question)

    def _answered(self, points, dropped, near):
        """Show the answer.

        Arguments:
        points -- a list of Point
        dropped -- how many points did not pass the check
        near -- the paper's own sentences that come closest, as points
        """
        clear(self.answers)
        if points:
            self.answers.addWidget(self._text(points))
            by = say("summary.by", name=self.helper.name)
            self.answers.addWidget(label(by, "soft"))
        elif not near:
            self.answers.addWidget(label(say("summary.no_answer"), "strong"))
        else:
            if self.helper:
                self.answers.addWidget(
                    label(say("summary.no_clear"), "strong")
                )
            self.answers.addWidget(label(say("summary.closest"), "soft"))
            self.answers.addWidget(self._text(near))
        if not self.helper:
            self.answers.addWidget(label(say("summary.no_model"), "soft"))
        if dropped:
            text = count("summary.dropped", dropped)
            self.answers.addWidget(label(text, "soft"))

    def _busy(self, lane, on):
        """Block the Ask button while the model is busy.

        Arguments:
        lane -- which lane started or stopped
        on -- True if it started
        """
        if lane == "helper":
            self.ask_button.setEnabled(not on)

    # ---- keeping it ----
    def _as_text(self):
        """Return the summary as plain text with page numbers."""
        plain = self.helper and self.kind.value == PLAIN and self.plain
        parts = self.plain if plain else summary.quick(self.found or [])
        lines = [self.paper["title"]]
        for part in summary.PARTS:
            if parts.get(part):
                lines += ["", say(f"summary.{part}")]
            for p in parts.get(part) or []:
                pages = sorted({s.page for s in p.sources})
                where = ", ".join(say("summary.page", n=n) for n in pages)
                lines.append(f"\u2022 {p.text} ({where})")
        return "\n".join(lines)

    def _copy(self):
        """Copy the summary, to paste it elsewhere."""
        QGuiApplication.clipboard().setText(self._as_text())
        self.app.told.emit(say("summary.copied"))

    def _fill_menu(self):
        """Offer the projects to put this summary in."""
        menu = self.to_project.menu()
        menu.clear()
        self.nav.project_menu(menu, self._add_to)

    def _add_to(self, number):
        """Put the summary in a project.

        Arguments:
        number -- the project
        """
        plain = self.helper and self.kind.value == PLAIN and self.plain
        kind = projects.AI if plain else projects.PAPER
        text = self._as_text()
        self.nav.projects.add_note(kind, text, self.paper, 0, number)
        self.app.told.emit(say("project.summary_saved"))

    def _keep(self):
        """Add the summary to the person's notes on this paper."""
        key = paper_key(self.paper)
        entry = self.app.store.entry(key)
        own = dict(entry.judgement) if entry else {}
        old = own.get("notes", "")
        own["notes"] = f"{old}\n\n{self._as_text()}".strip()
        self.app.store.save_judgement(key, own)
        self.app.told.emit(say("summary.saved"))
