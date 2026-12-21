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

class UserMessage extends Error {}

function setStatus(text, problem = false) {
  $("status").textContent = text;
  $("status").classList.toggle("problem", problem);
  $("status").hidden = !text;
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
    });
  } catch {
    // No answer at all: server down, not in the practice network, or the
    // certificate is not trusted by this Firefox.
    throw new UserMessage("Das KIM-Adressbuch ist nicht erreichbar. Bitte die IT informieren.");
  }
  if (!response.ok) throw new UserMessage("Das KIM-Adressbuch antwortet gerade nicht richtig.");
  return response.json();
}

// ---------- Showing results ----------

function showRecipient(r) {
  $("recipient-name").textContent = r.name;
  $("recipient-street").textContent = r.street;
  $("recipient-town").textContent = `${r.postcode} ${r.town}`;
  $("recipient").hidden = false;
}

async function copy(button, text) {
  await navigator.clipboard.writeText(text);
  button.textContent = "Kopiert ✓";
  button.classList.add("secondary");
}

function copyButton(text) {
  const button = document.createElement("button");
  button.type = "button";
  button.textContent = "Kopieren";
  button.addEventListener("click", () => copy(button, text));
  return button;
}

function showMatches(matches, confident) {
  const list = $("match-list");
  list.replaceChildren();
  matches.forEach((m, i) => {
    const item = document.createElement("li");
    if (confident && i === 0) {
      item.classList.add("best");
      const badge = document.createElement("p");
      badge.className = "badge";
      badge.textContent = "Passt zum Brief";
      item.append(badge);
    }
    const name = document.createElement("p");
    name.className = "strong";
    name.textContent = m.display_name;
    const address = document.createElement("p");
    address.className = "address";
    address.textContent = `${m.street}, ${m.postcode} ${m.town}`;
    const kim = document.createElement("p");
    kim.className = "kim";
    kim.textContent = m.kim_address;
    item.append(name, address, kim, copyButton(m.kim_address));
    list.append(item);
  });
  $("matches-title").textContent =
    matches.length > 1 && !confident ? "Mehrere mögliche Treffer – bitte prüfen" : "Im Adressbuch gefunden";
  $("matches").hidden = false;
}

// ---------- 3. Nothing found: report it ----------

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

function showReport(r, email) {
  $("report-email").textContent = email;
  const updateMailLink = () => {
    const subject = `KIM-Adressbuch: ${r.name}, ${r.postcode} ${r.town}`;
    // mailto: opens the PC's mail program (e.g. Outlook) with a ready email.
    $("mail-button").href =
      `mailto:${email}?subject=${encodeURIComponent(subject)}&body=${encodeURIComponent(reportText(r))}`;
  };
  updateMailLink();
  $("kim-input").addEventListener("input", updateMailLink);
  $("copy-details").addEventListener("click", () => copy($("copy-details"), reportText(r)));
  $("report").hidden = false;
}

// ---------- Start ----------

async function main() {
  try {
    const recipient = await readLetter();
    showRecipient(recipient);
    setStatus("Suche im Adressbuch …");
    const { matches, confident, report_email } = await lookup(recipient);
    setStatus("");
    if (matches.length) showMatches(matches, confident);
    else showReport(recipient, report_email || KIM_CONFIG.reportEmail);
  } catch (error) {
    console.error(error);
    setStatus(error instanceof UserMessage ? error.message : "Etwas ist schiefgegangen. Bitte erneut versuchen.", true);
  }
}

main();
