"""Checks that an installed app has everything it needs.

It is for the build on GitHub: "Copris --selftest report.txt".
"""

import subprocess
import tempfile
import traceback
from pathlib import Path

from .model import assistant, layout, references
from .model.system import QUIET, program
from .view import printing
from .viewmodel.citations import Citations

PATIENCE = 60  # seconds for a program that must only show its options


def _must(is_right, what):
    """Stop the check if something is not as it must be.

    A bare "assert" would be left out if Python runs with -O.

    Arguments:
    is_right -- the test
    what -- what was found instead
    """
    if not is_right:
        raise RuntimeError(str(what))


def _read_pdf():
    """Write a PDF, and read its heading and text back."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
        # Titles have such letters, and Windows can trip over them.
        path = Path(d) / "Gy\u00f6ngyi - black rhino.pdf"
        words = "Black rhinos eat woody plants in the dry season. " * 9
        printing.write_pdf(path, f"<h1>Results</h1><p>{words}</p>", "Test")
        blocks = layout.analyse(path)
        _must(blocks and blocks[0].text == "Results", blocks)
        _must("woody plants" in blocks[1].text, blocks)
        picture = layout.cut_out(path, 1, (50, 50, 300, 200))
        _must(picture.startswith(b"\x89PNG"), picture[:8])


def _write_reference():
    """Write a reference in the first style."""
    facts = {
        "type": "book",
        "title": "Trees",
        "author": [{"family": "Smit", "given": "G. N."}],
    }
    listed, _ = Citations().write(references.START, {"a": facts})
    _must(listed and "Smit" in listed[0][1], listed)


def _open_browser():
    """Load the built-in browser and the view with the printed pages."""
    from PyQt6.QtWebEngineWidgets import QWebEngineView

    from .view import printed  # they are only loaded when they are needed

    _must(printed.PrintedPages and QWebEngineView, "no browser")


def _ask_engine():
    """Look whether the engine knows every option that the app uses."""
    found = program(assistant.ENGINE)
    _must(found, "no engine")
    done = subprocess.run(
        [found, "--help"], capture_output=True, timeout=PATIENCE, **QUIET
    )
    known = (done.stdout + done.stderr).decode("utf-8", "replace")
    wanted = {
        **assistant.OPTIONS,
        **assistant.WHOLE,
        **assistant.PART,
        **assistant.NO_CARD,
    }
    missing = [o for o in wanted if o not in known]
    _must(not missing, missing)


def run(path):
    """Do all checks.

    Arguments:
    path -- the file for the report

    Returns:
    0 if all is well, and otherwise 1.
    """
    lines, wrong = [], 0
    for check in (_read_pdf, _write_reference, _open_browser, _ask_engine):
        try:
            check()
            lines.append(f"good: {check.__name__}")
        except Exception:  # the report must show whatever is wrong
            wrong = 1
            lines.append(f"WRONG: {check.__name__}\n{traceback.format_exc()}")
    Path(path).write_text("\n".join(lines), "utf-8")
    return wrong
