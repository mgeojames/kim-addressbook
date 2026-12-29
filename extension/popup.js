// The popup that opens when the user clicks the toolbar button.
// 1. Read the recipient from the open ifa|NX letter (reader.js).
// 2. Ask the KIM address book for matching KIM addresses and show them to copy.
// 3. If there is none, ask the user to report the recipient to the admin,
//    who adds it on the admin page. The extension itself never writes.
//
// No sign-in: staff only sign in to ifa|NX. The address book can only be
// read from here.
//
// All page text is put in with textContent (never innerHTML), so nothing
// read from a letter or the server can run as code here.

const $ = (id) => document.getElementById(id);

// A problem to show to the user. canRetry: trying again without touching the
// letter can help (the server did not answer).
class UserMessage extends Error {
  constructor(text, { canRetry = false } = {}) {
    super(text);
    this.canRetry = canRetry;
  }
}

function setStatus(text, { problem = false, canRetry = false } = {}) {
  $("status").textContent = text;
  $("status").classList.toggle("problem", problem);
  $("status").hidden = !text;
  $("retry").hidden = !canRetry;
}

// ---------- 1. Read the letter ----------

async function readLetter() {
  const [tab] = await browser.tabs.query({ active: true, currentWindow: true });
  if (!tab || !tab.url || !tab.url.startsWith(KIM_CONFIG.ifaOrigin + "/")) {
    throw new UserMessage("Bitte öffnen Sie zuerst einen Brief in ifa|NX.");
  }
  // activeTab: the click on the toolbar button allows this, for this tab only.
  const results = await browser.tabs.executeScript(tab.id, { file: "/reader.js", allFrames: true });
  const answers = (results || []).filter(Boolean);
  const ok = answers.find((a) => a.status === "ok");
  if (ok) return ok;
  if (answers.some((a) => a.status === "placeholders")) {
    throw new UserMessage("Im Brief ist noch kein Empfänger gewählt. Bitte zuerst den Empfänger auswählen.");
  }
  throw new UserMessage("Im geöffneten Brief wurde keine Empfängeradresse gefunden.");
}

// ---------- 2. Ask the address book ----------

async function lookup(r) {
  let response;
  try {
    response = await fetch(`${KIM_CONFIG.apiUrl}/api/lookup`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name: r.name, street: r.street, postcode: r.postcode, town: r.town }),
      signal: AbortSignal.timeout(10_000),
    });
  } catch {
    // No answer at all: server down, not in the practice network, or the
    // certificate is not trusted by this Firefox.
    throw new UserMessage("Das KIM-Adressbuch ist nicht erreichbar. Wenn es weiter nicht klappt, bitte die IT informieren.",
      { canRetry: true });
  }
  if (!response.ok) throw new UserMessage("Das KIM-Adressbuch antwortet gerade nicht richtig.", { canRetry: true });
  return response.json();
}

// ---------- Showing results ----------

function element(tag, className, text) {
  const e = document.createElement(tag);
  if (className) e.className = className;
  if (text) e.textContent = text;
  return e;
}

function showRecipient(r) {
  $("recipient-name").textContent = r.name;
  $("recipient-address").textContent = `${r.street}, ${r.postcode} ${r.town}`;
  $("recipient").hidden = false;
}

// The clipboard holds one thing, so only the last copy may say "Kopiert":
// taking back the message of the one before is the first step of each copy.
let takeBackLastCopy = () => {};

async function copy(text, result, successText) {
  takeBackLastCopy();
  takeBackLastCopy = () => {
    result.textContent = "";
    result.classList.remove("problem");
  };
  try {
    await navigator.clipboard.writeText(text);
    result.textContent = successText;
    return true;
  } catch (error) {
    console.error(error);
    result.textContent = "Kopieren hat nicht geklappt.";
    result.classList.add("problem");
    return false;
  }
}

function selectText(node) {
  const range = document.createRange();
  range.selectNodeContents(node);
  getSelection().removeAllRanges();
  getSelection().addRange(range);
}

const DIFFERENCES = {
  "name": "Der Name ist nicht genau wie im Brief.",
  "street": "Die Straße ist nicht genau wie im Brief.",
  "name,street": "Name und Straße sind nicht genau wie im Brief.",
};

function showMatches(recipient, matches, confident) {
  // "differs" is missing when the service is older than this extension: then
  // nothing is claimed and staff compare with the letter themselves.
  const same = (m) => m.differs?.length === 0;
  const clear = confident && same(matches[0]);
  const shown = $("matches");

  // One clear match with the same name and street: no need to show it twice.
  if (!(clear && matches.length === 1)) showRecipient(recipient);
  if (matches.length > 1) shown.append(element("p", "quiet count", `${matches.length} mögliche Einträge im Adressbuch`));

  matches.forEach((m, i) => {
    const main = i === 0 && clear;
    const entry = element("div", "entry");
    entry.append(
      element("p", "name", m.display_name),
      element("p", "", `${m.street}, ${m.postcode} ${m.town}`),
    );
    if (same(m)) entry.append(element("p", "quiet", "Name und Straße wie im Brief."));
    else if (m.differs) entry.append(element("p", "check", DIFFERENCES[m.differs.join(",")]));

    const kim = element("p", "kim", m.kim_address);
    const button = element("button", main ? "primary wide" : "", "Adresse kopieren");
    button.type = "button";
    const result = element("p", "result");
    result.setAttribute("aria-live", "polite");
    button.addEventListener("click", async () => {
      const done = await copy(m.kim_address, result, "Kopiert. Im KIM-Dialog mit Strg+V einfügen.");
      if (!done) {
        selectText(kim);
        result.textContent += " Die Adresse ist markiert, bitte Strg+C drücken.";
      }
    });
    entry.append(kim, button, result);
    shown.append(entry);
  });
  shown.hidden = false;
  // Enter copies, but only when there is nothing left to check. (Focus works
  // only once the section is visible.)
  if (clear) shown.querySelector("button").focus();
}

// ---------- 3. Nothing found: report it ----------

// Same rule as the address book (matching.py, is_kim_address).
const KIM_ADDRESS = /^[^@\s]+@[a-z0-9.-]+\.kim\.telematik$/i;

// Firefox closes the popup when the user clicks into the KIM module, which
// would lose a typed address. Keep the last one, for this recipient only, in
// memory (storage.session): it is gone when Firefox closes.
const draft = {
  key: (r) => [r.name, r.street, r.postcode].join("|"),
  async load(r) {
    const { report } = await browser.storage.session.get("report");
    return report?.key === draft.key(r) ? report.kim : "";
  },
  save: (r, kim) => browser.storage.session.set({ report: { key: draft.key(r), kim } }),
};

// The recipient as plain text, for the email or to paste elsewhere (e.g. Teams).
// Only the doctor's business address from the letter head, nothing about the patient.
function reportText(r) {
  const kim = $("kim-input").value.trim();
  return [
    "Bitte ins KIM-Adressbuch aufnehmen:",
    "",
    `Name: ${r.name}`,
    `Straße: ${r.street}`,
    `PLZ/Ort: ${r.postcode} ${r.town}`,
    `KIM-Adresse: ${kim || "(nicht bekannt)"}`,
  ].join("\r\n");
}

async function showReport(r, email) {
  const input = $("kim-input");
  const update = () => {
    const subject = `KIM-Adressbuch: ${r.name}, ${r.postcode} ${r.town}`;
    // mailto: opens the PC's mail program (e.g. Outlook) with a ready email.
    $("mail-button").href =
      `mailto:${email}?subject=${encodeURIComponent(subject)}&body=${encodeURIComponent(reportText(r))}`;
  };
  const check = () => {
    const kim = input.value.trim();
    $("kim-problem").textContent =
      kim && !KIM_ADDRESS.test(kim) ? "Das ist keine KIM-Adresse. Sie endet auf .kim.telematik." : "";
  };
  input.value = await draft.load(r).catch(() => "");
  update();
  check();
  input.addEventListener("input", () => {
    update();
    $("kim-problem").textContent = "";  // checked again when leaving the field
    draft.save(r, input.value.trim()).catch(console.error);
  });
  input.addEventListener("change", check);
  $("copy-details").addEventListener("click", () =>
    copy(reportText(r), $("report-result"), `Kopiert. Bitte an ${email} schicken.`));
  showRecipient(r);
  $("report").hidden = false;
}

// ---------- Start ----------

async function main() {
  setStatus("Brief wird gelesen …");
  try {
    const recipient = await readLetter();
    setStatus("Adressbuch wird durchsucht …");
    const { matches, confident, report_email } = await lookup(recipient);
    setStatus("");
    if (matches.length) showMatches(recipient, matches, confident);
    else await showReport(recipient, report_email || KIM_CONFIG.reportEmail);
  } catch (error) {
    console.error(error);
    const known = error instanceof UserMessage;
    setStatus(known ? error.message : "Das hat nicht geklappt.", { problem: true, canRetry: !known || error.canRetry });
  }
}

$("retry").addEventListener("click", main);
main();
