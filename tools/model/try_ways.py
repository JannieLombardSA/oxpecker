"""Starts the engine as the app does, on an imitated card and without one."""
import sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))
from copris.model import assistant, explain
text = "There was no significant effect of clearing on grass biomass (P = 0.146)."
for ways in (None, [assistant.NO_CARD]):
    helper = assistant.Helper(Path("/tmp/models") / assistant.NAME)
    helper.ways = ways or helper.ways
    start = time.time()
    if ways:
        print(explain.ask(helper, text, text, "Bush clearing"))
    else:  # the imitated card is far too slow for a long text
        print(helper.ask("Be short.", "What is mopane? Six words."))
    print("WAY", helper.ways[0], round(time.time() - start, 1), "s with loading")
    log = helper.log.read_text(errors="replace")
    print("\n".join(l for l in log.splitlines() if "buffer size" in l or "offloaded" in l or "ASSERT" in l))
    helper.stop()
