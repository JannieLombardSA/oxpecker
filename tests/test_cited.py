"""Tests of the references of a paper: reading the list and looking it up."""

import tempfile
import unittest
from urllib.parse import unquote

from copris.model import cited
from copris.model.net import NetError, NotFound
from copris.model.sources import Sources
from copris.model.store import Store

# How reference lists look in the text of a PDF, with page headers between
NAMES = """Some text (Goddard 1970).
\fJournal of Tests 12: 1-9
References
Adcock K, Emslie R. 2007. Monitoring
African rhino trainee's guide. SADC
Regional Programme for Rhino Conservation,
Pietermaritzburg.
Goddard J. 1970. Food preferences of black rhi-
noceros in the Tsavo National Park. African Journal
of Ecology 8:145-161.
KWS. 2017. Kenya black rhino action plan. 6th
edition, Kenya Wildlife Service, Nairobi.
\fJournal of Tests 12: 1-10
Van Wyk B, Van Wyk P. 1997. Field guide to the trees of
Southern Africa. Struik, Cape Town.
Weladji RB, Laflamme-Mayer K. 2011. Influence of environmental
conditions on sex allocation. African Journal of Ecology
49:471-480. https://doi.
org/10.1111/j.1365-2028.2011.01281.x.
\fJournal of Tests 12: 1-11
Appendix 1
Adcock K. 2006. This is no longer a reference at all.
"""
NUMBERS = """LITERATURE CITED
[1] J. Smith, Counting trees in 2012, J. Trees 4 (2012) 1-9.
[2] A. Brown, B. Green, Plots of
12. different sizes compared, Plots 5 (2013) 11-19.
[3] C. White, Belt transects in savanna, Veld 6 (2014) 21-29.
[4] D. Black, Quadrats and other squares, Veld 7 (2015) 31-39.
"""
GODDARD = {
    "DOI": "10.1111/j.1365-2028.1970.tb00837.x",
    "title": [
        "Food preferences of black rhinoceros in the Tsavo National Park"
    ],
    "author": [{"family": "Goddard", "given": "John"}],
    "issued": {"date-parts": [[1970, 8]]},
}


def record(doi, title, year, author, retracted=False):
    """Return an OpenAlex record.

    Arguments:
    doi, title, year, author -- what it is about
    retracted -- True if it was retracted
    """
    return {
        "id": f"https://openalex.org/{doi[-4:]}",
        "doi": f"https://doi.org/{doi}",
        "display_name": title,
        "publication_year": year,
        "type": "article",
        "is_retracted": retracted,
        "authorships": [{"author": {"display_name": author}}],
    }


class Lists(unittest.TestCase):
    """The list is taken from the text of a PDF."""

    def test_names(self):
        """References that begin with a name are kept apart."""
        got = cited.split(NAMES)
        self.assertEqual(len(got), 5)
        self.assertEqual(
            got[1].text,
            "Goddard J. 1970. Food preferences of black rhinoceros in the "
            "Tsavo National Park. African Journal of Ecology 8:145-161.",
        )
        self.assertEqual(got[4].doi, "10.1111/j.1365-2028.2011.01281.x")
        self.assertEqual([c.year for c in got][:3], ["2007", "1970", "2017"])

    def test_numbers(self):
        """A number inside a reference does not begin another one."""
        got = cited.split(NUMBERS)
        self.assertEqual(len(got), 4)
        self.assertTrue(got[1].text.startswith("A. Brown"))
        self.assertIn("different sizes", got[1].text)

    def test_nothing(self):
        """A paper without a list gives an empty list."""
        self.assertEqual(cited.split("Only text here.\n" * 40), [])


class Lookup(unittest.TestCase):
    """What is found is compared with what is printed."""

    def answer(self, url, email=""):
        """Act as Crossref and OpenAlex."""
        self.asked.append(url)
        if self.down:
            raise NetError("down")
        if "query.bibliographic" in url:
            hit = (
                [GODDARD]
                if "Goddard" in url
                else [{**GODDARD, "title": ["Something else about elephants"]}]
            )
            return {"message": {"items": hit}}
        if "crossref" in url:
            raise NotFound("404")
        out = [
            record(
                GODDARD["DOI"], GODDARD["title"][0], 1970, "John Goddard", True
            ),
            record(
                "10.1111/j.1365-2028.2011.01281.x",
                "A completely different paper about mountain gorillas",
                1999,
                "A. Other",
            ),
        ]
        return {"results": [r for r in out if r["doi"][16:] in unquote(url)]}

    def look(self, down=False):
        """Look up the references in NAMES.

        Arguments:
        down -- True if there is no internet
        """
        self.asked, self.down = [], down
        items = cited.split(NAMES)
        list(cited.Finder(Sources(fetch=self.answer)).look(items, "10.1/own"))
        return items

    def test_found(self):
        """A match is only certain if title, year and author agree."""
        items = self.look()
        match = [c.match for c in items]
        self.assertEqual(match[1], cited.CERTAIN)
        self.assertEqual(items[1].paper["status"], "retracted")
        # The DOI leads to another paper: the person has to look.
        self.assertEqual(match[4], cited.LIKELY)
        self.assertEqual([match[0], match[2]], [cited.MISSING] * 2)
        self.assertEqual(items[0].paper, {})

    def test_no_internet(self):
        """Without internet nothing is called "not found"."""
        items = self.look(down=True)
        self.assertEqual({c.match for c in items}, {cited.LATER})

    def test_verdict(self):
        """Small differences are allowed, other papers are not."""
        one = cited.split(NAMES)[1]
        paper = {
            "title": "Food preferences of black rhinoceros in the Tsavo Park",
            "year": 1970,
            "authors": ["John Goddard"],
        }
        self.assertEqual(cited.verdict(one, paper), cited.CERTAIN)
        late = {**paper, "year": 1971}
        self.assertEqual(cited.verdict(one, late), cited.LIKELY)
        exact = {**late, "title": GODDARD["title"][0]}
        self.assertEqual(cited.verdict(one, exact), cited.CERTAIN)
        old = {**exact, "year": 1965}
        self.assertEqual(cited.verdict(one, old), cited.LIKELY)
        other = {**paper, "title": "The social life of elephants in Tsavo"}
        self.assertEqual(cited.verdict(one, other), cited.MISSING)
        short = {**paper, "title": "Food"}
        self.assertNotEqual(cited.verdict(one, short), cited.CERTAIN)

    def test_kept(self):
        """The list is kept with the paper."""
        with tempfile.TemporaryDirectory() as folder:
            store = Store(folder)
            self.assertIsNone(store.cited("k"))
            store.save_cited("k", [c.packed() for c in cited.split(NAMES)])
            again = cited.unpack(store.cited("k"))
            store.db.close()
        self.assertEqual(again, cited.split(NAMES))


if __name__ == "__main__":
    unittest.main()
