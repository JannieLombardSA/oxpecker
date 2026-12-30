"""Asks a real language model real questions about free papers.

GitHub runs this (see .github/workflows/model.yml), because the ordinary
tests only use a stand-in that always behaves. It prints the answers, so
that a person can read them.

Use: python3 tools/model/try_model.py qwen3:4b
"""

import os
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from oxpecker.model import layout, ollama, reflow, summary

# Papers with a free licence (CC BY), and what a researcher would ask
PAPERS = {
    "https://journals.abcjournal.aosis.co.za/index.php/abc/article/"
    "download/1051/1002": (
        "How do you calculate transect length",
        "How do I work out the transect width?",
        "Is this better than the Domin-Krajina scale?",
        "How many quadrats did they use?",
        "What was the rainfall at the site?",
    ),
    "https://journals.plos.org/plosone/article/file"
    "?id=10.1371/journal.pone.0153639&type=printable": (
        "So what did they find?",
        "How did they collect the data?",
        "What are the weak points?",
    ),
}


def fetch(address):
    """Download a paper and return its sentences.

    Arguments:
    address -- where the PDF is
    """
    asked = urllib.request.Request(
        address, headers={"User-Agent": "Mozilla/5.0 (oxpecker test)"}
    )
    path = Path(tempfile.mkdtemp()) / "paper.pdf"
    with urllib.request.urlopen(asked, timeout=60) as r:
        path.write_bytes(r.read())
    return summary.sentences(reflow.to_text(layout.analyse(path)))


def show(title, points, dropped, start):
    """Print an answer.

    Arguments:
    title -- what was asked
    points -- a list of Point
    dropped -- how many sentences did not pass the check
    start -- when it was asked
    """
    print(f"\n### {title}  ({time.time() - start:.0f} s, {dropped} dropped)")
    for p in points:
        gap = "\n" if p.opens else ""
        print(f"{gap}{p.text} [p{p.sources[0].page}]")


class Loud(ollama.Helper):
    """The helper, but it also prints what the model really wrote."""

    def ask(self, rules, task, shape=None):
        """Ask, and print the answer as it came.

        Arguments:
        rules, task, shape -- as in Helper.ask()
        """
        said = super().ask(rules, task, shape)
        print(f"  raw: {said}")
        return said


def main():
    """Ask everything and print it."""
    helper = Loud(sys.argv[1])
    for address, questions in PAPERS.items():
        print(f"\n\n========== {address}")
        try:
            found = fetch(address)
        except OSError as e:
            print("not downloaded:", e)
            continue
        print(len(found), "sentences", sum(len(s.text) for s in found))
        for question in questions:
            start = time.time()
            points, dropped, _ = summary.answer(helper, found, question)
            show(question, points, dropped, start)
        for part in summary.PARTS:
            start = time.time()
            show(part, *summary.plain(helper, found, part), start)


main()
