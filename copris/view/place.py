"""VIEW: what every page tells the bars at the top about itself.

The menu, the toolbar and the path are the same on every page. A page only
says where it is and what can be done there; it has no Back, Save or Undo of
its own.
"""


class Place:
    """The answers of a page with nothing inside it. Pages replace them."""

    def spot(self):
        """Return (what is open here, what is needed to open it again).

        The first is None at the start of the page.
        """
        return None, None

    def go_to(self, _load):
        """Open something again, for Back, Forward and the path.

        Arguments:
        _load -- the second value that spot() gave, or None for the start

        Returns:
        False if it is not there any more.
        """
        return True

    def path(self):
        """Return what comes after the name of the page in the path.

        Returns:
        A list of (words, load for go_to()). The last one is open now.
        """
        return []

    def can(self):
        """Return what can be done here now.

        Returns:
        A dictionary: "undo", "redo", "print", "delete", "find", "in_back"
        or "in_forward" -> the function that does it. What is left out can't
        be done here.
        """
        return {}

    def saved_state(self):
        """Return whether everything is saved, in words, or an empty text."""
        return ""

    def keep(self):
        """Save what was typed and not saved yet."""
