"""MODEL: the online services the app asks about papers."""

from urllib.parse import quote, urlencode

from .net import get_json

CROSSREF = "https://api.crossref.org/v1/works/"
OPENALEX = "https://api.openalex.org/works"
PEOPLE = "https://api.openalex.org/authors"
UNPAYWALL = "https://api.unpaywall.org/v2/"
_TYPES = "type:article|review|preprint|dissertation"  # to check one paper
# To find papers: articles in journals, papers of conferences and theses
_REVIEWED = "type:article|review|dissertation|conference-paper"


class Sources:
    """The online services the app asks for facts about papers."""

    def __init__(self, email="", key="", fetch=get_json):
        """Prepare the services.

        Arguments:
        email -- the person's address, or an empty text
        key -- an OpenAlex key, or an empty text
        fetch -- the function that asks a question (tests replace it)
        """
        self.email, self.key, self._fetch = email, key, fetch
        self.log = []  # every address asked, so a check can be repeated

    def _openalex(self, path="", start=OPENALEX, **params):
        """Ask OpenAlex a question.

        Arguments:
        path -- what comes after the address, for one work
        start -- the address, for works or for people
        params -- the parts of the question

        Returns:
        The answer.
        """
        url = (
            start
            + path
            + ("?" + urlencode(params, safe=":|,") if params else "")
        )
        # Logged before the key goes in, so the key is never in a report
        self.log.append(url)
        if self.key:
            url += ("&" if params else "?") + urlencode({"api_key": self.key})
        return self._fetch(url, self.email)

    def crossref(self, doi):
        """Return the Crossref record of a paper.

        Arguments:
        doi -- its DOI
        """
        url = CROSSREF + quote(doi, safe="")
        self.log.append(url)
        return self._fetch(url, self.email)["message"]

    def by_text(self, text):
        """Search Crossref with the text of a printed reference.

        Arguments:
        text -- the reference as it is printed

        Returns:
        The three best records, best first.
        """
        url = f"{CROSSREF.rstrip('/')}?" + urlencode(
            {
                "query.bibliographic": text[:500],
                "rows": 3,
                "select": "DOI,title,author,issued",
            }
        )
        self.log.append(url)
        return self._fetch(url, self.email)["message"]["items"]

    def by_dois(self, dois, fields):
        """Return the OpenAlex records of several papers.

        Arguments:
        dois -- at most 50 DOIs
        fields -- the parts of each record to return
        """
        # "|" and "," have a meaning in the question
        safe = [d for d in sorted(dois) if not set(d) & set("|,")]
        if not safe:
            return []
        return self._openalex(
            filter="doi:" + "|".join(safe), select=fields, per_page=100
        )["results"]

    def work(self, doi):
        """Return the OpenAlex record of a paper.

        Arguments:
        doi -- its DOI
        """
        return self._openalex("/doi:" + quote(doi, safe="/:;().-_"))

    def search(self, text, limit=8):
        """Find one paper by its title.

        Arguments:
        text -- the title, or part of it
        limit -- the most papers to return

        Returns:
        A list of OpenAlex works, best match first.
        """
        return self._openalex(search=text, filter=_TYPES, per_page=limit)[
            "results"
        ]

    def with_phrase(self, phrase):
        """Find papers in which exactly these words stand in a row.

        Arguments:
        phrase -- the words

        Returns:
        A list of (title, DOI), at most five. OpenAlex only knows the full
        text of some papers, most of them free to read.
        """
        found = self._openalex(
            search=f'"{phrase}"', per_page=5, select="display_name,doi"
        )["results"]
        return [
            (one.get("display_name") or "", one.get("doi") or "")
            for one in found
        ]

    def people(self, name):
        """Find people who write papers.

        Arguments:
        name -- for example "W.J. Myburgh"

        Returns:
        A list of records with "id" and "display_name", closest first.
        """
        return self._openalex(
            start=PEOPLE,
            search=name,
            per_page=100,
            select="id,display_name,works_count,last_known_institutions",
        )["results"]

    def topic_search(self, query, where, year_from, page, fields, by=""):
        """Return one part of the answer to a search on a topic.

        Arguments:
        query -- the words with AND and OR
        where -- "title" for titles and summaries, "all" for full texts too
        year_from -- the earliest year, or None
        page -- which part of the answer, from 1
        fields -- the parts of each record to return
        by -- a filter for the author, or an empty text for everybody

        Returns:
        The answer, with "meta" and "results".
        """
        name = "search.title_and_abstract" if where == "title" else "search"
        filters = _REVIEWED + (
            f",from_publication_date:{int(year_from)}-01-01"
            if year_from
            else ""
        )
        if by:
            filters += f",{by}"
        return self._openalex(
            **({name: query} if query else {}),
            **{
                "filter": filters,
                "select": fields,
                "per_page": 100,
                "page": page,
            },
        )

    def unpaywall(self, doi):
        """Return addresses of free PDFs that Unpaywall knows.

        Arguments:
        doi -- the paper's DOI
        """
        who = urlencode({"email": self.email})
        url = f"{UNPAYWALL}{quote(doi, safe='/')}?{who}"
        got = self._fetch(url, self.email)
        places = [got.get("best_oa_location") or {}] + (
            got.get("oa_locations") or []
        )
        return list(
            dict.fromkeys(
                p["url_for_pdf"] for p in places if p.get("url_for_pdf")
            )
        )

    def with_key(self, url):
        """Return an address with the OpenAlex key added.

        Arguments:
        url -- the address
        """
        return url + "?" + urlencode({"api_key": self.key})

    def retracted_among(self, work_ids):
        """Return which of these works are retracted.

        Arguments:
        work_ids -- OpenAlex ids; they are asked 100 at a time
        """
        ids = [w.rsplit("/", 1)[-1] for w in work_ids]
        found = []
        for i in range(0, len(ids), 100):
            found += self._openalex(
                filter="ids.openalex:"
                + "|".join(ids[i : i + 100])
                + ",is_retracted:true",
                select="id,doi,display_name,publication_year",
                per_page=100,
            )["results"]
        return found
