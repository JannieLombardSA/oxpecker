"""Judges half answers of which a person decided what is in them, point by point."""
import json, re, sys, time
from collections import Counter
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from copris.model import assistant, feedback
from copris.model.words import say
LABELS = ["ypp", "ypyp", "nyy", "yn", "yyp", "yyy", "yyy", "ypn", "yyn", "yy", "yny", "ypy", "ypn", "yyny", "yyy", "yy"]
HEAD = "The exercise: {ask}\n\nANSWER START\n{answer}\nANSWER END\n\n"
WAYS = {
 "first": "Look at this one point only: {point}\n\nFirst copy the words from the student's answer that show it, exactly and between double quotation marks. Then write YES, PARTLY or NO, and then one short sentence that says why. Words that show the point mean YES, even if they are short or could be said better. What stands after “such as” is only an example: another one is just as good. If nothing in the answer shows it, write NO and why. Write nothing else.",
 "after": "Look at this one point only: {point}\n\nWrite YES, PARTLY or NO, then the words from the student's answer that show it, copied exactly and between double quotation marks, then one short sentence that says why. Words that show the point mean YES, even if they are short or could be said better. What stands after “such as” is only an example: another one is just as good. If nothing in the answer shows it, write NO and why. Write nothing else.",
 "plain": "Question about the student's answer: {point}\n\nAnswer with YES, PARTLY or NO. Then explain it in one short sentence, in which you quote the words of the student between double quotation marks.",
}
way = WAYS[sys.argv[1]]
data = json.loads((ROOT / "copris/lang/course.en-GB.json").read_text("utf-8"))
tasks = [l["try"] for c in data["courses"] for l in c["lessons"] if l.get("try")][::2]
helper = assistant.Helper(Path("/tmp/models") / assistant.NAME)
helper.ways = [assistant.NO_CARD]
count, spent = Counter(), []
def judge(ask, points, answer):
    states, whys = [], []
    for p in points:
        said = helper.ask(say("prompt.judge_rules"), (HEAD + way).format(ask=ask, answer=answer, point=p))
        one = feedback._backed(feedback.read("1. " + said.replace("\n", " "), 1), answer)
        states += one.states; whys.append(said)
    return feedback.Feedback(states, whys)
for t, label in zip(tasks, LABELS):
    words = t["answer"].split()
    for kind, answer, want in (("half", " ".join(words[: len(words) // 2]), label), ("good", t["answer"] + " ", "y" * len(t["points"])), ("other", tasks[(tasks.index(t) + 5) % 16]["answer"], "n" * len(t["points"]))):
        start = time.time()
        out = judge(t["ask"], t["points"], answer)
        spent.append(time.time() - start)
        for p, s, w, why in zip(t["points"], out.states, want, out.whys):
            if w == "p": continue
            right = "unsure" if s == "unsure" else "right" if (s == "yes") == (w == "y") else "partly" if s == "partly" else "too kind" if w == "n" else "too strict"
            count[kind, right] += 1
            if right != "right": print(kind, right, "|", p, "|", s, repr(why), "|", answer[:90].replace("\n", " "))
        count[kind, "verdict", out.verdict or "none"] += 1
for k, v in sorted(count.items()): print(k, v)
print(f"{sum(spent)/len(spent):.1f} s")
