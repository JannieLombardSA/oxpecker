"""MODEL: reads and writes the XML files inside a Word document.

Python leaves out names that are not used when it writes XML. Word needs
them: a document says at the top which names an older program may ignore, and
it is refused if one of these is not explained. So they are all put back.
"""

import re
from io import BytesIO
from xml.etree import ElementTree
from xml.sax.saxutils import quoteattr

_START = re.compile(r"<[^!?][^>]*?(?=/?>)")  # the first real tag


def read(data):
    """Read an XML file.

    Arguments:
    data -- its content

    Returns:
    (the root element, its names as short name -> address).
    """
    names = {}
    for _, (short, address) in ElementTree.iterparse(
        BytesIO(data), ["start-ns"]
    ):
        names.setdefault(short, address)
        # "ns1" and so on are what Python calls names without one of their own
        if not re.fullmatch(r"ns\d+", short):
            ElementTree.register_namespace(short, address)
    return ElementTree.fromstring(data), names


def write(root, names):
    """Write an XML file with all its names.

    Arguments:
    root -- the root element
    names -- as from read()

    Returns:
    The content.
    """
    text = ElementTree.tostring(root, "unicode")
    first = _START.search(text)
    tag = first.group()
    for short, address in names.items():
        name = f"xmlns:{short}" if short else "xmlns"
        if f" {name}=" not in tag:
            tag += f" {name}={quoteattr(address)}"
    text = tag + text[first.end() :]
    head = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
    return (head + text).encode("utf-8")
