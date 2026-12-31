/* Puts the editor together and writes it to copris/resources/editor. */

import { build } from "esbuild";
import {
  cpSync,
  mkdirSync,
  readdirSync,
  readFileSync,
  rmSync,
  writeFileSync,
} from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const HERE = dirname(fileURLToPath(import.meta.url));
const OUT = join(HERE, "../copris/resources/editor");
const STLL = join(HERE, "node_modules/@stll");

/* Small changes to Folio, each checked: if the text is no longer there,
 * the build stops instead of leaving the change out. */
const CHANGES = [
  {
    file: /folio-core[\\/]dist[\\/]controller[\\/]hiddenEditorManager\.js$/,
    // Lets Copris write the citations again without an edit by the person.
    from: "  const insertField = (field, target) => {",
    to: "  globalThis.coprisRewrite = deriveFields;\n  const insertField = (field, target) => {",
  },
  {
    file: /folio-core[\\/]dist[\\/]controller[\\/]hiddenEditorManager\.js$/,
    // Lets Copris change more than the citations in the same step: the
    // reference list, for example. Before the first edit there is no step to
    // join, so the change becomes a step of its own.
    from: "    const prepared = session.prepareDerivedUpdate(view.state, derivedFieldOps(readModel(session.document), derived));",
    to: `    const now = readModel(session.document);
    const ops = [...derivedFieldOps(now, derived), ...derived.more(now)];
    if (ops.length === 0)
      return;
    const prepared = session.applied.length > 0
      ? session.prepareDerivedUpdate(view.state, ops)
      : session.prepareOperations(view.state, ops);`,
  },
  {
    file: /folio-core[\\/]dist[\\/]layout-bridge[\\/]convert[\\/]paragraphRuns\.js$/,
    // Folio never breaks the result of a field over two lines, so a long
    // citation ran off the page. Its previews of templates are texts that
    // take one place in the document and do break. A citation is such a text.
    from: '      const run = {\n        kind: "field",',
    to: `      if (attrs.instruction.includes("ADDIN COPRIS_ITEM")) {
        runs.push({
          kind: "text",
          text: attrs.displayText ?? "",
          pmStart: childPos,
          pmEnd: childPos + child.nodeSize,
          templatePreview: "clean",
          ...fieldFormatting
        });
        return;
      }
      const run = {
        kind: "field",`,
  },
];

const changes = {
  name: "changes",
  setup(b) {
    b.onLoad({ filter: /folio-core[\\/].*\.js$/ }, ({ path }) => {
      const mine = CHANGES.filter(({ file }) => file.test(path));
      if (!mine.length) {
        return undefined;
      }
      let text = readFileSync(path, "utf8");
      for (const { from, to } of mine) {
        if (text.split(from).length !== 2) {
          throw new Error(`Folio has changed: ${path}`);
        }
        text = text.replace(from, () => to);
      }
      return { contents: text, loader: "js" };
    });
  },
};

/* Letters of scripts that are not used here stay out, and so do the older
 * .woff files: the engine reads .woff2. A document with such letters uses the
 * letter types of the computer. */
const fonts = {
  name: "fonts",
  setup(b) {
    b.onLoad({ filter: /folio-fonts[\\/].*\.css$/ }, ({ path }) => {
      const text = readFileSync(path, "utf8");
      const kept = text.replace(/@font-face\s*\{[^}]*\}/g, (face) =>
        /arabic|hebrew|vietnamese|cyrillic/i.test(face)
          ? ""
          : face.replace(/,\s*url\([^)]*\.woff\)\s*format\([^)]*\)/g, ""),
      );
      return { contents: kept, loader: "css" };
    });
  },
};

rmSync(OUT, { recursive: true, force: true });
mkdirSync(OUT, { recursive: true });
const done = await build({
  entryPoints: [join(HERE, "src/editor.jsx")],
  outdir: OUT,
  bundle: true,
  minify: true,
  splitting: true,
  format: "esm",
  target: "chrome112",
  jsx: "automatic",
  define: { "process.env.NODE_ENV": '"production"' },
  loader: { ".woff": "empty", ".woff2": "file", ".ttf": "file", ".wasm": "file" },
  assetNames: "files/[name]-[hash]",
  chunkNames: "parts/[hash]",
  plugins: [changes, fonts],
  legalComments: "none",
  metafile: true,
  logLevel: "warning",
});
cpSync(join(HERE, "src/index.html"), join(OUT, "index.html"));
cpSync(join(STLL, "folio-react/LICENSE"), join(OUT, "LICENSE.txt"));

/* Everybody whose work is in the result is named, with the licence. */
const CHANGED = `This editor is Folio (https://github.com/stella/folio), CHANGED for Copris.
The changes were made in December 2026 and are in the folder "editor" of the
source code of Copris, in build.mjs: Copris can write citations, reference
lists and italics in the same step as an edit; long citations break over two
lines; letter types that are not used were left out. The files around it (src/editor.jsx, list.js, names.js and
editor.css) belong to Copris. Folio is not responsible for this version.

`;
writeFileSync(
  join(OUT, "NOTICE.txt"),
  CHANGED + readFileSync(join(STLL, "folio-react/NOTICE.md"), "utf8"),
);
/* These say their licence in package.json, but have no file with its text. */
const STELLA = "By the makers of stella, https://github.com/stella/stella. The text of the licence is in LICENSE.txt.";
const NO_FILE = {
  "@stll/conditions": STELLA,
  "@stll/template-conditions": STELLA,
  "@schummar/icu-type-parser":
    "Copyright Marco Schumacher, https://github.com/schummar/schummar-translate. MIT License: the text is the same as that of React in this file, with his name.",
};
const inside = new Set();
for (const path of Object.keys(done.metafile.inputs)) {
  const found = [...path.matchAll(/node_modules\/((?:@[^/]+\/)?[^/]+)/g)].pop();
  if (found) {
    inside.add(path.slice(0, found.index + found[0].length));
  }
}
const line = "=".repeat(72);
const parts = [...inside].sort().map((path) => {
  const folder = join(HERE, path);
  const about = JSON.parse(readFileSync(join(folder, "package.json"), "utf8"));
  const files = readdirSync(folder, { withFileTypes: true })
    .filter((f) => f.isFile() && /^(licen[cs]e|copying)/i.test(f.name))
    .map((f) => f.name);
  const known = NO_FILE[about.name];
  if (!files.length && !known) {
    throw new Error(`${about.name} has no licence file: look it up first`);
  }
  const text = !files.length ? known : files.map((n) => readFileSync(join(folder, n), "utf8")).join("\n");
  return `${line}\n${about.name} ${about.version} (${about.license})\n${line}\n\n${text}`;
});
writeFileSync(join(OUT, "LICENSES.txt"), parts.join("\n\n"));
const letters = join(STLL, "folio-fonts/licenses");
const fontTexts = readdirSync(letters)
  .filter((n) => n.endsWith(".txt"))
  .map((n) => `${line}\n${n.slice(0, -4)}\n${line}\n\n${readFileSync(join(letters, n), "utf8")}`);
writeFileSync(
  join(OUT, "FONTS.txt"),
  [readFileSync(join(STLL, "folio-fonts/THIRD_PARTY_NOTICES.md"), "utf8"), ...fontTexts].join("\n\n"),
);
const size = Object.values(done.metafile.outputs).reduce((n, o) => n + o.bytes, 0);
console.log(`${(size / 1e6).toFixed(1)} MB`);
