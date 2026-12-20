import assert from "node:assert/strict";
import { test } from "node:test";

import { splitByRanges } from "./highlight.ts";

test("offsets are code points, characters outside the BMP do not shift ranges", () => {
  const text = "😀 документами и 🚀 документ";
  const segments = splitByRanges(text, [[2, 13], [18, 26]]);
  assert.deepEqual(segments.filter((s) => s.marked).map((s) => s.text), ["документами", "документ"]);
  assert.equal(segments.map((s) => s.text).join(""), text);
});

test("markup in the text stays plain text", () => {
  const segments = splitByRanges("<b>поиск</b>", [[3, 8]]);
  assert.deepEqual(segments, [
    { text: "<b>", marked: false },
    { text: "поиск", marked: true },
    { text: "</b>", marked: false },
  ]);
});

test("invalid and overlapping ranges are ignored", () => {
  const segments = splitByRanges("abcdef", [[4, 2], [0, 3], [1, 2], [5, 99]]);
  assert.deepEqual(segments, [
    { text: "abc", marked: true },
    { text: "def", marked: false },
  ]);
});
