"""VIEW-MODEL: one guided review, and everything that can be done in it."""

import hashlib
import random
from pathlib import Path

from PyQt6.QtCore import QObject, pyqtSignal

from ..model import (
    checker,
    course,
    documents,
    guided,
    guided_report,
    imports,
    review,
)
from ..model import topic as tp
from ..model.guided_store import GuidedStore
from ..model.net import NetError
from ..model.store import now
from ..model.words import say

STEPS, PHASES = guided.STEPS, guided.PHASES
KEEP, OUT, UNSURE = guided.KEEP, guided.OUT, guided.UNSURE
INCLUDE, NO_COPY = guided.INCLUDE, guided.NO_COPY
DIRECTIONS = guided.DIRECTIONS


class GuidedViewModel(QObject):
    """The review that is open."""

    changed = pyqtSignal()
    known_found = pyqtSignal(list)  # papers that a title could mean
    searched = pyqtSignal(dict)  # the search that was just tried

    def __init__(self, app):
        """Open the store of guided reviews.

        Arguments:
        app -- the AppViewModel
        """
        super().__init__()
        self.app = app
        self.store = GuidedStore(app.store.db)
        self.id, self.data, self.records = None, None, []
        self.tried = []  # the papers of the search that was just tried
        self.undo_keys = []

    # ---- opening and saving ----
    def busy_with(self):
        """Return the review that was open last and is not finished.

        Returns:
        (number, name, step it is at), or None.
        """
        for number, _, name, step in self.reviews()[:1]:
            if step != STEPS[-1]:
                return number, name, step
        return None

    def reviews(self):
        """Return all reviews.

        Returns:
        A list of (number, last change, name, step it is at).
        """
        return [
            (number, changed, data["name"], data["where"])
            for number, changed, data in self.store.all()
        ]

    def create(self, name):
        """Start a review and open it.

        Arguments:
        name -- what the person calls it
        """
        self.open(self.store.create(name.strip()))

    def open(self, number):
        """Open a review.

        Arguments:
        number -- its number
        """
        self.id = number
        self.data = self.store.load(number)
        self.tried, self.undo_keys = [], []
        self.reload()

    def reload(self):
        """Read the papers again and tell the pages."""
        self.records = self.store.records(self.id)
        self.changed.emit()

    def save(self, **values):
        """Save parts of the review.

        Arguments:
        values -- the parts to change, by name
        """
        self.data.update(values)
        self.store.save(self.id, self.data)

    def note(self, what, detail=""):
        """Write a line in the record of the review.

        Arguments:
        what -- a short name for the action
        detail -- what it was about
        """
        self.store.log(self.id, what, detail)

    def missing(self, step):
        """Return what still has to be done in a step, or an empty text.

        Arguments:
        step -- one of guided.STEPS
        """
        return guided.missing(self.data, self.records, step)

    def reachable(self, step):
        """Return True if a step may be opened now.

        Arguments:
        step -- one of guided.STEPS
        """
        return guided.reachable(self.data, self.records, step)

    def nearest(self, step):
        """Return a step, or the one to do first if it can't be opened yet.

        Arguments:
        step -- one of STEPS
        """
        if self.reachable(step):
            return step
        return guided.open_step(self.data, self.records)

    @staticmethod
    def lesson_of(step):
        """Return the number of the lesson about a step.

        Arguments:
        step -- one of STEPS
        """
        return course.for_step(step)

    # ---- plan ----
    @property
    def question(self):
        """Return the four answers as one question, or an empty text."""
        return guided.question_text(self.data["question"])

    def reasons(self):
        """Return the reasons for leaving a paper out."""
        return guided.reasons(self.data)

    @property
    def fixed(self):
        """Return True if the plan is fixed."""
        return bool(self.data["plan"])

    def fix_plan(self):
        """Fix the question and the rules.

        Returns:
        False if something is still empty.
        """
        d = self.data
        question = guided.question_text(d["question"])
        if not (question and d["include"].strip() and guided.reasons(d)):
            return False
        code = guided.fingerprint(d)
        self.save(plan={"when": now(), "code": code})
        self.note("plan", say("guided.rules.logged_fixed", code=code))
        self.changed.emit()
        return True

    def open_plan(self, why):
        """Make the plan open to change again.

        Arguments:
        why -- the reason, for the record
        """
        self.save(plan={})
        self.note("plan", say("guided.rules.logged_changed", why=why))
        self.changed.emit()

    # ---- known papers ----
    def look_up(self, text):
        """Find a paper the person knows.

        Arguments:
        text -- a title or DOI
        """
        sources, dois = self.app.sources, documents.find_dois(text)

        def work(job):
            """Look the paper up and yield the matches.

            Arguments:
            job -- the running Job
            """
            job.said.emit(say("guided.known.looking"))
            try:
                works = (
                    [sources.work(dois[0])]
                    if dois
                    else sources.search(text, 5)
                )
            except NetError:
                works = []
            yield [review.basic_paper(w) for w in works]

        self.app.jobs.start("search", work, self.known_found.emit)

    def add_known(self, title, doi, how):
        """Add a paper that the search should find.

        Arguments:
        title, doi -- the paper
        how -- how the person knows it
        """
        entry = {"title": title, "doi": doi, "how": how}
        self.save(known=self.data["known"] + [entry], known_skip="")
        self.note("known", f"{title} | {how}")
        self.changed.emit()

    def drop_known(self, i):
        """Take a known paper off the list.

        Arguments:
        i -- its place, from 0
        """
        known = list(self.data["known"])
        self.note("known removed", known.pop(i)["title"])
        self.save(known=known)
        self.changed.emit()

    def skip(self, name, why):
        """Skip a step that may be skipped.

        Arguments:
        name -- "known_skip" or "double_skip"
        why -- the reason, for the report
        """
        self.save(**{name: why})
        self.note(name, why)
        self.changed.emit()

    # ---- search ----
    def words(self):
        """Return the search words to start with, as (must, side)."""
        if self.data.get("draft"):
            return tuple(self.data["draft"])  # typed, but not tried yet
        if self.data["tries"]:
            last = self.data["tries"][-1]
            return last["must"], last["side"]
        q = self.data["question"]
        subjects, _ = tp.parse(q["who"])
        # Only what is studied must be there. What happens to it and what is
        # measured are side words, or the search would be too narrow.
        more, sides = tp.parse(f"{q['what']} {q['measure']}")
        names = [n for g in more for n in g] + sides
        return tp.to_text(subjects, list(dict.fromkeys(names)))

    def try_search(self, must, side):
        """Try a search over everything that fits.

        Arguments:
        must, side -- the search words

        Returns:
        False if there are no words, or a search is running.
        """
        subjects, aspects = tp.from_text(must, side)
        if not subjects:
            return False
        sources, year = self.app.sources, self.data["year"]

        def work(job):
            """Ask for every match and yield the result.

            Arguments:
            job -- the running Job
            """
            run = review.Search(sources, subjects, aspects, year)
            plan = run.full_plan(guided.SEARCH_LIMIT)
            for i, (where, query, page) in enumerate(plan):
                if job.stop:
                    return
                if (where, query) in run.done:
                    continue
                who = "Zenodo" if where == "zenodo" else "OpenAlex"
                n = len(run.pile.papers)
                # How many parts there will be is known after the first
                size = zenodo_or_openalex(where)
                parts = -(-run.totals.get(where, 0) // size)
                job.counted.emit(min(page - 1, parts), max(parts, 1))
                job.said.emit(say("find.asking", who=who, n=n))
                run.ask(where, query, page)
                if run.totals.get("title", 0) > guided.SEARCH_LIMIT:
                    break
                if i == 0:
                    run.check_reached()
            yield run

        about = {"must": must, "side": side, "when": now()}
        about["query"] = tp.query(subjects, aspects)
        return self.app.jobs.start(
            "search", work, lambda run: self._tried(about, run)
        )

    def _tried(self, about, run):
        """Keep the result of a search that was tried.

        Arguments:
        about -- the words and the time
        run -- the finished review.Search
        """
        papers = run.results()
        found, lost = guided.known_found(self.data["known"], papers)
        per_source = {"OpenAlex": 0, "Zenodo": 0}
        for p in papers:
            for s in p["sources"]:
                per_source[s] += 1
        entry = {
            **about,
            "n": len(papers),
            "known": len(found),
            "lost": [k["title"] for k in lost],
            "counts": {k: v for k, v in per_source.items() if v},
            "too_many": run.totals.get("title", 0) > guided.SEARCH_LIMIT,
            "partly": bool(run.missed),
            "used": "",
        }
        self.tried = papers
        self.save(tries=self.data["tries"] + [entry])
        self.note("search tried", f"{entry['n']} | {about['query']}")
        self.searched.emit(entry)
        self.changed.emit()

    def latest(self):
        """Return what came of the last search.

        Returns:
        (advice, True if all is well, True if it can be used now).
        """
        one = self.data["tries"][-1]
        good = False
        if one["too_many"]:
            limit = f"{guided.SEARCH_LIMIT:,}".replace(",", " ")
            advice = say("guided.search.too_many", n=limit)
        elif one["partly"]:
            advice = say("guided.search.partly")
        elif not one["n"]:
            advice = say("guided.search.nothing")
        elif one["lost"]:
            titles = "; ".join(one["lost"])
            advice = say("guided.search.lost", titles=titles)
        else:
            advice = say("guided.search.all_found") if one["known"] else ""
            good = True
        usable = one["n"] and not one["too_many"] and not one["partly"]
        return advice, good, bool(usable and self.tried)

    @staticmethod
    def in_words(one):
        """Return one search in words.

        Arguments:
        one -- a search from the review
        """
        parts = {"when": one["when"], "n": one["n"], "got": one["known"]}
        of = one["known"] + len(one["lost"])
        key = "try_line" if of else "try_line_none"
        return say(f"guided.search.{key}", of=of, **parts)

    def use_search(self):
        """Take the papers of the last search into the review.

        Returns:
        False if there is nothing that can be used.
        """
        last = self.data["tries"][-1] if self.data["tries"] else None
        if not self.tried or not last or last["too_many"] or last["partly"]:
            return False
        last["used"] = say("word.yes")
        self.store.add(self.id, self.tried)
        self.save(
            search={
                "when": last["when"],
                "query": last["query"],
                "n": last["n"],
                "counts": last["counts"],
                "known_found": last["known"],
            }
        )
        self.note("search used", say("guided.log.used", query=last["query"]))
        self.tried = []
        self.reload()
        return True

    def bring_in(self, path, name):
        """Add the papers from another database.

        Arguments:
        path -- the exported file
        name -- the database it came from

        Returns:
        (message, went well).
        """
        try:
            papers = imports.read(path, name)
            content = Path(path).read_bytes()
        except (ValueError, OSError) as e:
            return str(e), False
        new = self.store.add(self.id, papers)
        entry = {
            "name": name,
            "file": Path(path).name,
            "when": now(),
            "n": len(papers),
            # Shows later that this very file was used
            "code": hashlib.sha256(content).hexdigest(),
        }
        self.save(imports=self.data["imports"] + [entry])
        self.note("imported", f"{name} | {entry['file']} | {entry['code']}")
        self.reload()
        return say("guided.search.imported", n=len(papers), new=new), True

    # ---- choosing ----
    def sorted_so_far(self):
        """Return how many papers were sorted, and into what.

        Returns:
        A dictionary with the numbers for "keep", "unsure" and "out".
        """
        return {
            choice: sum(r["first"] == choice for r in self.records)
            for choice in (KEEP, UNSURE, OUT)
        }

    def sample_size(self):
        """Return how many papers get a second look."""
        return len(guided.sample_keys(self.records, 0))

    def checked(self):
        """Return how many papers had their second look."""
        return sum(bool(r["check"]) for r in self.records)

    def agreement(self):
        """Return how well the two looks agree.

        Returns:
        (papers, percent, kappa or None).
        """
        return guided.second_result(self.data, self.records)

    def unsettled(self):
        """Return the papers on which the two looks differ."""
        return guided.unsettled(self.data, self.records)

    def kept(self):
        """Return the papers to read, the undecided ones first."""
        kept = guided.kept(self.records)
        return sorted(kept, key=lambda r: bool(r["final"]))

    def included(self):
        """Return the papers in the review, each with True if judged."""
        records = guided.included(self.records)
        return [(r, guided.judged(r)) for r in records]

    def next_unsorted(self):
        """Return the next paper to sort, or None."""
        return next((r for r in self.records if not r["first"]), None)

    def sort(self, key, choice):
        """Save the first decision about a paper.

        Arguments:
        key -- the paper's key
        choice -- guided.KEEP, OUT or UNSURE
        """
        self._decide(key, first=choice)
        self.undo_keys.append(key)

    def undo(self):
        """Take back the last decision of the first sort."""
        if self.undo_keys:
            self._decide(self.undo_keys.pop(), first="")

    def _decide(self, key, **values):
        """Save a decision and keep the list in step with it.

        Arguments:
        key -- the paper's key
        values -- the columns to set
        """
        self.store.decide(self.id, key, **values)
        for r in self.records:
            if r["key"] == key:
                self._update(r, values)
        self.changed.emit()

    @staticmethod
    def _update(record, values):
        """Change a record in memory the way it was changed on disk.

        Arguments:
        record -- the record
        values -- the columns; "second" is called "check" in memory
        """
        for k, v in values.items():
            record["check" if k == "second" else k] = v

    def start_second_look(self, who):
        """Choose the papers for the second look.

        Arguments:
        who -- "self" or "other"
        """
        seed = random.randrange(1_000_000)
        keys = guided.sample_keys(self.records, seed)
        self.save(sample=keys, sample_by=who, double_skip="")
        self.note("second look", f"{who} | {len(keys)} | seed {seed}")
        self.changed.emit()

    def next_unchecked(self):
        """Return the next paper for the second look, or None."""
        sample = set(self.data["sample"])
        todo = (r for r in self.records if r["key"] in sample)
        return next((r for r in todo if not r["check"]), None)

    def second_look(self, key, choice):
        """Save the second decision about a paper.

        Arguments:
        key -- the paper's key
        choice -- guided.KEEP, OUT or UNSURE
        """
        self._decide(key, second=choice)

    def settle(self, key, choice):
        """Decide about a paper on which the two looks differ.

        Arguments:
        key -- the paper's key
        choice -- guided.KEEP or OUT
        """
        # The first look keeps its place in the record; "settled" says why
        # the papers to read changed.
        self.note("settled", f"{key} | {choice}")
        if not self.data.get("double_result"):
            result = guided.agreement(self.records)[:3]
            self.save(double_result=list(result))
        settled = {**self.data.get("settled", {}), key: choice}
        self.save(settled=settled)
        self._decide(key, first=choice)

    def finish(self, key, choice, why=""):
        """Save the decision after reading a paper.

        Arguments:
        key -- the paper's key
        choice -- guided.INCLUDE, OUT, NO_COPY, or "" to decide again
        why -- the reason for leaving it out
        """
        self._decide(key, final=choice, final_reason=why)

    def judge(self, key, answers, notes):
        """Save the judgement of a paper and the notes on it.

        Arguments:
        key -- the paper's key
        answers -- the seven answers and the overall one
        notes -- what the paper says
        """
        self._decide(key, judge=answers, notes=notes)

    # ---- bringing it together ----
    def together_html(self):
        """Return the papers side by side, as an HTML table."""
        return guided_report.together_html(self.records)

    def disagree(self):
        """Return True if papers point in different ways."""
        return guided.disagree(self.records)

    # ---- report ----
    def flow_html(self):
        """Return the flow diagram as HTML."""
        return guided_report.flow_html(guided.flow(self.data, self.records))

    def report_html(self):
        """Return the whole report as HTML."""
        log = self.store.read_log(self.id)
        return guided_report.report(self.data, self.records, log)

    def write_tables(self, folder):
        """Write the tables behind the report.

        Arguments:
        folder -- where to put them

        Returns:
        The Path of the new folder inside it.
        """
        # "Bush/grass: effect?" -> "Bush grass effect"
        name = checker.clean(self.data["name"])
        safe = "".join(c if c.isalnum() or c in " -" else " " for c in name)
        target = Path(folder) / " ".join(safe.split())
        log = self.store.read_log(self.id)
        return guided_report.write_tables(target, self.data, self.records, log)


def zenodo_or_openalex(where):
    """Return how many papers one answer holds.

    Arguments:
    where -- "zenodo" or another place

    Returns:
    The size of a page.
    """
    return review.zenodo.PAGE if where == "zenodo" else review.OPENALEX_PAGE
