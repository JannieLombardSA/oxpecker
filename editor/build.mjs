/* Puts the editor together and writes it to copris/resources/editor. */

import { build } from "esbuild";
import { cpSync, mkdirSync, readFileSync, rmSync } from "node:fs";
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
cpSync(join(STLL, "folio-react/NOTICE.md"), join(OUT, "NOTICE.txt"));
cpSync(join(STLL, "folio-fonts/THIRD_PARTY_NOTICES.md"), join(OUT, "FONTS.txt"));
const size = Object.values(done.metafile.outputs).reduce((n, o) => n + o.bytes, 0);
console.log(`${(size / 1e6).toFixed(1)} MB`);
