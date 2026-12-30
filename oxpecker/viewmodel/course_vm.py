"""VIEW-MODEL: the short course, and how far the person is with it."""

import random

from ..model import course
from ..model.evidence import rich


class CourseViewModel:
    """The lessons and which ones are done."""

    def __init__(self, app):
        """Take the lessons.

        Arguments:
        app -- the AppViewModel
        """
        self.app = app
        self.lessons = course.lessons()

    @property
    def size(self):
        """Return how many lessons there are."""
        return len(self.lessons)

    @property
    def done(self):
        """Return the numbers of the lessons that are finished, from 0."""
        return set(self.app.store.settings["lessons"])

    @property
    def is_begun(self):
        """Return True if some lessons are done, but not all."""
        return 0 < len(self.done) < self.size

    def first(self):
        """Return the first lesson that is not finished, or None."""
        return next((i for i in range(self.size) if i not in self.done), None)

    def finish(self, i):
        """Remember that a lesson is finished.

        Arguments:
        i -- its number, from 0
        """
        self.app.store.save_settings(lessons=sorted(self.done | {i}))

    def text(self, i):
        """Return the paragraphs of a lesson as HTML.

        Arguments:
        i -- its number, from 0
        """
        return [course.html(part) for part in self.lessons[i]["text"]]

    def source(self, i):
        """Return where a lesson comes from, as HTML.

        Arguments:
        i -- its number, from 0
        """
        return rich(self.lessons[i]["source"])

    def answers(self, i):
        """Return the answers to choose from, as (words, right) pairs.

        They are in another order each time, so the place says nothing.

        Arguments:
        i -- the number of the lesson, from 0
        """
        answers = self.lessons[i]["answers"]
        return random.sample(answers, len(answers))
