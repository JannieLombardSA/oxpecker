/* Writes the scientific names of species in italics. */

import {
  DOCUMENT_OP_TYPES,
  OP_STORIES,
  paragraphLength,
  paragraphLogicalText,
  paragraphsThroughTextBoxes,
} from "@stll/docx-core/ops";

/** Collect the stretches of text that are not italic yet. */
function upright(content, start, found) {
  let at = start;
  for (const item of content) {
    const size = paragraphLength({ type: "paragraph", content: [item] });
    if (item.type === "run") {
      if (!item.formatting?.italic) {
        found.push([at, at + size]);
      }
    } else if (Array.isArray(item.content) && !/Field$/.test(item.type)) {
      upright(item.content, at, found);
    }
    at += size;
  }
}

/** Return the expression that finds the names, the longest ones first. */
export function pattern(names) {
  const safe = [...names]
    .sort((a, b) => b.length - a.length)
    .map((n) => n.replace(/ spp?\.$/, "").replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
  return safe.length ? new RegExp(`(?<!\\w)(?:${safe.join("|")})(?!\\w)`, "g") : null;
}

/** Return true if a paragraph is a heading or the title, with a look of its own. */
function isList(paragraph) {
  return paragraph.formatting?.styleId === "Bibliography";
}

/**
 * Return the changes that make the names italic.
 *
 * document: the document as Folio holds it.
 * names: the expression from pattern().
 */
export function nameOperations(document, names) {
  const operations = [];
  for (const { paragraph } of paragraphsThroughTextBoxes(document, OP_STORIES.MAIN)) {
    if (isList(paragraph)) {
      continue; // the reference list is written by Copris
    }
    const text = paragraphLogicalText(paragraph);
    const matches = [...text.matchAll(names)];
    if (!matches.length) {
      continue;
    }
    const plain = [];
    upright(paragraph.content, 0, plain);
    for (const match of matches) {
      const from = match.index;
      const to = from + match[0].length;
      if (plain.some(([a, b]) => a < to && b > from)) {
        const place = (offset) => ({
          story: OP_STORIES.MAIN,
          blockId: paragraph.paraId,
          offset,
        });
        operations.push({
          type: DOCUMENT_OP_TYPES.SET_RUN_PROPS,
          from: place(from),
          to: place(to),
          patch: { italic: true },
        });
      }
    }
  }
  return operations;
}
