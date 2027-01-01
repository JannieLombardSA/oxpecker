"""Judges half answers of which a person decided what is in them."""
import json, sys, time
from collections import Counter
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from copris.model import assistant, feedback
# y, n, or p if both yes and no can be defended, for every point of each half
LABELS = ["ypp", "ypyp", "nyy", "yn", "yyp", "yyy", "yyy", "ypn", "yyn", "yy", "yny", "ypy", "ypn", "yyny", "yyy", "yy"]
data = json.loads((ROOT / "copris/lang/course.en-GB.json").read_text("utf-8"))
tasks = [l["try"] for c in data["courses"] for l in c["lessons"] if l.get("try")][::2]
helper = assistant.Helper(Path("/tmp/models") / assistant.NAME)
helper.ways = [assistant.NO_CARD]
count, spent = Counter(), []
for t, label in zip(tasks, LABELS):
    words = t["answer"].split()
    for kind, answer, want in (("half", " ".join(words[: len(words) // 2]), label), ("good", t["answer"] + " ", "y" * len(t["points"])), ("other", tasks[(tasks.index(t) + 5) % 16]["answer"], "n" * len(t["points"]))):
        start = time.time()
        out = feedback.judge(helper, (t["ask"], t["answer"], t["points"], answer))
        spent.append(time.time() - start)
        for p, s, w, why in zip(t["points"], out.states, want, out.whys):
            if w == "p": continue
            right = s == "unsure" and "unsure" or ("right" if (s == "yes") == (w == "y") else "partly" if s == "partly" else "too kind" if w == "n" else "too strict")
            count[kind, right] += 1
            if right != "right": print(kind, right, "|", p, "|", s, why, "|", answer[:90])
        count[kind, "verdict", out.verdict or "none"] += 1
for k, v in sorted(count.items()): print(k, v)
print(f"{sum(spent)/len(spent):.1f} s")
# second wording of the task
