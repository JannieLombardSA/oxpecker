"""MODEL: the fields that are filled in for every paper of a scoping review.

Books call this charting or coding. The fields are chosen in the plan, before
any paper is read. Here they are listed, checked and counted.
"""

from .words import raw, say

SPLIT = ";"  # "Botswana; Namibia" counts for both countries


def _lines(text):
    """Return the fields a person typed, one on each line, without doubles.

    Arguments:
    text -- the text of the box
    """
    out = {}
    for line in text.splitlines():
        name = " ".join(line.split())
        out.setdefault(name.lower(), name)
    return [name for low, name in out.items() if low]


def design():
    """Return the name of the field that is always there: the study design."""
    return say("chart.design")


def designs():
    """Return the study designs to choose from."""
    return raw("chart.designs")


def counted(data):
    """Return the fields whose answers are counted.

    Arguments:
    data -- the content of the review
    """
    first = design()
    more = [f for f in _lines(data["chart"]) if f.lower() != first.lower()]
    return [first, *more]


def described(data):
    """Return the fields that are only described in words.

    Arguments:
    data -- the content of the review
    """
    known = {f.lower() for f in counted(data)}
    return [f for f in _lines(data["chart_text"]) if f.lower() not in known]


def fields(data):
    """Return every field, in the order they are filled in.

    Arguments:
    data -- the content of the review
    """
    return counted(data) + described(data)


def answers(record):
    """Return what was filled in for a paper.

    Arguments:
    record -- one record of the review

    Returns:
    A dictionary: field -> {"value", "page", "none"}. "none" is True if the
    paper does not report it.
    """
    return record["notes"].get("chart", {})


def shown(record, field):
    """Return the answer for a field as text.

    Arguments:
    record -- one record of the review
    field -- the name of the field

    Returns:
    The value, "Not reported", or an empty text if it is still open.
    """
    one = answers(record).get(field, {})
    return say("chart.none") if one.get("none") else one.get("value", "")


def complete(data, record):
    """Return True if every field of a paper has an answer.

    Arguments:
    data -- the content of the review
    record -- one of its records
    """
    return all(shown(record, f) for f in fields(data))


def counts(records, field):
    """Count the papers for every answer to a field.

    Arguments:
    records -- the papers in the review
    field -- the name of the field

    Returns:
    A list of (answer, papers), most papers first. A paper with two answers
    counts for both, so the numbers can add up to more than the papers.
    "Not reported" always comes last.
    """
    names, numbers = {}, {}
    for r in records:
        parts = [" ".join(p.split()) for p in shown(r, field).split(SPLIT)]
        # A set: "Botswana; botswana" is one answer
        for low in {p.lower() for p in parts if p}:
            word = next(p for p in parts if p.lower() == low)
            names.setdefault(low, word)
            numbers[low] = numbers.get(low, 0) + 1
    last = say("chart.none").lower()
    order = sorted(numbers, key=lambda k: (k == last, -numbers[k], k))
    return [(names[k], numbers[k]) for k in order]
