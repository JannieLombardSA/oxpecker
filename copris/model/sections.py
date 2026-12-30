"""MODEL: the sections that a person can divide a project into.

Sections are a choice. Without them, a project works as one whole. A note or
statement stands in one section, or in none. A paper can stand in several,
because it often says something about more than one subject.
"""

import uuid

ALL, NONE = "all", ""  # everything, and what is in no section


def new(name):
    """Return a new section.

    Arguments:
    name -- what the person calls it
    """
    return {"id": uuid.uuid4().hex[:12], "name": " ".join(name.split())}


def of_note(data, item):
    """Return the section of a note or statement, or NONE.

    Arguments:
    data -- the content of the project
    item -- the note or statement. One from before there were sections has
        none, and one whose section was removed neither.
    """
    there = {s["id"] for s in data["sections"]}
    return item.get("section") if item.get("section") in there else NONE


def of_paper(data, key):
    """Return the sections of a paper. Without one, a list with NONE.

    Arguments:
    data -- the content of the project
    key -- the paper's key
    """
    have = data["paper_sections"].get(key, [])
    return [s["id"] for s in data["sections"] if s["id"] in have] or [NONE]


def grouped(data, items, places, chosen=ALL):
    """Divide things over the sections.

    Arguments:
    data -- the content of the project
    items -- notes, statements or keys of papers
    places -- gives the sections of one of them, as a list
    chosen -- a section, NONE, or ALL

    Returns:
    A list of (section, its items) in the order of the sections, and what is
    in no section last. Sections without items are left out.
    """
    order = [s["id"] for s in data["sections"]] + [NONE]
    out = [
        (one, [i for i in items if one in places(i)])
        for one in order
        if chosen in (ALL, one)
    ]
    return [(one, found) for one, found in out if found]


def arrange(data, wanted):
    """Give a project other sections. Nothing in it is lost.

    Arguments:
    data -- the content of the project
    wanted -- a list of (id or an empty text for a new one, name)

    Returns:
    The new list of sections. Those without a name are left out. What stood
    in a section that is gone is in no section.
    """
    out = []
    for name_id, name in wanted:
        if not name.strip():
            continue
        one = new(name)
        out.append({**one, "id": name_id or one["id"]})
    there = {s["id"] for s in out}
    for item in data["notes"] + data["statements"]:
        if item.get("section") not in there:
            item["section"] = NONE
    data["paper_sections"] = {
        key: kept
        for key, ids in data["paper_sections"].items()
        if (kept := [i for i in ids if i in there])
    }
    return out
