"""Looks up printed references in the real databases, to read the result.

Use: python3 tools/lookup/try_lookup.py
The references are of papers about rhinos and vegetation, with books and
reports between them that are in no database.
"""

import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
LIST = Path(__file__).with_name("references.txt")


def main():
    """Look everything up and print what was found."""
    sys.path.insert(0, str(ROOT))
    from copris.model import cited
    from copris.model.sources import Sources

    items = cited.split("References\n" + LIST.read_text("utf-8"))
    start = time.time()
    list(cited.Finder(Sources()).look(items))
    for one in items:
        print(f"[{one.match}] {one.text}")
        if one.paper:
            p = one.paper
            print(f"    -> {p['title']} ({p['year']}) {p['doi']}")
    n = len(items)
    print(f"{n} references in {time.time() - start:.0f} seconds")


if __name__ == "__main__":
    main()
