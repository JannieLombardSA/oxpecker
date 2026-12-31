"""Asks a real language model real questions about free papers.

GitHub runs this (see .github/workflows/model.yml), because the ordinary
tests only use a stand-in that always behaves. It prints the answers, so
that a person can read them.

Use: python3 tools/model/try_model.py qwen3:4b rhino
"""

import os
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from copris.model import layout, ollama, reflow, summary, writing

# Free papers of different kinds, and what a researcher would ask. The last
# question of each one is not answered in the paper.
PAPERS = {
    "scan": (  # an old scan with formulas
        "https://journals.abcjournal.aosis.co.za/index.php/abc/article/"
        "download/1051/1002",
        "How do you calculate transect length",
        "How do I work out the transect width?",
        "Is this better than the Domin-Krajina scale?",
        "How many quadrats did they use?",
        "What was the rainfall at the site?",
    ),
    "rhino": (
        "https://journals.plos.org/plosone/article/file"
        "?id=10.1371/journal.pone.0069771&type=printable",
        "So what did they find? Do elephants affect rhinos or not?",
        "How did they work out what the animals ate?",
        "What are the weak points of this?",
        "What did the work cost?",
    ),
    "bush": (
        "https://www.nature.com/articles/s41598-022-26639-4.pdf",
        "Does it help to thin the bush?",
        "Will it come back after I have thinned it?",
        "How did they choose what to cut?",
        "How many elephants were counted?",
    ),
    "sleep": (  # a medical trial
        "https://journals.plos.org/plosone/article/file"
        "?id=10.1371/journal.pone.0244717&type=printable",
        "Did the app work?",
        "How many people took part and how many dropped out?",
        "Can I trust this result?",
        "Which blood tests were done?",
    ),
    "drought": (
        "https://journals.plos.org/plosone/article/file"
        "?id=10.1371/journal.pone.0209678&type=printable",
        "What happened to the rhinos in the drought?",
        "Were white rhino hit harder than black rhino?",
        "What should managers do about it?",
        "How much milk do calves drink?",
    ),
    "tracks": (  # compares two methods
        "https://link.springer.com/content/pdf/10.1007/"
        "s10344-009-0264-5.pdf",
        "Which method is better?",
        "How did they follow the animals?",
        "Can I use only one of the two methods?",
        "What was the soil type?",
    ),
    "cameras": (  # full of terms from computing
        "https://arxiv.org/pdf/2408.14348v3",
        "How accurate must the model be before I can use it?",
        "How many pictures do you need to train it?",
        "What does this mean for my own camera traps?",
        "What did the cameras cost?",
    ),
}


def fetch(address):
    """Download a paper and return its sentences.

    Arguments:
    address -- where the PDF is
    """
    asked = urllib.request.Request(
        address, headers={"User-Agent": "Mozilla/5.0 (copris test)"}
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
        page = f"p{p.sources[0].page}" if p.sources else "no page"
        print(f"{gap}{p.text} [{page}]")


class Loud(ollama.Helper):
    """The helper, but it also prints what the model really wrote."""

    def ask(self, rules, task, afresh=False, told=None, stopped=None):
        """Ask, and print the answer as it came.

        Arguments:
        rules, task, afresh, told, stopped -- as in Helper.ask()
        """
        said = super().ask(rules, task, afresh, told, stopped)
        print("  raw:", said.replace("\n", "\n       "))
        return said


def main():
    """Ask everything about one paper and print it."""
    helper = Loud(sys.argv[1])
    address, *questions = PAPERS[sys.argv[2]]
    found = fetch(address)
    print(len(found), "sentences", sum(len(s.text) for s in found), "letters")
    for question in questions:
        start = time.time()
        points, dropped, _ = writing.answer(helper, found, question)
        show(question, points, dropped, start)
    for part in summary.PARTS:
        start = time.time()
        show(part, *writing.summarise(helper, found, part), start)


main()
