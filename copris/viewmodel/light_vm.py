"""VIEW-MODEL: the document of the light editor, and when it is used."""

import subprocess
import tempfile
from pathlib import Path

from ..model import light
from ..model.system import QUIET
from ..model.words import say
from .write_vm import office

KEPT, Block, Piece = light.KEPT, light.Block, light.Piece
citation, code_of = light.citation, light.code_of


def reason():
    """Return why the light editor must open, or an empty text."""
    free = light.is_tight()
    return light.why(free) if free else ""


class LightViewModel:
    """One document, and the parts of it that are kept as they are."""

    def __init__(self, data):
        """Read a document.

        Arguments:
        data -- the content of a .docx file
        """
        self.document = light.LightDocument(data)
        self.blocks = self.document.blocks
        self.kept, self.bases = [], []

    def keep(self, piece):
        """Remember a part that is kept, and return its number.

        Arguments:
        piece -- the Piece
        """
        self.kept.append(piece.kept)
        return len(self.kept) - 1

    def keep_base(self, piece):
        """Remember the look of a piece, and return its number.

        Arguments:
        piece -- the Piece
        """
        self.bases.append(piece.base)
        return len(self.bases) - 1

    def code(self, number):
        """Return the code of a kept part if it is a citation.

        Arguments:
        number -- its number
        """
        return code_of(Piece("", kept=self.kept[number]))

    def change_citation(self, number, text):
        """Change what a citation shows.

        Arguments:
        number -- the number of the kept part
        text -- the new text
        """
        self.kept[number] = citation(self.code(number), text).kept

    @property
    def has_list(self):
        """Return True if there is a place for the reference list."""
        return self.document.has_list()

    def list_text(self, number, paragraphs):
        """Write the reference list if a block holds it.

        Arguments:
        number -- the number of the block
        paragraphs -- as from manuscript.paragraphs()

        Returns:
        Its text, or None if the block is something else.
        """
        block = self.blocks[number]
        if not self.document.is_list(block):
            return None
        return self.document.write_list(block, paragraphs)

    def write(self, blocks):
        """Return the document as the content of a .docx file.

        Arguments:
        blocks -- a list of Block
        """
        return self.document.write(blocks)

    def to_pdf(self, blocks, path):
        """Let LibreOffice make a PDF, because there are no pages here.

        Arguments:
        blocks -- a list of Block
        path -- the file

        Returns:
        An empty text, or why it did not work.
        """
        if not office():
            return say("write.no_office")
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "text.docx"
            source.write_bytes(self.write(blocks))
            subprocess.run(
                [
                    office(),
                    # Its own settings: it also works while LibreOffice is
                    # open.
                    f"-env:UserInstallation={Path(folder).as_uri()}/set",
                    "--headless",
                    "--convert-to",
                    "pdf",
                    "--outdir",
                    folder,
                    str(source),
                ],
                capture_output=True,
                timeout=180,
                **QUIET,
            )
            made = source.with_suffix(".pdf")
            if not made.is_file():
                return say("write.pdf_failed")
            Path(path).write_bytes(made.read_bytes())
        return ""
