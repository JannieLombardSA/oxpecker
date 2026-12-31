"""Checks real papers with a known standing, to read the result.

Use: python3 tools/lookup/try_lookup.py
Retracted papers, papers with a warning or a correction, and ordinary papers
are checked by their DOI. Free PDFs are checked from the file alone, as the
app does when a person chooses a PDF.
"""

import sys
import tempfile
import urllib.request
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))

from copris.model import checker, documents, review  # noqa: E402
from copris.model.findings import Level  # noqa: E402
from copris.model.net import NetError  # noqa: E402
from copris.model.sources import Sources  # noqa: E402

CROSSREF = "https://api.crossref.org/works?"
OPENALEX = "https://api.openalex.org/works?"
KNOWN = {
    "microplastics, Science": "10.1126/science.aad8828",
    "MMR and autism, Lancet": "10.1016/s0140-6736(97)11096-0",
    "Surgisphere, Lancet": "10.1016/s0140-6736(20)31180-6",
    "Surgisphere, NEJM": "10.1056/nejmoa2007621",
    "arsenic life, Science": "10.1126/science.1197258",
    "social spiders, Am Nat": "10.1086/686220",
    "STAP cells, Nature": "10.1038/nature12968",
    "gay canvassers, Science": "10.1126/science.1256151",
    "hydroxychloroquine, IJAA": "10.1016/j.ijantimicag.2020.105949",
    "GM maize rats, FCT": "10.1016/j.fct.2012.08.005",
    "adult stem cells, Nature": "10.1038/nature00870",
}
SOUND = {
    "elephants in mopane": "10.1017/s0266467405002804",
    "variable-sized transects": "10.4102/abc.v18i1.1051",
    "kudu browse in mopani veld": "10.1080/0035919x.2015.1102174",
    "Clark small mammals": "10.1007/s00442-005-0004-9",
    "Maycock boreal forest": "10.2307/1942179",
    "PRISMA 2020": "10.1136/bmj.n71",
}
sources = Sources("")
real_refs = sources.retracted_among


def names(report):
    """Return the serious findings of a report as short words."""
    return "; ".join(
        f"{f.level.name}:{f.title}"
        for f in report.findings
        if f.level >= Level.CAUTION or f.level == Level.UNKNOWN
    )


def by_doi(title, dois, good):
    """Check papers by DOI and print those that went wrong.

    Arguments:
    title -- the name of the group
    dois -- the DOIs
    good -- a function that tells whether a Level is as it must be
    """
    sources.retracted_among = lambda refs: []
    count = Counter()
    for doi in dois:
        report = checker.check(sources, doi)
        level = report.level
        ok = good(level)
        count["as expected" if ok else "NOT as expected"] += 1
        if not ok:
            print(f"   {doi} {level.name} | {report.title[:70]}")
            print(f"      {names(report)}")
    sources.retracted_among = real_refs
    print(f"== {title}: {dict(count)}\n", flush=True)


def updated(kind, rows):
    """Return DOIs of papers that got a notice, drawn by chance.

    Arguments:
    kind -- the kind of notice, as Crossref names it
    rows -- how many
    """
    url = f"{CROSSREF}filter=update-type:{kind}&sample={rows}&select=DOI,update-to"
    out = []
    for item in sources._fetch(url, "")["message"]["items"]:
        for one in item.get("update-to", []):
            if one.get("type") == kind:
                out.append(one["DOI"].lower())
    return list(dict.fromkeys(out))[:rows]


def drawn(which, rows, seed=11):
    """Return works drawn by chance from OpenAlex.

    Arguments:
    which -- the filter
    rows -- how many
    seed -- so that the same ones come back
    """
    url = (
        f"{OPENALEX}filter={which}&sample={rows}&seed={seed}&per-page={rows}"
        "&select=id,doi,title,best_oa_location,is_retracted"
    )
    return [w for w in sources._fetch(url, "")["results"] if w["doi"]]


def by_pdf(title, works, bad):
    """Check PDFs from the file alone, exactly as the app does it.

    Arguments:
    title -- the name of the group
    works -- records of OpenAlex, to know what each file really is
    bad -- True if they were retracted
    """
    count = Counter()
    for w in works:
        true = checker.doi_of(w)
        where = (w.get("best_oa_location") or {}).get("pdf_url")
        if true.startswith("10.1371"):
            where = (
                "https://journals.plos.org/plosone/article/file"
                f"?id={true}&type=printable"
            )
        try:
            asked = urllib.request.Request(
                where, headers={"User-Agent": "Mozilla/5.0"}
            )
            with urllib.request.urlopen(asked, timeout=40) as r:
                data = r.read()
        except Exception:
            count["no PDF"] += 1
            continue
        if not data.startswith(b"%PDF"):
            count["no PDF"] += 1
            continue
        path = Path(tempfile.mkdtemp()) / "paper.pdf"
        path.write_bytes(data)
        try:
            text = documents.read_text(path)
        except (ValueError, OSError):
            count["not readable"] += 1
            continue
        doi, found = documents.article_doi(text), None
        first = doi
        if doi:
            try:
                found = sources.work(doi)
            except NetError:
                pass
        shown = (found or {}).get("display_name") or ""
        if not documents.matches_title(text, checker.clean(shown)):
            doi, found = "", None
        sources.retracted_among = lambda refs: []
        report = checker.check(sources, doi, None, text)
        if doi and doi.lower() != true:
            count["WRONG PAPER"] += 1
            print(f"   wrong: is {true}, taken for {doi}")
        elif not doi:
            count["paper not recognised"] += 1
            print(f"   not recognised: {true}, first DOI {first or 'none'}")
        elif (report.level == Level.STOP) == bad:
            count["as expected"] += 1
        else:
            count["NOT as expected"] += 1
            print(f"   {true} {report.level.name} {names(report)}")
    print(f"== {title}: {dict(count)}\n", flush=True)


def main():
    """Do every group."""
    stop = lambda v: v == Level.STOP  # noqa: E731
    print("Levels:", [v.name for v in Level])
    for name, doi in {**KNOWN, **SOUND}.items():
        report = checker.check(sources, doi)
        print(f"{report.level.name:8} {name}: {names(report)}")
    print(flush=True)
    jobs = [
        lambda: by_doi("Retracted, by DOI", updated("retraction", 80), stop),
        lambda: by_doi(
            "Expression of concern, by DOI",
            updated("expression_of_concern", 25),
            lambda v: v in (Level.SERIOUS, Level.STOP),
        ),
        lambda: by_doi(
            "Correction, by DOI",
            updated("correction", 25),
            lambda v: v < Level.SERIOUS,
        ),
        lambda: by_doi(
            "Ordinary papers, by DOI",
            [
                checker.doi_of(w)
                for w in drawn("is_retracted:false,type:article", 80)
            ],
            lambda v: v < Level.SERIOUS,
        ),
        lambda: by_pdf(
            "Retracted, by PDF (PLOS)",
            drawn("is_retracted:true,doi_starts_with:10.1371", 30),
            True,
        ),
        lambda: by_pdf(
            "Retracted, by PDF (other publishers)",
            drawn("is_retracted:true,has_pdf_url:true", 60),
            True,
        ),
        lambda: by_pdf(
            "Ordinary papers, by PDF",
            drawn("is_retracted:false,type:article,has_pdf_url:true", 60),
            False,
        ),
    ]
    for job in jobs:
        try:
            job()
        except (NetError, KeyError) as e:
            print("== could not be done:", repr(e), "\n", flush=True)


if __name__ == "__main__":
    main()
