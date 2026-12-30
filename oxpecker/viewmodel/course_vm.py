"""VIEW-MODEL: the Academy, and how far the person is with it."""

import random
from datetime import date

from ..model import course, explain, practice
from ..model.evidence import linked
from ..model.feedback import BACK, level
from ..model.words import raw, say, terms


class CourseViewModel:
    """The courses, what was done, and what comes back."""

    def __init__(self, app):
        """Take the courses.

        Arguments:
        app -- the AppViewModel
        """
        self.app = app
        self.courses = course.courses()

    # ---- what was done ----
    @property
    def progress(self):
        """Return what the person did, from the settings.

        Returns:
        A dictionary: "done" (names of lessons), "questions" (name -> [place,
        date]), "own" and "tries" (lesson -> text), "attempts" (lesson
        and kind -> what was good about it), "results" (lesson -> [right
        answers, questions]) and "marks".
        """
        saved = self.app.store.settings["academy"]
        if not saved:
            # Lessons that were done in a version before the Academy
            first = course.keys(self.courses[0])
            old = self.app.store.settings["lessons"]
            saved = {"done": [first[i] for i in old if i < len(first)]}
        empty = {"done": [], "marks": []}
        for name in ("questions", "own", "tries", "attempts", "results"):
            empty[name] = {}
        return empty | saved

    def _save(self, **parts):
        """Save parts of the progress.

        Arguments:
        parts -- the parts to change, by name
        """
        self.app.store.save_settings(academy=self.progress | parts)

    @property
    def is_begun(self):
        """Return True if at least one lesson was done."""
        return bool(self.progress["done"])

    def done(self, key):
        """Return True if a lesson was done.

        Arguments:
        key -- its name
        """
        return key in self.progress["done"]

    def how_far(self, one):
        """Return how far the person is with a course.

        Arguments:
        one -- the course

        Returns:
        (lessons done, all lessons, minutes, the first lesson to do or None).
        """
        names, done = course.keys(one), self.progress["done"]
        left = [k for k in names if k not in done]
        minutes = sum(x["minutes"] for x in one["lessons"])
        return (
            len(names) - len(left),
            len(names),
            minutes,
            left[0] if left else None,
        )

    def is_finished(self, one):
        """Return True if every lesson of a course was done.

        Arguments:
        one -- the course
        """
        return self.how_far(one)[3] is None

    def altogether(self):
        """Return (courses done, all courses, lessons done, all lessons)."""
        far = [self.how_far(one) for one in self.courses]
        return (
            sum(left is None for *_, left in far),
            len(far),
            sum(n for n, *_ in far),
            sum(of for _, of, *_ in far),
        )

    def next_course(self):
        """Return the first course that is not finished, or None."""
        left = (c for c in self.courses if not self.is_finished(c))
        return next(left, None)

    # ---- lessons ----
    @staticmethod
    def lessons(one):
        """Return the lessons of a course as (name, lesson) pairs.

        Arguments:
        one -- the course
        """
        return list(zip(course.keys(one), one["lessons"]))

    @staticmethod
    def find(key):
        """Return (course, place from 0, lesson) for the name of a lesson.

        Arguments:
        key -- for example "scoping/chart"
        """
        return course.find(key)

    @staticmethod
    def after(key):
        """Return the name of the next lesson in the course, or None.

        Arguments:
        key -- the name of a lesson
        """
        one, i, _ = course.find(key)
        return (course.keys(one) + [None])[i + 1]

    @staticmethod
    def html(text):
        """Return a text of a lesson as HTML.

        Arguments:
        text -- with the simple marks for bold, slanted and terms
        """
        return course.html(text)

    @staticmethod
    def sources(lesson):
        """Return where a lesson comes from, as HTML.

        Arguments:
        lesson -- the lesson
        """
        # Italics first: rich() would show the marks as they are.
        made = (course.html(s) for s in course.sources(lesson))
        return "<br><br>".join(linked(s) for s in made)

    def finish(self, key, right=None):
        """Remember that a lesson is done, and plan its questions.

        Arguments:
        key -- its name
        right -- how many questions were answered well at once, or None

        Returns:
        How good that is (GOOD, NEAR or BACK), or an empty text.
        """
        now = self.progress
        _, _, lesson = course.find(key)
        asked, today = dict(now["questions"]), date.today()
        for i in range(len(lesson["questions"])):
            # A question that is on its way already keeps its place.
            asked.setdefault(f"{key}/{i}", practice.plan(0, today))
        done = now["done"] + ([] if key in now["done"] else [key])
        results = dict(now["results"])
        if right is not None:
            results[key] = [right, len(lesson["questions"])]
        self._save(done=done, questions=asked, results=results)
        return level(*results[key]) if key in results else ""

    def result(self, key):
        """Return [right answers, questions] of a lesson, or None.

        Arguments:
        key -- its name
        """
        return self.progress["results"].get(key)

    def standing(self, one):
        """Return how well a course goes.

        Arguments:
        one -- the course

        Returns:
        (right answers, questions, titles of lessons to look at again).
        A lesson is one of those if too few answers were right, or if an
        exercise was not there yet when it was last judged.
        """
        now, right, of, weak = self.progress, 0, 0, []
        for key, lesson in self.lessons(one):
            got = now["results"].get(key)
            if got:
                right, of = right + got[0], of + got[1]
            tried = [now["attempts"].get(f"{key}/{k}") for k in ("try", "own")]
            poor = any(a and a["verdict"] == BACK for a in tried)
            if poor or (got and level(*got) == BACK):
                weak.append((key, lesson["title"]))
        return right, of, weak

    # ---- questions ----
    @staticmethod
    def answers(question):
        """Return the answers to choose from, as (words, right) pairs.

        They are in another order each time, so the place says nothing.

        Arguments:
        question -- the question
        """
        return random.sample(question["answers"], len(question["answers"]))

    def due(self):
        """Return the questions that are ready, as (name, question) pairs."""
        out = []
        for name in practice.due(self.progress["questions"]):
            key, i = name.rsplit("/", 1)
            try:
                asked = course.find(key)[2]["questions"]
            except KeyError:
                continue  # the lesson is gone in this version
            if int(i) < len(asked):
                out.append((name, asked[int(i)]))
        return out

    def practised(self, name, right):
        """Save how a question went, and when it comes back.

        Arguments:
        name -- the name of the question
        right -- True if the answer was right
        """
        asked = dict(self.progress["questions"])
        asked[name] = practice.answered(asked[name], right, date.today())
        self._save(questions=asked)

    # ---- the person's own project ----
    def own(self, key):
        """Return what the person wrote in a lesson.

        Arguments:
        key -- the name of the lesson
        """
        return self.progress["own"].get(key, "")

    def write(self, key, text):
        """Save what the person wrote in a lesson.

        Arguments:
        key -- the name of the lesson
        text -- the text
        """
        self._save(own=self.progress["own"] | {key: text})

    def tried(self, key):
        """Return what the person wrote in the exercise of a lesson.

        Arguments:
        key -- the name of the lesson
        """
        return self.progress["tries"].get(key, "")

    def write_try(self, key, text):
        """Save what the person wrote in the exercise of a lesson.

        Arguments:
        key -- the name of the lesson
        text -- the text
        """
        self._save(tries=self.progress["tries"] | {key: text})

    def attempt(self, key, kind):
        """Return what was kept about an exercise, or None.

        Arguments:
        key -- the name of the lesson
        kind -- "try" or "own"
        """
        return self.progress["attempts"].get(f"{key}/{kind}")

    def keep_attempt(self, key, kind, values):
        """Keep how good an exercise was.

        Arguments:
        key -- the name of the lesson
        kind -- "try" or "own"
        values -- the parts of the Feedback, with the answer
        """
        attempts = self.progress["attempts"] | {f"{key}/{kind}": values}
        self._save(attempts=attempts)

    def mine(self):
        """Return everything the person wrote, in the order of the courses.

        Returns:
        A list of (what was asked, the answer).
        """
        own = self.progress["own"]
        return [
            (lesson["own"]["ask"], own[key].strip())
            for one in self.courses
            for key, lesson in self.lessons(one)
            if own.get(key, "").strip()
        ]

    # ---- difficult words ----
    @staticmethod
    def words(find=""):
        """Return all terms that the app can explain.

        Arguments:
        find -- letters that must be in the term, or an empty text

        Returns:
        A list of (term, meaning, what is often misunderstood).
        """
        every = [(t["title"], t["text"], t["wrong"]) for t in terms().values()]
        every += [(t["title"], t["text"], t["watch"]) for t in explain.all()]
        low = find.strip().lower()
        found = [t for t in every if low in t[0].lower()]
        return sorted(found, key=lambda t: t[0].lower())

    # ---- marking a draft ----
    def marks(self):
        """Return the parts of a draft, with the person's marks.

        Returns:
        A list of dictionaries: name, weight, ask, score and note.
        """
        saved = self.progress["marks"]
        parts = saved or raw("mark.parts")
        return [{"ask": "", "score": 0, "note": ""} | p for p in parts]

    def mark(self, parts):
        """Save the marks. An empty list brings the example back.

        Arguments:
        parts -- as from marks()
        """
        self._save(marks=parts)

    @staticmethod
    def total(parts):
        """Work out the mark for the whole draft.

        Arguments:
        parts -- as from marks()

        Returns:
        The words for the total, and a warning if the weights do not add up
        to 100, or an empty text.
        """
        weights = sum(p["weight"] for p in parts)
        points = sum(p["weight"] * p["score"] for p in parts)
        whole = round(points / weights) if weights else 0
        wrong = "" if weights == 100 else say("mark.weights", n=weights)
        return say("mark.total", n=whole), wrong
