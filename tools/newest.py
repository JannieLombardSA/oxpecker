"""Writes the small file in which installed copies see the newest version.

Use: python tools/newest.py dist/copris_1.8.1_all.deb linux
It writes newest-linux.json next to the package.
"""

import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RELEASES = "https://github.com/JannieLombardSA/oxpecker/releases/download"


def notes(version, text):
    """Return the part of the changelog about one version.

    Arguments:
    version -- for example "1.8.1"
    text -- the whole changelog
    """
    # From "## 1.8.1" up to the next "## " or the end
    part = rf"(?ms)^## {re.escape(version)}\s*$(.*?)(?=^## |\Z)"
    found = re.search(part, text)
    return found.group(1).strip() if found else ""


def describe(package, system, version, log):
    """Return what installed copies need to know about a package.

    Arguments:
    package -- the path of the package
    system -- "linux" or "windows"
    version -- its version
    log -- the whole changelog

    Returns:
    A dictionary.
    """
    package = Path(package)
    return {
        "version": version,
        "system": system,
        "address": f"{RELEASES}/v{version}/{package.name}",
        "sha256": hashlib.sha256(package.read_bytes()).hexdigest(),
        "notes": notes(version, log),
        "size": package.stat().st_size,
    }


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))
    from copris import __version__

    changes = (ROOT / "CHANGELOG.md").read_text("utf-8")
    facts = describe(sys.argv[1], sys.argv[2], __version__, changes)
    target = Path(sys.argv[1]).with_name(f"newest-{sys.argv[2]}.json")
    target.write_text(json.dumps(facts, indent=1), "utf-8")
