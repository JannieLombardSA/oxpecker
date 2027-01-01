"""MODEL: the language models on this computer, for the person to choose."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from . import assistant, ollama

OWN, OLLAMA = "own", "ollama"  # who runs the model: the app, or Ollama
# What the person should know about it. The words are in the language file.
QUICK, STEADY, GOOD = "quick", "steady", "good"
SLOW, LARGE, SMALL, UNKNOWN = "slow", "large", "small", "unknown"


@dataclass(frozen=True)
class Choice:
    """One language model."""

    key: str  # how the settings remember it, such as "ollama:gemma4:e2b"
    name: str  # for the person
    size: int  # bytes
    kind: str  # one of the names above


def _kind(name: str) -> str:
    """Return what the person should know about a model in Ollama.

    Arguments:
    name -- for example "qwen3:4b"
    """
    if ollama.is_slow(name):
        return SLOW
    size = ollama.billions(name) or ollama.USUAL
    if size > ollama.LARGEST:
        return LARGE
    if size < ollama.SMALLEST:
        return SMALL
    return GOOD if ollama.choose([name]) else UNKNOWN


def available(folder: Path, theirs: Mapping[str, int]) -> list[Choice]:
    """Return every model that can be used now.

    Arguments:
    folder -- where the app keeps its own models
    theirs -- the models in Ollama, from ollama.models()

    Returns:
    A list of Choice. Those of the app come first.
    """
    own = assistant.models_in(folder) if assistant.has_engine() else []
    out = [
        Choice(
            f"{OWN}:{path.name}",
            assistant.KNOWN[path.name][1],
            assistant.KNOWN[path.name][0],
            QUICK if path.name == assistant.NAME else STEADY,
        )
        for path in own
    ]
    return out + [
        Choice(f"{OLLAMA}:{name}", name, size, _kind(name))
        for name, size in sorted(theirs.items())
    ]
