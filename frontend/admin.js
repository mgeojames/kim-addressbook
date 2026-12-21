// Admin page of the KIM address book: search, add, change, switch off.
//
// Sign-in: opened as https://<ATS>/kim/, the page asks the portal (same server)
// for a 5-minute hand-off token. A link with ?sso_token=<token> works too
// (scripts/demo_server.py). We swap it once for this app's access token (kept in
// sessionStorage, i.e. only for this tab) and remove it from the address bar.
//
// All paths are relative ("api/entries", not "/api/entries"), so the page
// works at "/" locally and at "/kim/" behind the ATS gateway.
//
// Every value from the database is put on the page with textContent, never
// as HTML, so a name containing "<" cannot inject anything.

const TOKEN_KEY = "kim_admin_token";
const $ = (id) => document.getElementById(id);

let entries = [];      // what the table shows right now
let editingId = null;  // null = new entry, otherwise the id being changed

// ----- talking to the service --------------------------------------------

async function request(path, { method = "GET", body } = {}) {
  const headers = {};
  const token = sessionStorage.getItem(TOKEN_KEY);
  if (token) headers.Authorization = `Bearer ${token}`;
  if (body !== undefined) headers["Content-Type"] = "application/json";
  const response = await fetch(path, { method, headers, body: body === undefined ? undefined : JSON.stringify(body) });
  if (!response.ok) {
    const error = new Error(await errorText(response));
    error.status = response.status;
    throw error;
  }
  return response.json();
}

// Turn the service's error answer into a German sentence for the admin.
async function errorText(response) {
  if (response.status === 401) return "Anmeldung abgelaufen. Bitte die Seite neu laden.";
  if (response.status === 403) return "Nur Administratoren können das KIM-Adressbuch bearbeiten.";
  if (response.status === 409) return "Diesen Eintrag (Name und KIM-Adresse in dieser PLZ) gibt es schon.";
  if (response.status === 422) {
    const data = await response.json().catch(() => ({}));
    const field = (data.detail?.[0]?.loc || []).at(-1);
    return { kim_address: "Die KIM-Adresse muss auf .kim.telematik enden.",
             postcode: "Die PLZ muss aus 5 Ziffern bestehen.",
             name: "Bitte einen Namen eingeben." }[field] || "Bitte die Eingaben prüfen.";
  }
  return "Der Dienst antwortet nicht. Bitte später erneut versuchen.";
}

// ----- sign-in -----------------------------------------------------------

async function signIn() {
  const params = new URLSearchParams(location.search);
  const handoff = params.get("sso_token");
  if (handoff) {
    const session = await request("api/auth/session", { method: "POST", body: { sso_token: handoff } });
    sessionStorage.setItem(TOKEN_KEY, session.access_token);
    // The hand-off token is single-use; keep it out of the address bar and history.
    ["sso_token", "theme", "lang"].forEach((name) => params.delete(name));
    const query = params.toString();
    history.replaceState({}, "", location.pathname + (query ? `?${query}` : ""));
    return session.user;
  }
  if (sessionStorage.getItem(TOKEN_KEY)) {
    try {
      return await request("api/me");
    } catch {
      sessionStorage.removeItem(TOKEN_KEY);  // expired: get a new one below
    }
  }
  // Opened directly at https://<ATS>/kim/ (there is no portal tile). This page
  // is on the same server as the portal, so the browser sends the portal's
  // sign-in cookie with this request, and the portal gives us the one-time
  // token it gives every ATS app.
  const response = await fetch("/api/portal/sso-token", {
    method: "POST",
    credentials: "same-origin",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ app_id: "kim-addressbook" }),
  }).catch(() => null);
  if (response?.status === 401) throw new SignInNeeded();
  if (response?.status === 403) throw new Error("Nur Administratoren können das KIM-Adressbuch bearbeiten.");
  if (!response?.ok) throw new Error("Das ATS-Portal ist nicht erreichbar.");
  const { token } = await response.json();
  const session = await request("api/auth/session", { method: "POST", body: { sso_token: token } });
  sessionStorage.setItem(TOKEN_KEY, session.access_token);
  return session.user;
}

// Not signed in to the portal: send the admin there, and back here afterwards.
class SignInNeeded extends Error {
  constructor() {
    super("Bitte zuerst im ATS-Portal anmelden.");
  }
}

function showMessage(text) {
  $("message").textContent = text;
  $("message").hidden = !text;
}

// ----- the table ---------------------------------------------------------

let searchTimer = null;

async function load() {
  const params = new URLSearchParams({ q: $("search").value.trim(), include_inactive: $("show-inactive").checked });
  try {
    entries = (await request(`api/entries?${params}`)).entries;
    showMessage("");
    render();
  } catch (error) {
    showMessage(error.message);
  }
}

function cell(row, text, className) {
  const td = document.createElement("td");
  if (className) td.className = className;
  td.textContent = text;
  row.append(td);
  return td;
}

function render() {
  const tbody = $("rows");
  tbody.replaceChildren();
  for (const entry of entries) {
    const row = document.createElement("tr");
    if (!entry.is_active) row.classList.add("inactive");

    const name = cell(row, entry.display_name);
    if (entry.note) {
      const note = document.createElement("div");
      note.className = "small-text";
      note.textContent = entry.note;
      name.append(note);
    }
    cell(row, [entry.street, `${entry.postcode} ${entry.town}`.trim()].filter(Boolean).join(", "));
    cell(row, entry.kim_address, "kim");
    cell(row, `${entry.changed_at}\n${entry.changed_by}`, "small-text").style.whiteSpace = "pre-line";

    const actions = cell(row, "", "actions");
    actions.append(
      button("Bearbeiten", () => openEditor(entry)),
      button(entry.is_active ? "Abschalten" : "Einschalten", () => setActive(entry, !entry.is_active)),
    );
    tbody.append(row);
  }
  $("empty").hidden = entries.length > 0;
}

function button(label, onClick) {
  const b = document.createElement("button");
  b.type = "button";
  b.className = "small";
  b.textContent = label;
  b.addEventListener("click", onClick);
  return b;
}

// Switching off keeps the entry (and its history) but hides it from the extension.
async function setActive(entry, active) {
  const question = active
    ? `„${entry.display_name}“ wieder einschalten?`
    : `„${entry.display_name}“ abschalten? Die Erweiterung zeigt den Eintrag dann nicht mehr an.`;
  if (!confirm(question)) return;
  try {
    await request(`api/entries/${entry.id}`, { method: "PUT", body: { ...toPayload(entry), is_active: active } });
    await load();
  } catch (error) {
    showMessage(error.message);
  }
}

// ----- add / change dialog -----------------------------------------------

function toPayload(entry) {
  return { name: entry.display_name, street: entry.street, postcode: entry.postcode, town: entry.town,
           kim_address: entry.kim_address, note: entry.note, is_active: entry.is_active };
}

function openEditor(entry) {
  editingId = entry ? entry.id : null;
  const form = $("editor-form");
  form.reset();
  $("editor-title").textContent = entry ? "Eintrag bearbeiten" : "Neuer Eintrag";
  if (entry) {
    for (const [field, value] of Object.entries(toPayload(entry))) {
      const input = form.elements[field];
      if (input.type === "checkbox") input.checked = value;
      else input.value = value;
    }
  }
  $("editor-error").hidden = true;
  $("editor").showModal();
  form.elements.name.focus();
}

async function saveEditor(event) {
  event.preventDefault();
  const form = $("editor-form");
  if (!form.reportValidity()) return;
  const f = form.elements;
  const body = { name: f.name.value, street: f.street.value, postcode: f.postcode.value.trim(), town: f.town.value,
                 kim_address: f.kim_address.value.trim(), note: f.note.value, is_active: f.is_active.checked };
  try {
    if (editingId === null) await request("api/entries", { method: "POST", body });
    else await request(`api/entries/${editingId}`, { method: "PUT", body });
    $("editor").close();
    await load();
  } catch (error) {
    $("editor-error").textContent = error.message;
    $("editor-error").hidden = false;
  }
}

// ----- start -------------------------------------------------------------

(async () => {
  try {
    const user = await signIn();
    $("user-name").textContent = user.display_name;
    $("app").hidden = false;
    await load();
  } catch (error) {
    sessionStorage.removeItem(TOKEN_KEY);
    showMessage(error.message);
    if (error instanceof SignInNeeded) {
      const link = document.createElement("a");
      link.href = "/";
      link.textContent = " Zum ATS-Portal";
      $("message").append(link);
    }
  }
})();

$("search").addEventListener("input", () => {
  clearTimeout(searchTimer);
  searchTimer = setTimeout(load, 250);  // wait until typing pauses
});
$("show-inactive").addEventListener("change", load);
$("new-button").addEventListener("click", () => openEditor(null));
$("cancel-button").addEventListener("click", () => $("editor").close());
$("editor-form").addEventListener("submit", saveEditor);
