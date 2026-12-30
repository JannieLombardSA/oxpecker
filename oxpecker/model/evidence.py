"""MODEL: the evidence report, with facts and sources only.

The person's own decision, notes and watch list are left out on purpose, so
the report can be handed to anyone and repeated by anyone.
"""

import re
from html import escape

from .. import __version__
from .findings import RECORD, WATCH, Level
from .words import say

PAGE = (
    "<html><head><style>"
    "body {{font-family:Arial, sans-serif; font-size:10pt}}"
    "h1 {{font-size:17pt}} h2 {{font-size:13pt}} h3 {{font-size:11pt}}"
    "p {{text-align:justify}} td, th {{padding:4px}} .small {{font-size:8pt}}"
    "</style></head><body>{body}</body></html>"
)


def rich(text):
    """Make text safe for a page, with working links and line breaks.

    Arguments:
    text -- plain text

    Returns:
    HTML.
    """
    return linked(escape(str(text)).replace("\n", "<br>"))


def linked(html):
    """Make the web addresses in a text work.

    Arguments:
    html -- safe HTML without links

    Returns:
    HTML.
    """
    # "https://doi.org/10.1/x" becomes a link
    return re.sub(
        r"https?://[^\s<]+",
        lambda m: f'<a href="{m.group(0)}">{m.group(0)}</a>',
        html,
    )


def _items(findings):
    """Write findings as paragraphs.

    Arguments:
    findings -- a list of findings

    Returns:
    HTML.
    """
    out = []
    for f in findings:
        lines = [f"<b>{rich(f.title)}</b>"]
        for name in ("detail", "evidence", "source", "link", "basis", "fair"):
            value = getattr(f, name)
            if value:
                lines.append(say(f"evidence.{name}") + rich(value))
        out.append(f"<p>{'<br>'.join(lines)}</p>")
    return "".join(out) or f"<p>{say('word.none')}</p>"


def build(report):
    """Write the evidence report for one paper.

    Arguments:
    report -- a Report

    Returns:
    HTML, ready to be printed to a PDF.
    """
    open_ones = [f for f in report.findings if f.kind != WATCH]
    record = [
        f
        for f in open_ones
        if f.kind == RECORD and f.level not in (Level.PASS, Level.UNKNOWN)
    ]
    sections = [
        ("record", record),
        ("points", report.points),
        ("clear", [f for f in open_ones if f.level == Level.PASS]),
        ("unknown", [f for f in open_ones if f.level == Level.UNKNOWN]),
    ]
    about = ", ".join(
        x for x in (report.authors, report.year, report.journal) if x
    )
    if report.doi:
        about += f"\nhttps://doi.org/{report.doi}"
    body = [
        f"<h1>{say('evidence.title')}</h1>",
        f"<p><b>{rich(report.title)}</b><br>{rich(about)}</p>",
        "<p>"
        + say(
            "evidence.made",
            when=report.checked,
            version=__version__,
            scope=say("scope." + report.text_scope.replace(" ", "_")),
        )
        + "</p>",
        f"<h2>{say('evidence.result')} {rich(report.verdict)}</h2>",
    ]
    for name, findings in sections:
        body.append(f"<h2>{say(f'evidence.{name}_title')}</h2>")
        body.append(f"<p>{say(f'evidence.{name}_about')}</p>")
        body.append(_items(findings))
    body.append(f"<h2>{say('evidence.limits_title')}</h2>")
    body.append(f"<p>{say('evidence.limits')}</p>")
    body.append(f"<h2>{say('evidence.repeat')}</h2>")
    asked = "<br>".join(rich(u) for u in report.requests)
    body.append(f"<p class='small'>{asked or say('word.none')}</p>")
    return PAGE.format(body="".join(body))
