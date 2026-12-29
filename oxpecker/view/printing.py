"""VIEW: save a page as an A4 PDF."""

from PyQt6.QtCore import QFileInfo
from PyQt6.QtGui import QPageSize, QPdfWriter, QTextDocument


def write_pdf(path, html, title):
    """Print a page to a PDF.

    Arguments:
    path -- the file
    html -- the page
    title -- the title of the document

    Returns:
    True if the file was written.
    """
    writer = QPdfWriter(str(path))
    writer.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
    writer.setTitle(title)
    document = QTextDocument()
    document.setHtml(html)
    document.print(writer)
    # The file is only complete once the writer is gone.
    del writer
    return QFileInfo(str(path)).size() > 0
