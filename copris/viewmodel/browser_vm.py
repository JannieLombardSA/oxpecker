"""VIEW-MODEL: which web pages may be opened, and what is done with a PDF."""

from ..model import websites
from ..model.filing import file_name
from .paper_vm import web_address


class BrowserViewModel:
    """The rules of the built-in browser."""

    def __init__(self, app):
        """Start without a paper.

        Arguments:
        app -- the AppViewModel
        """
        self.app, self.paper = app, None

    @property
    def folder(self):
        """Return where the browser keeps sign-ins."""
        return str(self.app.store.data / "browser")

    @staticmethod
    def is_known(address):
        """Return True if a page is on a known science website.

        Arguments:
        address -- where it is
        """
        return websites.known(address)

    @staticmethod
    def may_load(address):
        """Return True if a part of a page may be loaded.

        Arguments:
        address -- where the part is
        """
        return websites.part_allowed(address)

    @staticmethod
    def start_of(paper):
        """Return the address to open for a paper, or an empty text.

        Arguments:
        paper -- the paper dictionary
        """
        pdf = next(filter(websites.known, paper["pdfs"]), "")
        # After a refusal the PDF itself is tried first. If the website lets
        # a browser have it, it comes at once.
        return pdf if paper["free"] and pdf else web_address(paper)

    @property
    def address(self):
        """Return the address of the paper's own page."""
        return web_address(self.paper)

    @property
    def file(self):
        """Return the name for the PDF of the paper."""
        return file_name(self.paper)

    def gone_outside(self):
        """Watch for the PDF, because the paper was opened elsewhere."""
        if self.paper["doi"]:
            self.app.fetcher.wait_for(self.paper)

    def add(self, paper, path):
        """Put a PDF that was downloaded in the library.

        Arguments:
        paper -- the paper whose page was open when it began
        path -- the file
        """
        self.app.fetcher.add_from_browser(paper, path)
