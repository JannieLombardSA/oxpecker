/* The text editor inside Copris.
 *
 * Copris is written in Python and shows this page in a window of its own. The
 * two talk through "bridge": Python calls the functions in window.copris, and
 * this file calls the slots of the bridge. Documents travel as base64 text.
 */

import { snapshotPrintPages } from "@stll/folio-core/layout-painter/printPages";
import {
  DocxEditor,
  insertImageFromFile,
  insertPageBreakInView,
  insertTableInView,
  insertTableOfContentsInView,
  loadFolioMessages,
} from "@stll/folio-react";
import { Component, useCallback, useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import { IntlProvider } from "use-intl";

import "@stll/folio-react/standalone.css";
import { LIST, listOperations } from "./list.js";
import { nameOperations, pattern } from "./names.js";
import "./editor.css";

// The code of a citation begins with this, so other programs leave it alone.
const MARK = "ADDIN COPRIS_ITEM";
const REST = 400; // milliseconds without typing before Copris is told

let bridge = null;
let folio = null; // the open editor, or null
let texts = { key: "", list: [] }; // the citations as Copris wrote them last
let asked = ""; // the citations that Copris is writing now
let counted = false; // whether the citations were asked for in this step
let listed = null; // the reference list as Copris wrote it last
let names = null; // finds the scientific names, or null if that is off

/** Turn bytes into base64 text. */
function pack(buffer) {
  const bytes = new Uint8Array(buffer);
  let text = "";
  for (let i = 0; i < bytes.length; i += 32768) {
    text += String.fromCharCode(...bytes.subarray(i, i + 32768));
  }
  return btoa(text);
}

/** Turn base64 text into bytes. */
function unpack(text) {
  return Uint8Array.from(atob(text), (c) => c.charCodeAt(0)).buffer;
}

/** Return what each citation shows, and ask Copris if that is not known. */
function displayTexts(codes) {
  counted = true;
  const key = JSON.stringify(codes);
  if (key === texts.key) {
    return texts.list;
  }
  if (key !== asked) {
    asked = key;
    bridge.cited(key);
  }
  // Until the answer comes, every citation keeps the text it had.
  const before = new Map(texts.pairs ?? []);
  return codes.map((code) => before.get(code) ?? shown(code));
}

/** Return the text that was stored in the code of a citation. */
function shown(code) {
  try {
    return JSON.parse(code.slice(code.indexOf("{"))).text || "(…)";
  } catch {
    return "(…)";
  }
}

/** Tell Copris that the last citation was taken away. Without any citation
 *  Folio does not ask for their texts, so the list would keep its sources. */
function noneLeft() {
  if (!counted && texts.key && texts.key !== "[]" && asked !== "[]") {
    asked = "[]";
    bridge.cited("[]");
  }
  counted = false;
}

const derived = {
  owns: (code) => code.includes(MARK),
  displayTexts,
  more: (document) => {
    noneLeft();
    return [
      ...(listed ? listOperations(document, listed) : []),
      ...(names ? nameOperations(document, names) : []),
    ];
  },
};

/** Report a fault of the editor instead of showing an empty page. */
class Guard extends Component {
  state = { failed: false };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  componentDidCatch(error) {
    bridge.failed(String(error?.stack ?? error));
  }

  render() {
    return this.state.failed ? null : this.props.children;
  }
}

/** Show one document. */
function Editor({ file, author, zoom }) {
  const ref = useRef(null);
  const timer = useRef(0);
  const moved = useRef(0);
  const shown = useRef(false);

  useEffect(() => {
    folio = ref.current;
    return () => {
      folio = null;
      clearTimeout(timer.current);
    };
  }, []);

  const changed = useCallback(() => {
    clearTimeout(timer.current);
    timer.current = setTimeout(() => {
      window.coprisRewrite?.(); // undo can bring a citation back
      bridge.touched();
    }, REST);
  }, []);
  const selected = useCallback(() => {
    clearTimeout(moved.current);
    moved.current = setTimeout(() => {
      bridge.selected(folio?.getSelectionText() ?? "");
    }, REST);
  }, []);
  const view = () => ref.current?.getEditorRef()?.getView?.();

  return (
    <DocxEditor
      ref={ref}
      accessibleName="Document"
      documentBuffer={file}
      author={author}
      derivedFields={derived}
      initialZoom={zoom}
      rulerUnit="cm"
      outlineDepth={3}
      showPrintButton={false}
      keyboardShortcuts="document"
      hostShortcuts={["print"]}
      onChange={changed}
      onSelectionChange={selected}
      onPagesChange={(p) => {
        if (!shown.current && view()) {
          toText(view());
        }
        shown.current = true;
        bridge.pages(p.current, p.total);
      }}
      onError={(error) => {
        // Once a document is shown, Folio tells the person itself what an
        // edit could not do. Here only a document that can't open matters.
        console.warn(error);
        if (!shown.current) {
          bridge.failed(String(error?.message ?? error));
        }
      }}
      onInsertTable={(rows, columns) => insertTableInView(view(), rows, columns)}
      onInsertPageBreak={() => insertPageBreakInView(view())}
      onInsertImage={() => pickImage(view())}
      onExternalLink={(link) => {
        bridge.follow(link.href);
        return "handled";
      }}
    />
  );
}

/** Let the person choose a picture. Copris shows the window for it. */
function pickImage(view) {
  const input = document.createElement("input");
  input.type = "file";
  input.accept = "image/png,image/jpeg,image/gif";
  input.onchange = () => {
    if (input.files.length) {
      insertImageFromFile(view, input.files[0], () => bridge.touched());
    }
  };
  input.click();
}

/** Return the last letters before the cursor. */
function before(view) {
  const { $from } = view.state.selection;
  const start = Math.max(0, $from.parentOffset - 2);
  return $from.parent.textBetween(start, $from.parentOffset, "", "x");
}

/** Return true if the cursor is in the reference list. */
function inList(view) {
  const { $from } = view.state.selection;
  for (let depth = $from.depth; depth > 0; depth -= 1) {
    if (JSON.stringify($from.node(depth).attrs).includes(LIST)) {
      return true;
    }
  }
  return false;
}

/** Return the name of the style of a paragraph, such as "Title". */
function styleOf(paragraph) {
  return paragraph.attrs?.styleId ?? "";
}

/** Put the cursor where the text begins, and not in front of the title. */
function toText(view) {
  const { doc, selection, tr } = view.state;
  if (selection.from > 2) {
    return; // the person has clicked somewhere already
  }
  let place = -1;
  doc.descendants((node, at, parent) => {
    if (place < 0 && node.isTextblock && parent === doc) {
      if (!/^(title|subtitle|heading)/i.test(styleOf(node))) {
        place = at + 1;
      }
    }
    return place < 0;
  });
  if (place > 0) {
    const near = selection.constructor.near(doc.resolve(place));
    view.dispatch(tr.setSelection(near).setMeta("addToHistory", false));
  }
}

/** Hold the document that is open. */
function App({ messages }) {
  const [open, setOpen] = useState(null);
  useEffect(() => {
    window.copris.show = setOpen;
    bridge.ready();
  }, []);
  return (
    <IntlProvider locale="en-GB" timeZone="Africa/Johannesburg" messages={messages}>
      {open && (
        <Guard key={open.number}>
          <Editor file={open.file} author={open.author} zoom={open.zoom} />
        </Guard>
      )}
    </IntlProvider>
  );
}

/** What Copris can ask of the editor. */
window.copris = {
  number: 0,

  /** Open a document. */
  open(data, author, zoom) {
    texts = { key: "", list: [] };
    asked = "";
    listed = null;
    names = null;
    this.number += 1;
    this.show({ file: unpack(data), author, zoom, number: this.number });
  },

  /** Close the document and free its memory. */
  close() {
    this.show(null);
  },

  /** Give the document to Copris. The ticket comes back with it. */
  async save(ticket) {
    try {
      const data = folio && (await folio.save());
      bridge.saved(ticket, data ? pack(data) : "");
    } catch (error) {
      bridge.failed(String(error?.message ?? error));
      bridge.saved(ticket, "");
    }
  },

  /** Say whether something was typed since the last save. */
  hasChanges() {
    return Boolean(folio?.hasPendingChanges());
  },

  /** Put a citation where the cursor is. */
  cite(code, text) {
    const view = folio?.getEditorRef()?.getView?.();
    if (!view || inList(view)) {
      return false; // the list is written by Copris, so it would be lost
    }
    if (styleOf(view.state.selection.$from.parent) === "Title") {
      return "title"; // hardly ever meant, and easily done by accident
    }
    if (/[^\s([\u2014-]$/.test(before(view))) {
      this.type(" "); // a citation never sticks to the word before it
    }
    const done = folio?.insertField({ instruction: code, displayText: text });
    folio?.focus();
    return Boolean(done);
  },

  /** Take the citations and the reference list that Copris wrote. */
  write(key, list, references) {
    const codes = JSON.parse(key);
    texts = { key, list, pairs: codes.map((code, i) => [code, list[i]]) };
    asked = "";
    listed = references;
    folio?.getEditorRef()?.getView?.(); // it is made when it is first asked
    window.coprisRewrite?.();
  },

  /** Write these scientific names in italics from now on. */
  names(list) {
    names = pattern(list);
    if (names) {
      folio?.getEditorRef()?.getView?.();
      window.coprisRewrite?.();
    }
  },

  /** Say whether the document has a place for the reference list. */
  hasList() {
    return Boolean(folio?.getContentControls({ tag: LIST }).length);
  },

  /** Put a table of contents where the cursor is. */
  contents(title) {
    const view = folio?.getEditorRef()?.getView?.();
    if (view) {
      insertTableOfContentsInView(view, { title });
    }
  },

  /** Work out page numbers and the table of contents again. */
  async refresh() {
    await folio?.updateFields();
  },

  /** Put plain text where the cursor is. */
  type(text) {
    const view = folio?.getEditorRef()?.getView?.();
    if (!view || inList(view)) {
      return false;
    }
    view.focus();
    return view.pasteText(text);
  },

  /** Make the pages ready to be printed. */
  prepare() {
    const pages = document.querySelector(".paged-editor__pages");
    const layout = folio?.getEditorRef()?.getLayout?.();
    const made = pages && layout && snapshotPrintPages(pages, layout.pages);
    if (!made) {
      return false;
    }
    this.finish();
    const sheets = document.createElement("div");
    sheets.id = "sheets";
    sheets.className = "folio-root";
    const style = document.createElement("style");
    style.textContent = made.css;
    sheets.append(style, made.pages);
    document.body.append(sheets);
    return true;
  },

  /** Take the printed pages away again. */
  finish() {
    document.getElementById("sheets")?.remove();
  },

  /** Use the colours of Copris for everything around the paper. */
  look(colours) {
    const rules = Object.entries(colours).map(([k, v]) => `${k}: ${v};`);
    let style = document.getElementById("look");
    if (!style) {
      style = document.createElement("style");
      style.id = "look";
      document.head.append(style);
    }
    // Folio gives its own part of the page colours, so it is named here too.
    style.textContent = `:root, :root .folio-root { ${rules.join(" ")} }`;
  },
};

new QWebChannel(qt.webChannelTransport, async (channel) => {
  bridge = channel.objects.bridge;
  const messages = await loadFolioMessages("en");
  createRoot(document.getElementById("editor")).render(
    <App messages={messages} />,
  );
});
