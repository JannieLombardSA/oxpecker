"""MODEL: writes a finished guided review as a report and as tables."""

import csv
from pathlib import Path

from .. import __version__
from . import guided, review
from .checker import short_authors
from .evidence import PAGE, rich
from .words import count, raw, say

# The coloured cells are light, so their text is dark in every look.
INK = "style='color:#2b2520'"


def flow_html(numbers):
    """Draw the flow diagram.

    The layout follows the PRISMA 2020 flow diagram (Page et al. 2021, BMJ
    372:n71, licence CC BY 4.0), redrawn here in plain words.

    Arguments:
    numbers -- the counts from guided.flow()

    Returns:
    HTML with one row for each stage: what goes on at the left, what is left
    out at the right.
    """
    sources = "\n".join(
        f"{name}: {n}" for name, n in numbers["sources"].items()
    )
    why = "\n".join(f"{name}: {n}" for name, n in numbers["why"].items())
    rows = [
        ("found", "doubles", sources),
        ("sorted", "out_first", ""),
        ("wanted", "no_copy", ""),
        ("read", "out_read", ""),
        ("included", "", ""),
    ]
    out = []
    for left, right, extra in rows:
        a = say(f"flow.{left}", n=numbers[left])
        if extra:
            a += "\n" + extra
        b = say(f"flow.{right}", n=numbers[right]) if right else ""
        if right == "out_read" and why:
            b += "\n" + why
        arrow = "\u2192" if right else ""
        out.append(
            f"<tr><td width='46%' bgcolor='#e3eee6' {INK}>{rich(a)}</td>"
            f"<td width='6%' align='center'>{arrow}</td>"
            + (
                f"<td bgcolor='#f3ece0' {INK}>{rich(b)}</td>"
                if right
                else "<td/>"
            )
            + "</tr>"
        )
        if left != "included":
            out.append("<tr><td align='center'>\u2193</td><td/><td/></tr>")
    return (
        "<table width='100%' cellpadding='8' cellspacing='0'>"
        + "".join(out)
        + "</table>"
    )


def together_html(records):
    """Put the papers side by side in a table, grouped by their result.

    Arguments:
    records -- the review's records

    Returns:
    HTML.
    """
    heading = "".join(
        f"<td bgcolor='#e3eee6' {INK}><b>{x}</b></td>"
        for x in raw("together.columns")
    )
    rows = [f"<tr>{heading}</tr>"]
    for way, papers in guided.by_direction(records):
        title = count(f"together.group.{way or 'unknown'}", len(papers))
        rows.append(
            f"<tr><td colspan='5' bgcolor='#f3ece0' {INK}>"
            f"<b>{title}</b></td></tr>"
        )
        for r in papers:
            p, n = r["paper"], r["notes"]
            place = "\n".join(
                x for x in (n.get("place"), n.get("sample")) if x
            )
            overall = r["judge"].get("overall")
            cells = (
                f"{short_authors(p['authors'], 2)} ({p['year']})",
                place,
                n.get("treatment", ""),
                n.get("result", ""),
                say(f"together.strength.{overall}") if overall else "",
            )
            rows.append(
                "<tr>"
                + "".join(f"<td>{rich(c)}</td>" for c in cells)
                + "</tr>"
            )
    return (
        "<table width='100%' cellpadding='6' cellspacing='0' border='1' "
        "style='border-collapse:collapse'>" + "".join(rows) + "</table>"
    )


def methods(data, records):
    """Write the methods section from what was really done.

    Arguments:
    data -- the content of the review
    records -- its records

    Returns:
    A list of paragraphs. Nothing is claimed that was not done.
    """
    n = guided.flow(data, records)
    search = data["search"]
    out = [say("methods.kind")]
    out.append(
        say(
            "methods.plan",
            when=data["plan"].get("when", "\u2013"),
            code=data["plan"].get("code", "\u2013"),
        )
    )
    if data["databases"]:
        out.append(say("methods.databases", names=data["databases"]))
    if search:
        out.append(
            say(
                "methods.search",
                when=search["when"],
                sources=", ".join(n["sources"]),
                query=search["query"],
                year=data["year"],
                found=n["found"],
                doubles=n["doubles"],
            )
        )
    if data["known"]:
        out.append(
            say(
                "methods.known",
                n=len(data["known"]),
                got=search.get("known_found", 0),
            )
        )
    else:
        out.append(say("methods.no_known", why=data["known_skip"]))
    out.append(say("methods.sort", n=n["sorted"]))
    size, percent, kappa = guided.second_result(data, records)
    if size and not data["double_skip"]:
        who = "other" if data["sample_by"] == "other" else "self"
        shown = say("methods.no_kappa") if kappa is None else f"{kappa:.2f}"
        out.append(
            say(f"methods.double_{who}", n=size, percent=percent, kappa=shown)
        )
    else:
        out.append(say("methods.no_double", why=data["double_skip"]))
    out.append(say("methods.read", n=n["read"], no_copy=n["no_copy"]))
    out.append(say("methods.judge"))
    if data["combine"]:
        out.append(say("methods.combine", how=data["combine"]))
    out.append(say("methods.no_sum"))
    return out


def _included(records):
    """Write the papers in the review, with notes and judgement.

    Arguments:
    records -- the review's records

    Returns:
    HTML.
    """
    out = []
    for r in guided.included(records):
        p = r["paper"]
        line = f"{short_authors(p['authors'], 6)} ({p['year']}). "
        line += f"{p['title']}. {p['journal']}."
        if p["doi"]:
            line += f" https://doi.org/{p['doi']}"
        rows = [
            f"<b>{say('note.' + f['key'])}:</b> {rich(r['notes'][f['key']])}"
            for f in raw("judge.notes")
            if r["notes"].get(f["key"])
        ]
        for item in raw("judge.items"):
            answer = r["judge"].get(item["key"])
            if answer:
                why = r["judge"].get(item["key"] + "_why", "")
                rows.append(
                    f"<b>{item['title']}:</b> {say('judge.' + answer)}"
                    + (f" \u2013 {rich(why)}" if why else "")
                )
        overall = r["judge"].get("overall")
        if overall:
            rows.append(f"<b>{say('judge.overall_' + overall)}</b>")
        out.append(f"<p>{rich(line)}<br>{'<br>'.join(rows)}</p>")
    return "".join(out) or f"<p>{say('word.none')}</p>"


def report(data, records, log):
    """Write the whole review as one page.

    Arguments:
    data -- the content of the review
    records -- its records
    log -- its record, from GuidedStore.read_log()

    Returns:
    HTML, ready to be printed to a PDF.
    """
    changes = [f"{at}: {text}" for at, what, text in log if what == "plan"]
    left_out = [
        f"{short_authors(r['paper']['authors'])} ({r['paper']['year']}). "
        f"{r['paper']['title']}. {r['final_reason']}"
        for r in records
        if r["final"] == guided.OUT
    ]
    question = guided.question_text(data["question"])
    parts = [
        ("question", rich(question)),
        ("rules", rich(data["include"])),
        (
            "methods",
            "".join(f"<p>{rich(x)}</p>" for x in methods(data, records)),
        ),
        ("changes", rich("\n".join(changes)) or say("word.none")),
        ("flow", flow_html(guided.flow(data, records))),
        ("papers", _included(records)),
        ("together", together_html(records)),
        ("agree", rich(data["agree"]) or say("word.none")),
        ("differ", rich(data["differ"]) or say("word.none")),
        ("limits", rich(data["limits"]) or say("word.none")),
        ("answer", rich(data["answer"]) or say("word.none")),
        ("left_out", rich("\n".join(left_out)) or say("word.none")),
        ("standards", rich(say("report.standards_text"))),
    ]
    body = f"<h1>{rich(data['name'])}</h1>"
    body += f"<p>{say('report.made', version=__version__)}</p>"
    for name, html in parts:
        body += f"<h2>{say('report.' + name)}</h2>{html}"
    return PAGE.format(body=body)


def safe_cell(value):
    """Return a value that a spreadsheet will not run as a formula.

    Arguments:
    value -- anything

    Returns:
    Text. "=1+1" gets a quote mark in front.
    """
    text = str(value)
    return "'" + text if text[:1] in ("=", "+", "-", "@") else text


def write_table(path, heading, rows):
    """Write a table that LibreOffice and Excel can open.

    Arguments:
    path -- the .csv file
    heading -- the names of the columns
    rows -- lists of values
    """
    # utf-8-sig: Excel only sees accents correctly with this mark in front
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        out = csv.writer(f)
        out.writerow(heading)
        out.writerows([safe_cell(v) for v in row] for row in rows)


def write_tables(folder, data, records, log):
    """Write everything behind the report as separate files.

    Arguments:
    folder -- where to put them
    data -- the content of the review
    records -- its records
    log -- its record

    Returns:
    The Path of the folder.
    """
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    names = raw("report.files")
    write_table(
        folder / names["searches"],
        raw("report.search_columns"),
        [
            (t["when"], t["query"], t["n"], t["known"], t["used"])
            for t in data["tries"]
        ],
    )
    write_table(
        folder / names["decisions"],
        raw("report.decision_columns"),
        [
            (
                r["paper"]["title"],
                "; ".join(r["paper"]["authors"]),
                r["paper"]["year"],
                r["paper"]["doi"],
                r["first"],
                r["first_reason"],
                r["check"],
                r["final"],
                r["final_reason"],
            )
            for r in records
        ],
    )
    fields = [f["key"] for f in raw("judge.notes")]
    items = [i["key"] for i in raw("judge.items")]
    write_table(
        folder / names["papers"],
        ["title", "doi", *fields, "direction", *items, "overall"],
        [
            (
                r["paper"]["title"],
                r["paper"]["doi"],
                *(r["notes"].get(k, "") for k in fields),
                r["judge"].get("direction", ""),
                *(r["judge"].get(k, "") for k in items),
                r["judge"].get("overall", ""),
            )
            for r in guided.included(records)
        ],
    )
    write_table(folder / names["log"], raw("report.log_columns"), log)
    papers = [r["paper"] for r in guided.included(records)]
    (folder / names["references"]).write_text(
        review.ris(papers), "utf-8", newline=""
    )
    return folder
