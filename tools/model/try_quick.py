"""Compares language models on the short tasks of the app.

Use: python3 tools/model/try_quick.py NAME
Every exercise of the Academy is judged with its own good answer, with half
of it and with the answer to another exercise. A few passages are explained,
and questions about two papers are answered. The result is read by a person.
"""

import json
import sys
import time
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from copris.model import explain, feedback, ollama, writing  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
PASSAGES = [
    ("Fires are a major cause of N loss in many savanna ecosystems, because N is volatilised at low temperatures.", "Nutrient cycling in mopane veld"),
    ("Resources rich in labile N and C will speed up decomposition and N mineralisation, whereas a high C:N ratio leads to immobilisation.", "Nutrient cycling in mopane veld"),
    ("We fitted a generalised linear mixed model with a negative binomial error distribution and site as a random intercept, because counts were overdispersed.", "Dung counts of black rhino"),
    ("Occupancy was estimated at 0.62 (95% CI 0.41-0.79) after correcting for imperfect detection.", "Camera traps for leopards"),
    ("There was no significant effect of clearing on grass biomass (F1,18 = 2.31, p = 0.146).", "Bush clearing"),
]


def main():
    """Try one model."""
    if sys.argv[1] == "own":
        from copris.model import assistant
        folder = Path("/tmp/models"); folder.mkdir(exist_ok=True)
        helper = assistant.Helper(folder)
        helper.model = folder / "gemma.gguf"
    else:
        helper = ollama.Helper(sys.argv[1])
    start = time.time(); helper.warm(); print(f"loaded in {time.time() - start:.0f} s")
    for text, title in PASSAGES:
        start = time.time()
        said = explain.ask(helper, text, text, title)
        print(f"\n### {text[:60]} ({time.time() - start:.0f} s, {len(said.split())} words)\n{said}")
    data = json.loads((ROOT / "copris/lang/course.en-GB.json").read_text("utf-8"))
    tasks = [l["try"] for c in data["courses"] for l in c["lessons"] if l.get("try")]
    print(f"\n{len(tasks)} exercises; keys {list(tasks[0])}")
    count = {k: Counter() for k in ("good", "half", "other")}
    spent = []
    for i, t in enumerate(tasks[::2]):
        sample, ask, points = t["answer"], t["ask"], t["points"]
        words = sample.split()
        for kind, answer in (
            ("good", sample.replace("rhino", "kudu") + " "),
            ("half", " ".join(words[: len(words) // 2])),
            ("other", tasks[(2 * i + 7) % len(tasks)]["answer"]),
        ):
            start = time.time()
            out = feedback.judge(helper, (ask, sample, points, answer))
            spent.append(time.time() - start)
            count[kind][out.verdict or "unclear"] += 1
            if i < 3:
                print(kind, out.states, out.whys, out.advice)
    print({k: dict(v) for k, v in count.items()})
    print(f"judging: {sum(spent) / len(spent):.1f} s on average")
    w = next(t for t in tasks if "waterholes" in t["ask"])
    ask, sample = w["ask"], w["answer"]
    mine = ("More usage of waterholes by animals are causing overgrazing at the waterholes.\n\nWhat measurment will define if waterholes are used more and that it subsequently cause bare ground?")
    print("waterholes:", feedback.judge(helper, (ask, sample, w["points"], mine)))
    sys.argv = [sys.argv[0], sys.argv[1], "rhino"]
    import try_model as tm
    for name in ("rhino", "bush"):
        address, *questions = tm.PAPERS[name]
        found = tm.fetch(address)
        for q in questions:
            start = time.time()
            points, dropped, _ = writing.answer(helper, found, q)
            tm.show(q, points, dropped, start)
        start = time.time()
        tm.show("found", *writing.summarise(helper, found, "found"), start)


main()
