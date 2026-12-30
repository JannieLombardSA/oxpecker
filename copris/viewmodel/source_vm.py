"""VIEW-MODEL: the details of a source that a reference needs."""

from ..model import references

KINDS = tuple(references.FIELDS)


class SourceViewModel:
    """A source that is being corrected or added."""

    def __init__(self, facts=None):
        """Start with what is known.

        Arguments:
        facts -- the CSL-JSON to correct, or None for a new source
        """
        self.is_new = not facts
        self.facts = dict(facts or {"type": "book"})

    @property
    def authors(self):
        """Return the authors as text, one on each line."""
        return "\n".join(
            ", ".join(x for x in (a["family"], a.get("given", "")) if x)
            for a in self.facts.get("author", [])
        )

    @property
    def year(self):
        """Return the year as text."""
        return references.year_of(self.facts)

    def fields(self, kind):
        """Return the fields for a kind of source, with what is known.

        Arguments:
        kind -- one of KINDS

        Returns:
        A list of (name, value).
        """
        names = references.FIELDS[kind]
        return [(name, str(self.facts.get(name, ""))) for name in names]

    def keep(self, values):
        """Keep what was typed, also for a kind that is not shown now.

        Arguments:
        values -- name of the field -> text
        """
        self.facts.update({k: v.strip() for k, v in values.items()})

    def finish(self, kind, authors, year):
        """Put everything together.

        Arguments:
        kind -- one of KINDS
        authors -- one on each line
        year -- as it was typed

        Returns:
        False if there is no title.
        """
        self.facts["type"] = kind
        self.facts["author"] = [
            references.split_name(line)
            for line in authors.splitlines()
            if line.strip()
        ]
        self.facts.pop("issued", None)
        if year.strip().isdigit():
            self.facts["issued"] = {"date-parts": [[int(year)]]}
        if not self.facts.get("title"):
            return False
        self.facts = {k: v for k, v in self.facts.items() if v}
        return True
