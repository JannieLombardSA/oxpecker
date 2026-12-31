"""VIEW: what every page tells the top of the window about itself.

Where someone works in a document or reads a paper, the window has a menu, a
toolbar and a path. Every other page only has Back at the top. A page says
where it is and what can be done there; it has no Back of its own.
"""


class Place:
    """The answers of a page with nothing inside it. Pages replace them."""

    keeps_itself = False  # True if it saves a moment after someone typed

    @property
    def has_tools(self):
        """Return True while the menu and the toolbar are of use here."""
        return False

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
