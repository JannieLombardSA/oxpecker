"""MODEL: adds the app to Claude and ChatGPT, and takes it out again.

Both keep a file with the programs they may start. Only the entry of this app
is added or removed. Everything else in the file stays as it is, and a copy
of the file is made before the first change.
"""

import json
import os
import re
import shutil
import sys
from pathlib import Path

from .link import NAME, write_private
from .system import WINDOWS, link_folder

try:
    import tomllib
except ImportError:  # Python 3.10
    tomllib = None

CLAUDE, CHATGPT = "claude", "chatgpt"
ASSISTANTS = (CLAUDE, CHATGPT)
MISSING, OFF, ON = "missing", "off", "on"  # how an assistant stands
_CLAUDE_FILE = "claude_desktop_config.json"
# Our own table in a TOML file, up to the next table or the end of the file.
# "[mcp_servers.copris]" and "[mcp_servers.copris.env]" are ours.
_OURS = re.compile(
    rf"(?ms)^\[mcp_servers\.{NAME}(?:\.\w+)?\][^\n]*\n(?:(?!^\s*\[).)*"
)


class SetupError(Exception):
    """The file of an assistant cannot be changed safely."""


def command():
    """Return how an assistant starts the connection program.

    Returns:
    A dictionary with "command", "args" and, where needed, "env".
    """
    args = ["--link", str(link_folder())]
    if getattr(sys, "frozen", False):
        program = Path(sys.executable).with_name("CoprisLink.exe")
        return {"command": str(program), "args": args}
    installed = shutil.which("copris")
    if installed and __file__.startswith("/usr/"):
        return {"command": installed, "args": args}
    return {
        "command": sys.executable,
        "args": ["-m", "copris", *args],
        "env": {"PYTHONPATH": str(Path(__file__).parents[2])},
    }


def _claude_folders():
    """Return the folders where Claude may keep its settings.

    On Windows the version from the Microsoft Store has folders of its own.
    """
    if not WINDOWS:
        base = os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config"
        return [Path(base) / "Claude"]
    roaming = Path(os.environ.get("APPDATA", Path.home()))
    local = Path(os.environ.get("LOCALAPPDATA", Path.home()))
    return [
        roaming / "Claude",
        *local.glob("Packages/Claude_*/LocalCache/Roaming/Claude"),
        *local.glob("Claude-Data/claude_*"),
    ]


def files(assistant):
    """Return the files of an assistant that is on this computer.

    Arguments:
    assistant -- CLAUDE or CHATGPT

    Returns:
    A list of paths. It is empty if the assistant was never opened here.
    """
    if assistant == CLAUDE:
        folders = _claude_folders()
        return [f / _CLAUDE_FILE for f in folders if f.is_dir()]
    home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
    return [home / "config.toml"] if home.is_dir() else []


def _read(path):
    """Read a file.

    Arguments:
    path -- the file

    Returns:
    Its text, or an empty text if there is no such file.
    """
    try:
        return path.read_text("utf-8-sig")
    except FileNotFoundError:
        return ""


def _parsed(path):
    """Return the content of a file, or raise SetupError.

    Arguments:
    path -- the file
    """
    text = _read(path)
    if not text.strip():
        return {}
    try:
        if path.suffix == ".json":
            found = json.loads(text)
        elif tomllib:
            found = tomllib.loads(text)
        else:
            servers = {NAME: {}} if _OURS.search(text) else {}
            found = {"mcp_servers": servers}
    except ValueError as e:
        raise SetupError(str(path)) from e
    if not isinstance(found, dict):
        raise SetupError(str(path))
    return found


def _has(path):
    """Return True if the app is in a file.

    Arguments:
    path -- the file
    """
    try:
        found = _parsed(path)
    except SetupError:
        return False
    key = "mcpServers" if path.suffix == ".json" else "mcp_servers"
    return NAME in (found.get(key) or {})


def standing(assistant):
    """Return MISSING, OFF or ON.

    Arguments:
    assistant -- CLAUDE or CHATGPT
    """
    mine = files(assistant)
    if not mine:
        return MISSING
    return ON if all(_has(f) for f in mine) else OFF


def _changed(path, entry):
    """Return the new text of a file.

    Arguments:
    path -- the file
    entry -- from command(), or None to take the app out
    """
    found = _parsed(path)
    if path.suffix == ".json":
        servers = dict(found.get("mcpServers") or {})
        servers.pop(NAME, None)
        if entry:
            servers[NAME] = entry
        return json.dumps(found | {"mcpServers": servers}, indent=2) + "\n"
    text = _OURS.sub("", _read(path)).rstrip()
    if entry:
        # A text or list in JSON is written the same way in TOML.
        lines = [f"[mcp_servers.{NAME}]"]
        lines += [
            f"{key} = {json.dumps(entry[key])}" for key in ("command", "args")
        ]
        if entry.get("env"):
            lines.append(f"\n[mcp_servers.{NAME}.env]")
            lines += [
                f"{k} = {json.dumps(v)}" for k, v in entry["env"].items()
            ]
        text = "\n".join([text, "", *lines]).lstrip()
    if tomllib:
        tomllib.loads(text)  # never write a file that cannot be read
    return f"{text}\n"


def _set(assistant, entry):
    """Add the app to an assistant, or take it out.

    Arguments:
    assistant -- CLAUDE or CHATGPT
    entry -- from command(), or None to take the app out
    """
    new = [(f, _changed(f, entry)) for f in files(assistant)]
    for path, text in new:
        copy = path.with_name(f"{path.name}.before-copris")
        if path.exists() and not copy.exists():
            shutil.copy2(path, copy)
        write_private(path, text)


def add(assistant):
    """Add the app to an assistant.

    Arguments:
    assistant -- CLAUDE or CHATGPT
    """
    _set(assistant, command())


def take_out(assistant):
    """Take the app out of an assistant.

    Arguments:
    assistant -- CLAUDE or CHATGPT
    """
    _set(assistant, None)
