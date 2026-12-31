"""Lets the engine that comes with the Windows version answer one question."""

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))
from copris.model import assistant, explain

helper = assistant.Helper(Path(sys.argv[1]))
for text in ("There was no significant effect (P = 0.146).", "Occupancy was 0.62 (95% CI 0.41-0.79)."):
    start, seen = time.time(), []
    said = explain.ask(helper, text, text, "Leopards", seen.append, None)
    print(round(time.time() - start, 1), "s,", len(seen), "parts:", said, flush=True)
    assert len(said) > 40
helper.stop()
