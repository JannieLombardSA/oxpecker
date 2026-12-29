"""Tests. Run them with: python3 -m unittest"""

import functools
import sys
import tempfile

if sys.platform == "win32":
    # Windows can't delete a file that is still open, such as the library.
    tempfile.TemporaryDirectory = functools.partial(
        tempfile.TemporaryDirectory, ignore_cleanup_errors=True
    )
