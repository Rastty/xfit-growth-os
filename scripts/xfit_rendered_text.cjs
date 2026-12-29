"use strict";

// WordPress reformats post text when it renders it: it adds whitespace between
// blocks and swaps some characters for typographic ones ("2x40" -> "2×40",
// straight quotes, "--", "..."). Compare text with those changes folded away.
// Every other character, including digits and letters, still has to match.
function contentCharacters(text) {
  return String(text)
    .replace(/\s+/gu, "")
    .replace(/(\d)×(?=\d)/gu, "$1x")
    .replace(/[\u201C\u201D\u201E\u201F\u2033]/gu, '"')
    .replace(/[\u2018\u2019\u201A\u201B\u2032]/gu, "'")
    .replace(/\u2026/gu, "...")
    .replace(/-{2,3}|[\u2013\u2014]/gu, "-");
}

// Returns null when equal, otherwise a short excerpt around the first change,
// so that a failed check says what differs.
function firstDifference(actual, expected) {
  const a = contentCharacters(actual);
  const b = contentCharacters(expected);
  if (a === b) return null;
  let i = 0;
  while (i < a.length && a[i] === b[i]) i++;
  const cut = s => s.slice(Math.max(0, i - 25), i + 35);
  return `live "${cut(a)}" / expected "${cut(b)}"`;
}

module.exports = {contentCharacters, firstDifference};
