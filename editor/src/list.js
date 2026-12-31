/* Keeps the reference list in the document the same as the citations. */

import { DOCUMENT_OP_TYPES, OP_STORIES } from "@stll/docx-core/ops";

// The tag of the part of the document that holds the reference list.
export const LIST = "COPRIS_REFERENCES";

/** Find the marked part, also inside another part. */
function find(blocks) {
  for (const block of blocks) {
    if (block.type !== "blockSdt") {
      continue;
    }
    const found = block.properties.tag === LIST ? block : find(block.content);
    if (found) {
      return found;
    }
  }
  return null;
}

/** Return what a paragraph looks like, to compare it with another. */
function face(paragraph) {
  const parts = [];
  for (const run of paragraph.content ?? []) {
    const look = run.formatting ?? {};
    const sign = [look.italic, look.bold, look.vertAlign].join();
    const text = (run.content ?? []).map((c) => c.text ?? "").join("");
    const last = parts.at(-1);
    if (last?.sign === sign) {
      last.text += text;
    } else {
      parts.push({ sign, text });
    }
  }
  return JSON.stringify(parts);
}

/** Collect the ids of all paragraphs, to make new ones that differ. */
function ids(blocks, found = new Set()) {
  for (const block of blocks) {
    if (block.paraId) {
      found.add(block.paraId);
    }
    for (const inside of [block.content, block.rows, block.cells]) {
      if (Array.isArray(inside)) {
        ids(inside, found);
      }
    }
  }
  return found;
}

/** Make an id that is not in use yet. */
function fresh(taken) {
  for (;;) {
    // Word allows numbers below 0x80000000, written with eight signs.
    const number = 1 + Math.floor(Math.random() * 0x7ffffffe);
    const id = number.toString(16).toUpperCase().padStart(8, "0");
    if (!taken.has(id)) {
      taken.add(id);
      return id;
    }
  }
}

/**
 * Return the changes that make the list in the document the wanted one.
 *
 * document: the document as Folio holds it.
 * wanted: the paragraphs of the list, as Copris wrote them.
 */
export function listOperations(document, wanted) {
  const body = document.package.document.content;
  const part = find(body);
  const first = part?.content.find((block) => block.type === "paragraph");
  if (!first) {
    return [];
  }
  const now = part.content.map(face);
  if (JSON.stringify(now) === JSON.stringify(wanted.map(face))) {
    return [];
  }
  const taken = ids(body);
  // A line that did not change keeps its id, and so its comments.
  const free = new Map(part.content.map((p, i) => [now[i], p.paraId]));
  const blocks = wanted.map((paragraph) => {
    const same = free.get(face(paragraph));
    free.delete(face(paragraph));
    return { ...paragraph, paraId: same ?? fresh(taken) };
  });
  return [
    {
      type: DOCUMENT_OP_TYPES.SET_CONTAINER_BLOCKS,
      story: OP_STORIES.MAIN,
      blockId: first.paraId,
      expected: part.content,
      blocks: blocks.some((b) => b.paraId === first.paraId)
        ? blocks
        : [{ ...blocks[0], paraId: first.paraId }, ...blocks.slice(1)],
    },
  ];
}
