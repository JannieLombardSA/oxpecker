"""VIEW-MODEL: where the person has been, for Back and Forward."""

from dataclasses import dataclass

MOST = 60  # places that are remembered


@dataclass
class Spot:
    """A place in the app that one can go back to."""

    page: str  # the name of the page
    key: object = None  # what is open on it; None for its start
    load: object = None  # what the page needs to open that again

    def is_at(self, other):
        """Return True if two spots are the same place.

        Arguments:
        other -- a Spot or None
        """
        return bool(other) and (self.page, self.key) == (other.page, other.key)


class History:
    """The places in order, and which of them is shown now."""

    def __init__(self):
        """Start with nothing."""
        self.spots, self.at = [], -1

    @property
    def now(self):
        """Return the Spot that is shown, or None at the very start."""
        return self.spots[self.at] if self.spots else None

    def see(self, spot):
        """Note where the person is. The same place twice counts once.

        Arguments:
        spot -- the Spot

        Returns:
        True if this is another place than before.
        """
        if spot.is_at(self.now):
            self.spots[self.at] = spot
            return False
        # Going somewhere new ends the way forward, as in a web browser.
        self.spots = [*self.spots[: self.at + 1], spot][-MOST:]
        self.at = len(self.spots) - 1
        return True

    def can(self, by):
        """Return True if there is a place in that direction.

        Arguments:
        by -- -1 for back and 1 for forward
        """
        return 0 <= self.at + by < len(self.spots)

    def step(self, by):
        """Go one place back or forward.

        Arguments:
        by -- -1 or 1

        Returns:
        The Spot to show, or None if there is none.
        """
        if not self.can(by):
            return None
        self.at += by
        return self.now

    def drop(self):
        """Forget the present place, because it can't be shown any more.

        The one before it is the present place then.
        """
        del self.spots[self.at]
        self.at = max(self.at - 1, 0) if self.spots else -1
