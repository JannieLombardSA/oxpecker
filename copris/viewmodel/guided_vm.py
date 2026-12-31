"""VIEW-MODEL: one guided review, and everything that can be done in it."""

import hashlib
import random
import time
from pathlib import Path

from PyQt6.QtCore import QObject, pyqtSignal

from ..model import (
    checker,
    course,
    documents,
    filing,
    guided,
    guided_chart,
    guided_report,
    imports,
    review,
)
from ..model import topic as tp
from ..model.guided_store import GuidedStore
from ..model.net import NetError
from ..model.store import now
from ..model.words import raw, say
from .removal import Removal

LAST = guided.STEPS[-1]
HAND = 1.5  # seconds in which a change is the work of an assistant
KINDS, MAP = guided.KINDS, guided.MAP
DATABASES, OTHER = guided.DATABASES, guided.OTHER
DOCUMENTS = review.DOCUMENTS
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
        app.data_changed.connect(self._again)

    # ---- opening and saving ----
    def busy_with(self):
        """Return the review that was open last and is not finished.

        Returns:
        (number, name, step it is at), or None.
        """
        for number, _, name, step in self.reviews()[:1]:
            if step != LAST:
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

    def create(self, name, kind=guided.SYSTEMATIC):
        """Start a review and open it.

        Arguments:
        name -- what the person calls it
        kind -- one of KINDS
        """
        self.open(self.store.create(name.strip(), kind))

    def removal(self, number):
        """Return what goes if a review is deleted.

        Arguments:
        number -- its number

        Returns:
        A Removal. The papers stay in the library.
        """
        names = {n: name for n, _, name, _ in self.reviews()}
        name = names.pop(number)
        place = filing.own_place(
            self.app.folder, filing.REVIEWS, name, names.values()
        )

        def forget():
            """Delete the review, and leave it if it is open."""
            self.store.delete(number)
            if self.id == number:
                self.id, self.data, self.records = None, None, []

        return Removal(name, forget, raw("remove.review"), place)

    def place_of(self, number):
        """Return how far a review is.

        Arguments:
        number -- its number

        Returns:
        (the number of the step it is at, how many steps, its name, the
        words for its kind).
        """
        data = self.store.load(number)
        mine = guided.steps(data)
        at = data["where"] if data["where"] in mine else mine[0]
        name = guided.words(data, at, "name")
        kind = say(f"guided.kind.{data['kind']}")
        return mine.index(at) + 1, len(mine), name, kind

    # ---- the kind of review ----
    @property
    def is_map(self):
        """Return True if this is a scoping review."""
        return guided.is_map(self.data)

    @property
    def steps(self):
        """Return the steps of this review, in order."""
        return guided.steps(self.data)

    @property
    def phases(self):
        """Return which steps belong together."""
        return guided.phases(self.data)

    def words(self, step, part):
        """Return the words of a step for this kind of review.

        Arguments:
        step -- one of its steps
        part -- "title", "what", "why", "example" or "name"
        """
        return guided.words(self.data, step, part)

    def change_kind(self, kind):
        """Make this the other kind of review.

        Arguments:
        kind -- one of KINDS

        Nothing that was filled in is lost: it comes back with the old kind.
        """
        if kind == self.data["kind"]:
            return
        fresh, old = guided.new_review("", kind), guided.new_review(
            "", self.data["kind"]
        )
        # What the person never touched becomes what suits the new kind.
        same = {
            k: fresh[k]
            for k in ("reasons", "combine")
            if self.data[k] == old[k]
        }
        self.save(kind=kind, plan={}, **same)
        name = say(f"guided.kind.{kind}")
        self.note("plan", say("guided.rules.logged_kind", kind=name))
        self.changed.emit()

    def open(self, number):
        """Open a review.

        Arguments:
        number -- its number
        """
        self.id = number
        self.data = self.store.load(number)
        self.tried, self.undo_keys = self.store.tried(number), []
        self.reload()

    def _again(self):
        """Read the open review again if there is one."""
        if self.id is not None:
            self.open(self.id)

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
        parts = [name for name in values if name not in ("where", "draft")]
        if parts:
            self._by_assistant(", ".join(parts))

    def _by_assistant(self, what):
        """Record that an assistant from outside did something, if it did.

        Arguments:
        what -- the parts of the review, or the paper, that it changed
        """
        who, when = self.app.hand
        if who and time.monotonic() - when < HAND:
            self.note(guided_report.ASSISTANT, f"{who} | {what}")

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
        if step not in self.steps:
            # "judge" in one kind of review is "chart" in the other
            other = {"judge": "chart", "chart": "judge"}
            step = other.get(step, self.steps[0])
        if self.reachable(step):
            return step
        return guided.open_step(self.data, self.records)

    def lesson_of(self, step):
        """Return the key of the lesson about a step.

        Arguments:
        step -- one of the steps
        """
        return course.for_step(step, self.is_map)

    # ---- plan ----
    @property
    def question(self):
        """Return the answers as one question, or an empty text."""
        return guided.question_text(self.answers)

    @property
    def answers(self):
        """Return the answers that make up the question."""
        return guided.asked(self.data)

    def answer(self, answers):
        """Save the answers that make up the question.

        Arguments:
        answers -- a dictionary with the same names as self.answers
        """
        self.save(**{"pcc" if self.is_map else "question": answers})
        self.changed.emit()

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
        if not (self.question and d["include"].strip() and guided.reasons(d)):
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
    def search_words(self):
        """Return the search words to start with, as (must, side)."""
        if self.data.get("draft"):
            return tuple(self.data["draft"])  # typed, but not tried yet
        if self.data["tries"]:
            last = self.data["tries"][-1]
            return last["must"], last["side"]
        q = self.answers
        names = ("population", "concept", "context")
        if not self.is_map:
            names = ("who", "what", "measure")
        subjects, _ = tp.parse(q[names[0]])
        # Only what is studied must be there. The rest are side words, or
        # the search would be too narrow.
        more, sides = tp.parse(f"{q[names[1]]} {q[names[2]]}")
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
        self.store.keep_tried(self.id, papers)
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
            advice = self._about_lost(one)
        else:
            known, good = one["known"], True
            advice = say("guided.search.all_found") if known else ""
            if 0 < known < guided.KNOWN_ENOUGH:
                advice = say("guided.search.few_known")
        usable = one["n"] and not one["too_many"] and not one["partly"]
        if usable and not self.tried:
            advice += "\n" + say("guided.search.again")
        return advice, good, bool(usable and self.tried)

    def is_latest(self, must, side):
        """Return True if the last search was for these words.

        Arguments:
        must, side -- the search words that are on the page now
        """
        last = self.data["tries"][-1:]
        return bool(last) and last[0]["query"] == tp.query(
            *tp.from_text(must, side)
        )

    @staticmethod
    def _about_lost(one):
        """Say what to do about known papers that were not found.

        Arguments:
        one -- the search

        Returns:
        The advice. More words can only help for a paper on the subject. One
        about something else can't be found, and that is no fault.
        """
        near, far = guided.on_subject(one["lost"], one["must"])
        parts = []
        if near:
            parts.append(say("guided.search.lost", titles="; ".join(near)))
        if far:
            parts.append(say("guided.search.lost_far", titles="; ".join(far)))
        return "\n".join(parts)

    @staticmethod
    def in_words(one):
        """Return one search in words.

        Arguments:
        one -- a search from the review
        """
        parts = {"when": one["when"], "n": one["n"], "got": one["known"]}
        of = one["known"] + len(one["lost"])
        key = "try_line" if of else "try_line_none"
        if of == 1:
            key = "try_line_one" if one["known"] else "try_line_lost"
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
        self.store.keep_tried(self.id, [])
        self.reload()
        return True

    def bring_in(self, path, name, group=guided.DATABASES):
        """Add the papers from another database.

        Arguments:
        path -- the exported file
        name -- the database it came from, or the name of another place
        group -- guided.DATABASES or OTHER

        Returns:
        (message, went well).
        """
        try:
            papers = imports.read(path, name)
            content = Path(path).read_bytes()
        except (ValueError, OSError) as e:
            return str(e), False
        new = self.store.add(self.id, papers, group)
        entry = {
            "name": name,
            "file": Path(path).name,
            "when": now(),
            "n": len(papers),
            "group": group,
            # Shows later that this very file was used
            "code": hashlib.sha256(content).hexdigest(),
        }
        self.save(imports=self.data["imports"] + [entry])
        self.note("imported", f"{name} | {entry['file']} | {entry['code']}")
        self.reload()
        return say("guided.search.imported", n=len(papers), new=new), True

    # ---- outside the databases ----
    def places(self):
        """Return the places outside the databases that were searched.

        Returns:
        A list of (name, kind in words, when, how, papers it gave).
        """
        sources = guided.flow(self.data, self.records)
        found = sources["groups"].get(OTHER, {}).get("sources", {})
        return [
            (
                p["name"],
                say(f"place.kinds.{p['kind']}"),
                p["when"],
                p["how"],
                found.get(p["name"], 0),
            )
            for p in self.data["others"]
        ]

    def add_place(self, name, kind, when, how):
        """Record where else the person looked, and how.

        Arguments:
        name -- for example "Rhino Resource Center"
        kind -- one of the names in "place.kinds"
        when, how -- so that someone else could do it again

        Returns:
        False if something is missing, or the name is there already.
        """
        name, how = " ".join(name.split()), how.strip()
        there = {p["name"].lower() for p in self.data["others"]}
        if not name or not how or name.lower() in there:
            return False
        one = {"name": name, "kind": kind, "when": when, "how": how}
        self.save(others=[*self.data["others"], {**one, "typed": 0}])
        self.note("place", f"{name} | {when} | {how}")
        self.changed.emit()
        return True

    def namesake(self, facts):
        """Return the title of a paper that this could be a double of.

        Arguments:
        facts -- what was typed in the form, with at least "title"

        Returns:
        The authors, title and year of that paper, or an empty text.
        """
        other = self.store.papers(self.id).namesake(facts)
        if not other:
            return ""
        who = checker.short_authors(other["authors"])
        return f"{who} ({other['year']}). {other['title']}"

    def add_by_hand(self, facts, place, double=False):
        """Add a document that is in no database.

        Arguments:
        facts -- title, authors, year, publisher, type and link
        place -- the name of the place where it was found
        double -- True if the person says it is the same as one that is
            there: it is then counted, and not added

        Returns:
        The paper that was added, or None.
        """
        paper = review.by_hand(facts, place)
        others = [dict(p) for p in self.data["others"]]
        for p in others:
            if p["name"] == place:
                p["typed"] = p.get("typed", 0) + 1
        what = "double" if double else "typed in"
        if not double:
            known = self.store.papers(self.id)
            if known.has(paper):
                # The person looked at both, and says that they differ.
                paper = known.apart(paper)
                paper["id"] = review.paper_key(paper)
            self.store.add(self.id, [paper], OTHER)
        self.save(others=others)
        self.note(what, f"{place} | {paper['title']}")
        self.reload()
        return None if double else paper

    def choices(self):
        """Return (number, name) of the reviews that papers can go in."""
        return [
            (number, name)
            for number, _, name, step in self.reviews()
            if step != LAST
        ]

    def add_cited(self, number, paper, title):
        """Add a paper from the reference list of another paper.

        In the report it counts as found outside the databases.

        Arguments:
        number -- the review
        paper -- the paper dictionary
        title -- the title of the paper whose list it was in

        Returns:
        False if it was in the review already.
        """
        place = say("cited.place")
        data = self.store.load(number)
        if all(p["name"] != place for p in data["others"]):
            one = {
                "name": place,
                "kind": "references",
                "when": now()[:10],
                "how": say("cited.how"),
                "typed": 0,
            }
            self.store.save(number, {**data, "others": [*data["others"], one]})
        new = self.store.add(number, [{**paper, "sources": [place]}], OTHER)
        self.store.log(number, "reference", f"{title} | {paper['title']}")
        if number == self.id:
            self.data = self.store.load(number)
            self.reload()
        return bool(new)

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
        """Return the papers in the review, each with True if done."""
        records = guided.included(self.records)
        if self.is_map:
            done = guided_chart.complete
            return [(r, done(self.data, r)) for r in records]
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
        self.undo_keys.append(key)  # first, as the page looks at it
        self._decide(key, first=choice)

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
        self._by_assistant(f"{key} | {', '.join(values)}")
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

    @staticmethod
    def is_judged(answers, notes):
        """Return True if nothing that is needed is missing.

        Arguments:
        answers -- the answers about the strength of the paper
        notes -- what the paper says
        """
        return guided.judged({"judge": answers, "notes": notes})

    def judge(self, key, answers, notes):
        """Save the judgement of a paper and the notes on it.

        Arguments:
        key -- the paper's key
        answers -- the seven answers and the overall one
        notes -- what the paper says
        """
        self._decide(key, judge=answers, notes=notes)

    # ---- the fields of a scoping review ----
    @property
    def fields(self):
        """Return the fields to fill in, the study design first."""
        return guided_chart.fields(self.data)

    @staticmethod
    def designs():
        """Return the study designs to choose from."""
        return guided_chart.designs()

    @staticmethod
    def filled_in(record):
        """Return the answers for a paper, by field.

        Arguments:
        record -- one record of the review
        """
        return guided_chart.answers(record)

    def fill_in(self, key, answers):
        """Save what a paper says in every field.

        Arguments:
        key -- the paper's key
        answers -- field -> {"value", "page", "none"}
        """
        notes = next(r["notes"] for r in self.records if r["key"] == key)
        # Answers to a field that was taken out of the plan stay on record.
        old = notes.get("chart", {})
        self._decide(key, notes={**notes, "chart": {**old, **answers}})

    # ---- bringing it together ----
    def together_html(self):
        """Return the papers side by side, or the counts, as HTML."""
        if self.is_map:
            return guided_report.counts_html(self.data, self.records)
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
        log, uses = self.store.read_log(self.id), self.ai_uses()
        return guided_report.report(self.data, self.records, log, uses)

    def ai_uses(self):
        """Return what the AI in the app was used for with these papers."""
        titles = {r["key"]: r["paper"]["title"] for r in self.records}
        return self.app.store.ai.uses(titles)

    def report_place(self):
        """Return the folder where the reports of this review belong."""
        folder = ["reviews", self.data["name"]]
        return str(Path(self.app.filer.export_place(folder, [], "")).parent)

    def write_tables(self, folder):
        """Write the tables behind the report.

        Arguments:
        folder -- where to put them

        Returns:
        The Path of the new folder inside it, with the date and a version.
        """
        target = filing.dated(folder, [self.data["name"]])
        log, uses = self.store.read_log(self.id), self.ai_uses()
        return guided_report.write_tables(
            target, self.data, self.records, log, uses
        )


def zenodo_or_openalex(where):
    """Return how many papers one answer holds.

    Arguments:
    where -- "zenodo" or another place

    Returns:
    The size of a page.
    """
    return review.zenodo.PAGE if where == "zenodo" else review.OPENALEX_PAGE
