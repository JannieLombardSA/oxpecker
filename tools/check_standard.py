"""Checks that the code follows the coding standard. Run by the tests.

It looks for what a person can overlook: a missing description, an argument
that is not explained, a pattern without a comment, words or styles written
in the code instead of in their file, and words that are used but missing.
"""

import ast
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APP = ROOT / "oxpecker"
LONGEST_LINE = 79  # PEP 8


def own_parts(node):
    """Give the parts of a function without those of functions inside it.

    Arguments:
    node -- the function

    Returns:
    A generator of syntax parts.
    """
    for part in ast.iter_child_nodes(node):
        if not isinstance(part, (ast.FunctionDef, ast.Lambda)):
            yield part
            yield from own_parts(part)


def described(node, where, inside):
    """Check the description of one function.

    Arguments:
    node -- the function
    where -- the file and name, for the message
    inside -- True for a method, whose first argument is not explained

    Returns:
    A list of problems.
    """
    text = ast.get_docstring(node) or ""
    if not text:
        return [f"{where}: no description"]
    problems = []
    names = [a.arg for a in node.args.args + node.args.kwonlyargs]
    names += [a.arg for a in (node.args.vararg, node.args.kwarg) if a]
    if inside and names and names[0] == "self":
        names = names[1:]
    # "*_" takes what Qt sends along and nobody needs
    names = [n for n in names if n != "_"]
    for name in names:
        # "low, high -- the smallest ..." explains both names
        if not re.search(rf"(?m)^\s*[\w, ]*\b{name}\b[\w, ]*\s--", text):
            problems.append(f"{where}: argument {name} is not explained")
    gives = any(
        isinstance(n, (ast.Return, ast.Yield)) and n.value is not None
        for n in own_parts(node)
    )
    # Matches "Returns:", "Return the ...", "yields them" and "A generator"
    if gives and not re.search(r"(?i)\breturns?\b|\byield|as in ", text):
        problems.append(f"{where}: does not say what it returns")
    return problems


def patterns(source, where):
    """Check that regular expressions have a comment.

    Arguments:
    source -- the text of the file
    where -- the name of the file

    Returns:
    A list of problems.
    """
    lines, problems = source.splitlines(), []
    # "re.sub(r" or "re.compile(" opens a pattern in the code
    use = re.compile(r"\bre\.(sub|split|match|search|fullmatch|compile)\(")
    for i, line in enumerate(lines):
        if not use.search(line):
            continue
        # A comment on the line, or within the six lines before it
        near = "\n".join(lines[max(0, i - 6) : i + 1])
        after = "\n".join(lines[i : i + 4])
        if "#" not in near and "#" not in after:
            problems.append(f"{where}:{i + 1}: pattern without a comment")
    return problems


def words(source, where, known):
    """Check that every key of the language file that is used exists.

    Arguments:
    source -- the text of the file
    where -- the name of the file
    known -- the content of the language file

    Returns:
    A list of problems.
    """
    problems = []
    # say( "find.title" ), count( "find.looked_at", 3 )
    for key in re.findall(r"\b(?:say|count|raw)\(\s*\"([\w.]+)\"", source):
        if key.endswith("."):
            continue  # the rest of the key is added while running
        place = known
        for part in key.split("."):
            place = place.get(part) if isinstance(place, dict) else None
        if place is None:
            problems.append(f"{where}: no words for {key}")
    return problems


def unexplained(known, terms):
    """Check that no hard word is shown without a question mark.

    Arguments:
    known -- the content of the language file
    terms -- the content of the file with terms

    Returns:
    A list of problems.
    """
    problems = []

    def look(key, value):
        """Look at one entry and everything in it.

        Arguments:
        key -- its path
        value -- a text, list or group
        """
        if isinstance(value, dict):
            for name, one in value.items():
                look(f"{key}.{name}", one)
        elif isinstance(value, list):
            for one in value:
                look(key, one)
        elif isinstance(value, str):
            # "[[kappa|Cohen's kappa]]" has its question mark
            bare = re.sub(r"\[\[.*?\]\]", "", value)
            for name in re.findall(r"\[\[(\w+)", value):
                if name not in terms:
                    problems.append(f"{key}: no term {name}")
            for term in terms.values():
                for word in term["words"]:
                    # Not "{kappa}" and not "*.ris", which are no words
                    hard = rf"(?i)(?<![.{{\w]){re.escape(word)}(?!\w)"
                    if re.search(hard, bare):
                        problems.append(f"{key}: {word} is not explained")

    # The report is read on paper, and a prompt only by the model.
    for name, group in known.items():
        if name not in ("methods", "report", "prompt"):
            look(name, group)
    return problems


def styles(source, where):
    """Check that pages do not style themselves.

    Arguments:
    source -- the text of the file
    where -- the name of the file

    Returns:
    A list of problems.
    """
    allowed = {"theme.py", "reader.py"}  # reader: the person sets the look
    if "view" not in where or Path(where).name in allowed:
        return []
    # "#2c6a4d" is a colour
    found = re.findall(r"setStyleSheet|#[0-9a-fA-F]{6}\b", source)
    return [f"{where}: style in the code ({f})" for f in found]


def layers(tree, source, where):
    """Check that every layer only knows the one below it (MVVM).

    A view shows what its view-model gives it. It never asks the model or
    the database itself. The one thing it takes from the model is the file
    with all words. A view-model knows no windows, and a model no Qt at all.

    Arguments:
    tree -- the syntax of the file
    source -- the text of the file
    where -- the name of the file

    Returns:
    A list of problems.
    """
    layer = Path(where).parts[1] if len(Path(where).parts) > 2 else ""
    names = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names += [a.name for a in node.names]
        if isinstance(node, ast.ImportFrom):
            # "from ..model import x" and "from ..model.x import y"
            start = node.module or ""
            names += [f"{start}.{a.name}" for a in node.names]
    wrong = {
        "view": r"^model\b(?!\.words)|^sqlite3",
        "viewmodel": r"^view\b|^PyQt6\.Qt(?!Core|Qml)",
        "model": r"^view|^PyQt6",
    }.get(layer)
    # An import that a layer may not have
    bad = [n for n in names if wrong and re.search(wrong, n)]
    problems = [f"{where}: {layer} may not use {n}" for n in bad]
    # "app.store" and "vm.store" are the database
    if layer == "view" and re.search(r"\.store\b", source):
        problems.append(f"{where}: view may not use the database")
    return problems


def check_file(path, known):
    """Run every check on one file.

    Arguments:
    path -- the file
    known -- the content of the language file

    Returns:
    A list of problems.
    """
    source = path.read_text("utf-8")
    where = str(path.relative_to(ROOT))
    tree = ast.parse(source)
    problems = [] if ast.get_docstring(tree) else [f"{where}: no description"]
    for i, line in enumerate(source.splitlines(), 1):
        if len(line) > LONGEST_LINE:
            problems.append(f"{where}:{i}: line is too long")
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef) and not ast.get_docstring(node):
            problems.append(f"{where}: class {node.name} not described")
        if isinstance(node, ast.FunctionDef):
            name = f"{where}: {node.name}"
            problems += described(node, name, True)
    problems += layers(tree, source, where)
    problems += patterns(source, where)
    problems += words(source, where, known)
    return problems + styles(source, where)


def run():
    """Check the whole app.

    Returns:
    A list of problems, empty if everything is in order.
    """
    known = json.loads((APP / "lang" / "en-GB.json").read_text("utf-8"))
    terms = json.loads((APP / "lang" / "terms.en-GB.json").read_text("utf-8"))
    problems = unexplained(known, terms["terms"])
    for folder in (APP, ROOT / "tools"):
        for path in sorted(folder.rglob("*.py")):
            if path.read_text("utf-8").strip():
                problems += check_file(path, known)
    return problems


if __name__ == "__main__":
    found = run()
    print("\n".join(found) or "Everything follows the standard.")
    sys.exit(bool(found))
