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

function writeDocument(style, english, american, sources, clusters) {
    // The order of the sources is that of the text: numbered styles need it.
    var items = {}, order = [];
    JSON.parse(sources).forEach(function (i) {
        items[i.id] = i;
        order.push(i.id);
    });
    var sys = {
        retrieveLocale: function (l) {
            return l === "en-US" ? american : english;
        },
        retrieveItem: function (id) { return items[id]; }
    };
    var maker = new CSL.Engine(sys, style, "en-GB", true);
    maker.updateItems(order);
    var cited = JSON.parse(clusters).map(function (c) {
        return maker.makeCitationCluster(c);
    });
    var list = order.length ? maker.makeBibliography() : null;
    return JSON.stringify({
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

    def _run(self, name, style, items, asked):
        """Run one of the functions in _BRIDGE.

        Arguments:
        name -- the function
        style -- the name of the style
        items -- the sources as CSL-JSON
        asked -- the citations to write

        Returns:
        Its answer. Raises ValueError if the style can't be used.
        """
        if not self.engine:
            self._load()
        texts = [
            references.style_text(style),
            (references.LOCALES / "locales-en-GB.xml").read_text("utf-8"),
            (references.LOCALES / "locales-en-US.xml").read_text("utf-8"),
            json.dumps(items),
            json.dumps(asked),
        ]
        maker = self.engine.globalObject().property(name)
        got = maker.call([self.engine.toScriptValue(t) for t in texts])
        if got.isError():
            raise ValueError(got.toString())
        got = json.loads(got.toString())
        return got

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
        items = [{**facts, "id": key} for key, facts in sources.items()]
        asked = [
            {"id": key, **({"locator": str(p), "label": "page"} if p else {})}
            for key, p in wanted
        ]
        got = self._run("writeReferences", style, items, asked)
        return list(zip(got["ids"], got["list"])), got["cited"]

    def write_document(self, style, sources, clusters):
        """Write the citations and the reference list of a document.

        Arguments:
        style -- the name of the style
        sources -- key -> CSL-JSON, in the order in which they are cited
        clusters -- a list of citations; each is a list of (key, page,
            True to leave the author out)

        Returns:
        (list, citations), both as HTML texts. Raises ValueError if the
        style can't be used.
        """
        asked = [
            [
                {
                    "id": key,
                    **({"locator": page, "label": "page"} if page else {}),
                    **({"suppress-author": True} if without else {}),
                }
                for key, page, without in cluster
            ]
            for cluster in clusters
        ]
        items = [{**facts, "id": key} for key, facts in sources.items()]
        got = self._run("writeDocument", style, items, asked)
        return got["list"], got["cited"]
