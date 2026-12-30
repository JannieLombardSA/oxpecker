"""MODEL: when a question comes back.

Being asked again after some time makes things stay (Cepeda et al. 2008,
https://doi.org/10.1111/j.1467-9280.2008.02209.x; Adesope et al. 2017,
https://doi.org/10.3102/0034654316689306). The exact days are a choice made
for this app: a day, a week and a month.
"""

from datetime import date, timedelta

DAYS = (1, 7, 28)  # how long until a question comes back, each time
KNOWN = ""  # the date of a question that does not come back any more


def plan(place, today):
    """Return when a question comes back.

    Arguments:
    place -- how often it was answered well since it was new
    today -- the date

    Returns:
    [place, date as text]. The date is KNOWN if it was answered well often
    enough.
    """
    if place >= len(DAYS):
        return [place, KNOWN]
    return [place, (today + timedelta(days=DAYS[place])).isoformat()]


def answered(old, right, today):
    """Return when a question comes back after it was practised.

    Arguments:
    old -- [place, date] of the question
    right -- True if the answer was right
    today -- the date

    Returns:
    [place, date as text]. After a wrong answer it starts from the front.
    """
    return plan(old[0] + 1 if right else 0, today)


def due(questions, today=None):
    """Return the questions that are ready to be practised.

    Arguments:
    questions -- name -> [place, date as text]
    today -- the date, or None for the real one

    Returns:
    Their names, the ones that waited longest first.
    """
    now = (today or date.today()).isoformat()
    ready = [(when, k) for k, (_, when) in questions.items() if when]
    return [k for when, k in sorted(ready) if when <= now]
