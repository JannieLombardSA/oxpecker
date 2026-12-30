"""MODEL: which websites the app may open or download from.

Databases of papers hold millions of web addresses, and some no longer lead
to a journal: when a name lapses, anybody can buy it. So the app only goes to
websites it knows. Everything else is blocked, also when a known website
passes the person on to it.
"""

import json
import re
from pathlib import Path
from urllib.parse import urlsplit

_FILE = Path(__file__).resolve().parent.parent / "data" / "websites.json"
_LISTS = json.loads(_FILE.read_text("utf-8"))
# Part of a page, such as a check that a person is there. Never a page.
_HELPERS = frozenset(_LISTS["helpers"])
_KNOWN = frozenset(
    name
    for group, names in _LISTS.items()
    if group not in ("about", "helpers")
    for name in names
)
# "up.ac.za", "colostate.edu", "ub.gov.bw", "uni-bonn.de", "univ-tours.fr"
_ACADEMIC = re.compile(
    r"(?:\.ac\.[a-z]{2}|\.(?:edu|gov|gob|gouv)(?:\.[a-z]{2})?"
    r"|(?:^|\.)uni-[a-z]+\.de|(?:^|\.)univ-[a-z0-9-]+\.fr)$"
)
trusted = set()  # websites the person added in Settings


def host_of(address):
    """Return the name of the website in an address.

    Arguments:
    address -- a web address

    Returns:
    For example "www.koedoe.co.za". Empty if it is not a web address.
    """
    try:
        parts = urlsplit(address.strip())
    except ValueError:
        return ""  # not an address at all
    if parts.scheme not in ("http", "https"):
        return ""
    return (parts.hostname or "").lower().rstrip(".")


def _covered(host, names):
    """Tell whether a website is one of these, or a part of one.

    Arguments:
    host -- for example "onlinelibrary.wiley.com"
    names -- for example {"wiley.com"}

    Returns:
    True for "onlinelibrary.wiley.com", False for "notwiley.com".
    """
    parts = host.split(".")
    return any(".".join(parts[i:]) in names for i in range(len(parts) - 1))


def known(address):
    """Return True if the app may go to this address.

    Arguments:
    address -- a web address
    """
    host = host_of(address)
    return bool(host) and (
        _covered(host, _KNOWN)
        or _covered(host, trusted)
        or _ACADEMIC.search(host) is not None
    )


def part_allowed(address):
    """Return True if a page may show a frame from this address.

    Arguments:
    address -- a web address
    """
    return known(address) or _covered(host_of(address), _HELPERS)


def trust(text):
    """Take over the websites that the person trusts.

    Arguments:
    text -- one website on each line, with or without "https://"
    """
    trusted.clear()
    for line in text.split():
        host = host_of(line if "://" in line else f"https://{line}")
        if "." in host:
            trusted.add(host.removeprefix("www."))
