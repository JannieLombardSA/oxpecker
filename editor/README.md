# The text editor of Copris

This folder makes the editor on the Write page. It is
[Folio](https://github.com/stella/folio) (`@stll/folio-react`, Apache 2.0),
with a small program around it that talks to Copris.

The result is in `copris/resources/editor` and is part of the repository, so
nobody needs Node.js to install or run Copris. To make it again:

```sh
cd editor
npm ci
npm run build
```

- `src/editor.jsx` opens and saves documents, and passes citations,
  reference lists and the selection to and from Copris.
- `src/editor.css` holds the few rules that Folio does not have.
- `build.mjs` puts everything together, leaves out letter types that are not
  used, and copies the licences.

The versions in `package.json` are exact on purpose: a new version of Folio
has to be tested with real documents first.
