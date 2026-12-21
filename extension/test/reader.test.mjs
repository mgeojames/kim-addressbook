// Runs reader.js against small fake letters, without a browser.
//   node extension/test/reader.test.mjs
//
// A real browser is not needed for this: the test builds the few DOM pieces
// reader.js uses (querySelector, children, innerText) from plain objects.

import { readFileSync } from "node:fs";
import assert from "node:assert/strict";

const readerCode = readFileSync(new URL("../reader.js", import.meta.url), "utf8");

function fakeDocument(lines) {
  const editor = lines === null ? null : { children: lines.map((text) => ({ innerText: text })) };
  return { querySelector: (sel) => (sel.includes("lexical-editor") ? editor : null) };
}

function runReader(lines) {
  // reader.js is one expression (after its comment lines); evaluate it with
  // our fake "document". The brackets keep "return" and the expression
  // together across the comment lines.
  return new Function("document", `return (\n${readerCode.trim().replace(/;$/, "")}\n)`)(fakeDocument(lines));
}

const tests = {
  "letter layout as in ifa|NX (made-up recipient)": () => {
    const result = runReader(["Frau", "Erika Mustermann", "Lindenstr. 12", "", "48488\u00a0Emsbüren", "", "medical text"]);
    assert.deepEqual(result, {
      status: "ok", salutation: "Frau", name: "Erika Mustermann",
      street: "Lindenstr. 12", postcode: "48488", town: "Emsbüren",
    });
  },
  "never returns text below the address": () => {
    const result = runReader(["Frau", "A B", "C-Str. 1", "", "12345 Ort", "", "SECRET diagnosis"]);
    assert.ok(!JSON.stringify(result).includes("SECRET"));
  },
  "unfilled template asks for a recipient": () => {
    const result = runReader(["[ADR.ANREDE_N]", "[ADR.FULL_NAME]", "[ADR.STRASSE]", "", "[ADR.PLZ] [ADR.ORT]"]);
    assert.deepEqual(result, { status: "placeholders" });
  },
  "practice name on an extra line becomes part of the name": () => {
    const result = runReader(["Herrn", "Gemeinschaftspraxis am Dom", "Dr. med. Peter Schmidt", "Domplatz 3", "", "48143 Münster"]);
    assert.equal(result.name, "Gemeinschaftspraxis am Dom Dr. med. Peter Schmidt");
    assert.equal(result.street, "Domplatz 3");
  },
  "no salutation line": () => {
    const result = runReader(["Dr. Anna Müller", "Hauptstr. 1", "", "48488 Emsbüren"]);
    assert.equal(result.name, "Dr. Anna Müller");
    assert.equal(result.salutation, "");
  },
  "page without the letter editor": () => {
    assert.equal(runReader(null), null);
  },
  "letter without a postcode line": () => {
    assert.deepEqual(runReader(["Sehr geehrte Damen und Herren,", "text"]), { status: "no-address" });
  },
};

let failed = 0;
for (const [name, test] of Object.entries(tests)) {
  try {
    test();
    console.log(`ok    ${name}`);
  } catch (error) {
    failed += 1;
    console.log(`FAIL  ${name}\n      ${error.message}`);
  }
}
process.exitCode = failed ? 1 : 0;
