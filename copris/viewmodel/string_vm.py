"""VIEW-MODEL: search strings, from and for other databases."""

from pathlib import Path

from ..model import search_string, topic

DATABASES = ("scopus", "wos", "")  # which strings can be copied


class StringViewModel:
    """A search string that is read, changed, saved or copied."""

    def __init__(self, must="", side=""):
        """Start with the words of a search.

        Arguments:
        must, side -- the search words
        """
        self.text = search_string.write(must, side)
        self.year, self.notes = 0, []

    @staticmethod
    def open(path):
        """Return the search string in a text file.

        Arguments:
        path -- the file

        Returns:
        (text, what went wrong). One of them is empty.
        """
        try:
            return Path(path).read_text("utf-8-sig", "replace").strip(), ""
        except OSError as e:
            return "", str(e)

    @staticmethod
    def save(path, text):
        """Write a search string to a text file.

        Arguments:
        path -- the file
        text -- the search string

        Returns:
        An empty text, or what went wrong.
        """
        try:
            Path(path).write_text(text.strip() + "\n", "utf-8")
        except OSError as e:
            return str(e)
        return ""

    def read(self, text):
        """Turn a search string into the words of a search.

        Arguments:
        text -- the search string

        Returns:
        (must, side), or None if it can't be read. "notes" then says why.
        """
        try:
            found = search_string.read(text)
        except ValueError as e:
            self.notes = [str(e)]
            return None
        self.year, self.notes = found.year, found.notes
        return topic.to_text(found.subjects, [])

    def for_database(self, text, database):
        """Return a search string the way a database wants it.

        Arguments:
        text -- the search string
        database -- one of DATABASES

        Returns:
        The string, or an empty text if it can't be read.
        """
        words = self.read(text)
        return search_string.write(*words, database) if words else ""
