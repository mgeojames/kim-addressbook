// Runs inside the ifa|NX page, only after the user clicks the toolbar button.
// Firefox runs it once in every frame of the tab; only the frame that holds
// the letter editor answers, all others return null.
//
// It reads the first lines of the letter and stops at the postcode line, so
// the medical text further down is never read.
(() => {
  const MAX_LINES = 15;

  // The ifa|NX letter editor (Lexical): an editable area inside .lexical-editor,
  // one <p> element per line of the letter.
  const editor = document.querySelector('.lexical-editor [contenteditable="true"]');
  if (!editor) return null;

  const lines = [];
  for (const paragraph of editor.children) {
    if (lines.length >= MAX_LINES) break;
    // \u00a0 is a non-breaking space; treat it like a normal one.
    lines.push((paragraph.innerText || "").replace(/\u00a0/g, " ").replace(/\s+/g, " ").trim());
  }

  const postcodeIndex = lines.findIndex((line) => /^\d{5}\s+\S/.test(line));
  const block = postcodeIndex >= 0 ? lines.slice(0, postcodeIndex + 1) : lines.slice(0, 8);

  // Placeholders still there: no recipient has been chosen yet.
  if (block.some((line) => line.includes("[ADR."))) return { status: "placeholders" };
  if (postcodeIndex < 0) return { status: "no-address" };

  const [, postcode, town] = lines[postcodeIndex].match(/^(\d{5})\s+(.+)$/);
  const above = lines.slice(0, postcodeIndex).filter(Boolean);
  if (above.length < 2) return { status: "no-address" };

  // Line 1 is the salutation ("Frau", "Herrn", "An die") when there are at
  // least three lines above the postcode. The last line above the postcode is
  // the street; everything between is the name (it may be two lines, e.g. a
  // practice name and a doctor).
  const salutationPattern = /^(herrn?|frau|an|an die|an den|an das|familie|firma)\b/i;
  const hasSalutation = above.length >= 3 && salutationPattern.test(above[0]);
  const nameLines = above.slice(hasSalutation ? 1 : 0, -1);

  return {
    status: "ok",
    salutation: hasSalutation ? above[0] : "",
    name: nameLines.join(" "),
    street: above[above.length - 1],
    postcode,
    town,
  };
})();
