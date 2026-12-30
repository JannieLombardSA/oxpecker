"""VIEW-MODEL: writes references in the style the person chose.

It runs citeproc-js by Frank Bennett, the program that Zotero uses too, in
the JavaScript engine of Qt. See data/citeproc/LICENSE.txt.
"""

import json
from pathlib import Path

from PyQt6.QtQml import QJSEngine

from ..model import references

_PROGRAM = Path(__file__).resolve().parent.parent / "data/citeproc/citeproc.js"
# Gives the language files, the sources and the results to and from Qt.
_BRIDGE = """
function writeReferences(style, english, american, sources, wanted) {
    var items = {};
    JSON.parse(sources).forEach(function (i) { items[i.id] = i; });
    var sys = {
        retrieveLocale: function (l) {
            return l === "en-US" ? american : english;
        },
        retrieveItem: function (id) { return items[id]; }
    };
    var maker = new CSL.Engine(sys, style, "en-GB", true);
    maker.updateItems(Object.keys(items));
    var cited = JSON.parse(wanted).map(function (w) {
        return maker.makeCitationCluster([w]);
    });
    var list = maker.makeBibliography();
    return JSON.stringify({
        ids: list ? list[0].entry_ids.map(function (e) { return e[0]; }) : [],
        list: list ? list[1] : [],
        cited: cited
    });
}
"""


class Citations:
    """Formats sources. The program is loaded when it is first needed."""

    def __init__(self):
        """Start without the program."""
        self.engine = None

    def _load(self):
        """Load the program."""
        self.engine = QJSEngine()
        code = _PROGRAM.read_text("utf-8")
        self.engine.evaluate("var exports = {}, module = {exports: exports};")
        self.engine.evaluate(code, "citeproc.js")
        self.engine.evaluate(
            'if (typeof CSL === "undefined") { var CSL = module.exports; }'
        )
        self.engine.evaluate(_BRIDGE, "bridge")

    def write(self, style, sources, wanted=()):
        """Write references and citations.

        Arguments:
        style -- the name of the style
        sources -- key -> CSL-JSON
        wanted -- (key, page) pairs to make a citation in the text for

        Returns:
        (list, citations): (key, HTML) pairs in the order of the style, and
        one HTML text for each pair in wanted. Raises ValueError if the
        style can't be used.
        """
        if not self.engine:
            self._load()
        items = [{**facts, "id": key} for key, facts in sources.items()]
        asked = [
            {"id": key, **({"locator": str(p), "label": "page"} if p else {})}
            for key, p in wanted
        ]
        texts = [
            references.style_text(style),
            (references.LOCALES / "locales-en-GB.xml").read_text("utf-8"),
            (references.LOCALES / "locales-en-US.xml").read_text("utf-8"),
            json.dumps(items),
            json.dumps(asked),
        ]
        maker = self.engine.globalObject().property("writeReferences")
        got = maker.call([self.engine.toScriptValue(t) for t in texts])
        if got.isError():
            raise ValueError(got.toString())
        got = json.loads(got.toString())
        return list(zip(got["ids"], got["list"])), got["cited"]
