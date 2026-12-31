"""MODEL: writes a finished guided review as a report and as tables."""

import csv
from pathlib import Path

from .. import __version__
from . import guided, guided_chart, review
from .checker import short_authors
from .evidence import PAGE, rich
from .tables import EDITED
from .words import count, raw, say

# What a line of the record is called if an assistant from outside did it
ASSISTANT = "assistant"

# The coloured cells are light, so their text is dark in every look.
INK = "style='color:#2b2520'"


def _cell(text, colour="#e3eee6", width=""):
    """Return one box of the flow diagram.

    Arguments:
    text -- what is in it
    colour -- its background
    width -- for example "46%", or an empty text
    """
    size = f" width='{width}'" if width else ""
    return f"<td{size} bgcolor='{colour}' {INK}>{rich(text)}</td>"


def _column(numbers, title=""):
    """Draw the flow of one group of papers.

    Arguments:
    numbers -- the counts of the group, as from guided.flow()
    title -- the name of the group, or an empty text

    Returns:
    HTML with one row for each stage: what goes on at the left, what is left
    out at the right.
    """
    sources = "\n".join(f"{k}: {n}" for k, n in numbers["sources"].items())
    why = "\n".join(f"{name}: {n}" for name, n in numbers["why"].items())
    rows = [
        ("found", "doubles", sources),
        ("sorted", "out_first", ""),
        ("wanted", "no_copy", ""),
        ("read", "out_read", ""),
        ("included", "", ""),
    ]
    out = []
    if title:
        out.append(f"<tr><td colspan='3'><b>{rich(title)}</b></td></tr>")
    for left, right, extra in rows:
        a = say(f"flow.{left}", n=numbers[left])
        if extra:
            a += "\n" + extra
        line = _cell(a, width="46%")
        if right:
            b = say(f"flow.{right}", n=numbers[right])
            if right == "out_read" and why:
                b += "\n" + why
            line += "<td width='6%' align='center'>\u2192</td>"
            line += _cell(b, "#f3ece0")
        else:
            line += "<td/><td/>"
        out.append(f"<tr>{line}</tr>")
        if right:
            out.append("<tr><td align='center'>\u2193</td><td/><td/></tr>")
    return (
        "<table width='100%' cellpadding='8' cellspacing='0'>"
        + "".join(out)
        + "</table>"
    )


def flow_html(numbers):
    """Draw the flow diagram.

    The layout follows the PRISMA 2020 flow diagram (Page et al. 2021, BMJ
    372:n71, licence CC BY 4.0), redrawn here in plain words. As there,
    papers from databases and papers found in other ways stay apart until
    the end.

    Arguments:
    numbers -- the counts from guided.flow()

    Returns:
    HTML.
    """
    if not numbers["groups"]:
        return _column(numbers)
    halves = "".join(
        f"<td width='50%' valign='top'>{_column(part, say(f'flow.{name}'))}"
        "</td>"
        for name, part in numbers["groups"].items()
    )
    whole = _cell(say("flow.whole", n=numbers["included"]))
    return (
        f"<table width='100%' cellspacing='6'><tr>{halves}</tr></table>"
        f"<table width='100%' cellpadding='8'><tr>{whole}</tr></table>"
    )


def counts_html(data, records):
    """Show how many papers there are for every answer to every field.

    Arguments:
    data -- the content of the review
    records -- its records

    Returns:
    HTML with one table for each field that is counted.
    """
    papers = guided.included(records)
    out = [f"<p><b>{rich(say('chart.banner'))}</b></p>"]
    for field in guided_chart.counted(data):
        rows = "".join(
            f"<tr><td width='70%'>{rich(answer)}</td>"
            f"<td align='right'>{n}</td></tr>"
            for answer, n in guided_chart.counts(papers, field)
        )
        head = _cell(field) + _cell(say("chart.papers"))
        out.append(
            "<table width='100%' cellpadding='6' cellspacing='0' border='1' "
            f"style='border-collapse:collapse'><tr>{head}</tr>{rows}</table>"
            "<br>"
        )
    out.append(f"<p>{rich(say('chart.more_than', n=len(papers)))}</p>")
    return "".join(out)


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
    search, is_map = data["search"], guided.is_map(data)
    out = [say("methods.kind_map" if is_map else "methods.kind")]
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
        from_databases = n["groups"].get(guided.DATABASES, n)
        out.append(
            say(
                "methods.search",
                when=search["when"],
                sources=", ".join(from_databases["sources"]),
                query=" / ".join(
                    t["query"] for t in guided.used_searches(data)
                ),
                year=data["year"],
                found=from_databases["found"],
                doubles=from_databases["doubles"],
            )
        )
    for place in data["others"]:
        key = {k: place[k] for k in ("name", "when", "how")}
        out.append(say("methods.place", **key))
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
    if is_map:
        names = ", ".join(guided_chart.fields(data))
        out.append(say("methods.chart", names=names))
        out.append(say("methods.alone"))
    else:
        out.append(say("methods.judge"))
    if data["combine"]:
        out.append(say("methods.combine", how=data["combine"]))
    out.append(say("methods.no_sum_map" if is_map else "methods.no_sum"))
    return out


def _judged(record):
    """Return the notes on a paper and how strong it is, line by line.

    Arguments:
    record -- one record of a systematic review
    """
    rows = [
        f"<b>{say('note.' + f['key'])}:</b> {rich(record['notes'][f['key']])}"
        for f in raw("judge.notes")
        if record["notes"].get(f["key"])
    ]
    for item in raw("judge.items"):
        answer = record["judge"].get(item["key"])
        if answer:
            why = record["judge"].get(item["key"] + "_why", "")
            rows.append(
                f"<b>{item['title']}:</b> {say('judge.' + answer)}"
                + (f" \u2013 {rich(why)}" if why else "")
            )
    overall = record["judge"].get("overall")
    if overall:
        rows.append(f"<b>{say('judge.overall_' + overall)}</b>")
    return rows


def _charted(data, record):
    """Return what a paper says in every field, line by line.

    Arguments:
    data -- the content of a scoping review
    record -- one of its records
    """
    kind = review.document(record["paper"]) or "unknown"
    rows = [f"<b>{say('document.title')}:</b> {say('document.' + kind)}"]
    for field in guided_chart.fields(data):
        page = guided_chart.answers(record).get(field, {}).get("page")
        where = f" ({say('chart.page', n=page)})" if page else ""
        text = rich(guided_chart.shown(record, field) + where)
        rows.append(f"<b>{rich(field)}:</b> {text}")
    return rows


def _included(data, records):
    """Write the papers in the review, with what was noted about each.

    Arguments:
    data -- the content of the review
    records -- the review's records

    Returns:
    HTML.
    """
    out = []
    for r in guided.included(records):
        p = r["paper"]
        line = f"{short_authors(p['authors'], 6)} ({p['year']}). "
        line += f"{p['title']}."
        line += f" {p['journal']}." if p["journal"] else ""
        if p["doi"]:
            line += f" https://doi.org/{p['doi']}"
        elif p["page"]:
            line += f" {p['page']}"
        rows = _charted(data, r) if guided.is_map(data) else _judged(r)
        out.append(f"<p>{rich(line)}<br>{'<br>'.join(rows)}</p>")
    return "".join(out) or f"<p>{say('word.none')}</p>"


def checklist_html():
    """Show where every item of PRISMA-ScR is, and what is still to write.

    Returns:
    HTML: one row for each item of the checklist for scoping reviews.
    """
    rows = "".join(
        f"<tr><td>{n}</td><td>{rich(item)}</td><td>{rich(where)}</td></tr>"
        for n, (item, where) in enumerate(raw("report.scr_items"), 1)
    )
    head = "".join(_cell(x) for x in raw("report.scr_columns"))
    return (
        f"<p>{rich(say('report.scr_text'))}</p>"
        "<table width='100%' cellpadding='5' cellspacing='0' border='1' "
        f"style='border-collapse:collapse'><tr>{head}</tr>{rows}</table>"
    )


def by_assistants(log):
    """Say what assistants from outside, such as Claude, did in a review.

    Arguments:
    log -- its record, from GuidedStore.read_log()

    Returns:
    A list of sentences, one for each assistant. It is empty if a person did
    everything.
    """
    # "Claude | 10.1234/ab | first" -> "Claude"
    names = [
        text.split(" | ")[0] for _, what, text in log if what == ASSISTANT
    ]
    return [
        count("report.assistant", names.count(name), name=name)
        for name in dict.fromkeys(names)
    ]


def by_hand(log):
    """Say that values were changed in the database itself, if they were.

    Arguments:
    log -- the record of the review

    Returns:
    A list with one sentence, or an empty list.
    """
    n = sum(what == EDITED for _, what, _ in log)
    return [count("report.edited", n)] if n else []


def ai_html(log, uses):
    """Write for what artificial intelligence was used.

    Arguments:
    log -- the record of the review
    uses -- the uses for its papers, from AiLog.uses()

    Returns:
    HTML. It also says so if there was none.
    """
    lines = by_assistants(log)
    if uses:
        lines.append(count("report.ai_uses", len(uses)))
    if not lines:
        lines.append(say("report.ai_none"))
    lines.append(say("report.ai_limit"))
    out = "".join(f"<p>{rich(line)}</p>" for line in lines)
    if uses:
        head = "".join(_cell(x) for x in raw("report.ai_columns"))
        rows = "".join(
            "<tr>" + "".join(f"<td>{rich(x)}</td>" for x in use) + "</tr>"
            for use in uses
        )
        out += (
            "<br><table width='100%' cellpadding='5' cellspacing='0' "
            "border='1' "
            f"style='border-collapse:collapse'><tr>{head}</tr>{rows}</table>"
        )
    return out


def report(data, records, log, uses=()):
    """Write the whole review as one page.

    Arguments:
    data -- the content of the review
    records -- its records
    log -- its record, from GuidedStore.read_log()
    uses -- what AI was used for, from AiLog.uses()

    Returns:
    HTML, ready to be printed to a PDF.
    """
    changes = [f"{at}: {text}" for at, what, text in log if what == "plan"]
    left_out = [
        f"{short_authors(r['paper']['authors'])} ({r['paper']['year']}). "
        f"{r['paper']['title']}. "
        + (r["final_reason"] or say("guided.read.decided_no_copy"))
        for r in records
        if r["final"] in (guided.OUT, guided.NO_COPY)
    ]
    question, is_map = guided.question_text(guided.asked(data)), guided.is_map(
        data
    )
    none = say("word.none")
    if is_map:
        results = [
            ("counts", counts_html(data, records)),
            ("gaps", rich(data["gaps"]) or none),
        ]
        last = [
            ("scr", checklist_html()),
            ("standards", rich(say("report.standards_map"))),
        ]
    else:
        results = [
            ("together", together_html(records)),
            ("agree", rich(data["agree"]) or none),
            ("differ", rich(data["differ"]) or none),
        ]
        last = [("standards", rich(say("report.standards_text")))]
    parts = [
        ("question", rich(question)),
        ("rules", rich(data["include"])),
        (
            "methods",
            "".join(
                f"<p>{rich(x)}</p>"
                for x in methods(data, records)
                + by_assistants(log)
                + by_hand(log)
            ),
        ),
        ("ai", ai_html(log, uses)),
        ("changes", rich("\n".join(changes)) or say("word.none")),
        ("flow", flow_html(guided.flow(data, records))),
        ("papers", _included(data, records)),
        *results,
        ("limits", rich(data["limits"]) or say("word.none")),
        ("answer", rich(data["answer"]) or say("word.none")),
        ("left_out", rich("\n".join(left_out)) or say("word.none")),
        *last,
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


def _document(record):
    """Return the kind of document a record is, in words.

    Arguments:
    record -- one record of the review
    """
    return say(f"document.{review.document(record['paper']) or 'unknown'}")


def _searches(data):
    """List every search, in the databases and in other places.

    Arguments:
    data -- the content of the review

    Returns:
    Rows for the columns in "report.search_columns".
    """
    inside, outside = say("flow.databases"), say("flow.other")
    rows = [
        (t["when"], inside, "OpenAlex, Zenodo", t["query"], t["n"])
        + (t["known"], t["used"])
        for t in data["tries"]
    ]
    for i in data["imports"]:
        place = outside if i.get("group") == guided.OTHER else inside
        used = say("word.yes")
        rows.append((i["when"], place, i["name"], i["file"], i["n"], "", used))
    for p in data["others"]:
        n = p.get("typed", 0)
        rows.append((p["when"], outside, p["name"], p["how"], n, "", ""))
    return rows


def _judge_table(_data, records):
    """Return the table of the papers in a systematic review.

    Arguments:
    _data -- not needed: every systematic review has the same columns
    records -- its records

    Returns:
    (the names of the columns, the rows).
    """
    fields = [f["key"] for f in raw("judge.notes")]
    items = [i["key"] for i in raw("judge.items")]
    # Every answer is followed by the reason that was given for it.
    items = [name for i in items for name in (i, f"{i}_why")]
    rows = [
        (
            r["paper"]["title"],
            "; ".join(r["paper"]["authors"]),
            r["paper"]["year"],
            r["paper"]["doi"],
            *(r["notes"].get(k, "") for k in fields),
            r["judge"].get("direction", ""),
            *(r["judge"].get(k, "") for k in items),
            r["judge"].get("overall", ""),
        )
        for r in guided.included(records)
    ]
    heading = ["title", "authors", "year", "doi", *fields]
    return [*heading, "direction", *items, "overall"], rows


def _chart_table(data, records):
    """Return the table of the papers in a scoping review.

    Arguments:
    data -- the content of the review
    records -- its records

    Returns:
    (the names of the columns, the rows). Every field has a second column
    for the page it was found on.
    """
    fields = guided_chart.fields(data)
    heading = [*raw("report.paper_columns")]
    for field in fields:
        heading += [field, say("chart.page_of", field=field)]
    rows = []
    for r in guided.included(records):
        p, filled = r["paper"], guided_chart.answers(r)
        row = [p["title"], "; ".join(p["authors"]), p["year"], p["doi"]]
        row.append(_document(r))
        for field in fields:
            page = filled.get(field, {}).get("page", "")
            row += [guided_chart.shown(r, field), page]
        rows.append(row)
    return heading, rows


def write_uses(path, uses):
    """Write for what artificial intelligence was used as a table.

    Arguments:
    path -- the .csv file
    uses -- from AiLog.uses()
    """
    write_table(path, raw("report.ai_columns"), uses)


def write_tables(folder, data, records, log, uses=()):
    """Write everything behind the report as separate files.

    Arguments:
    folder -- where to put them
    data -- the content of the review
    records -- its records
    log -- its record
    uses -- what AI was used for, from AiLog.uses()

    Returns:
    The Path of the folder.
    """
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    names = raw("report.files")
    write_table(
        folder / names["searches"],
        raw("report.search_columns"),
        _searches(data),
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
                _document(r),
                say(f"flow.{guided.group_of(r)}"),
                r["first"],
                r["first_reason"],
                r["check"],
                r["final"],
                r["final_reason"],
            )
            for r in records
        ],
    )
    make = _chart_table if guided.is_map(data) else _judge_table
    write_table(folder / names["papers"], *make(data, records))
    write_table(folder / names["log"], raw("report.log_columns"), log)
    write_uses(folder / names["ai"], uses)
    papers = [r["paper"] for r in guided.included(records)]
    (folder / names["references"]).write_text(
        review.ris(papers), "utf-8", newline=""
    )
    return folder
