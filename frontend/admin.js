// Admin page of the KIM address book: search, add, change, switch off.
//
// Sign-in: opened as https://<ATS>/kim/, the page asks the portal (same server)
// for a 5-minute hand-off token. A link with ?sso_token=<token> works too
// (scripts/demo_server.py). We swap it for this app's access token and remove
// it from the address bar.
//
// The access token lives only in this page's memory, never in sessionStorage:
// every page load asks the portal again, so the portal always decides who is
// signed in NOW. (A stored token once let a test user who signed in after an
// admin, in the same tab, use the admin's token.) While the page is open it
// locks itself when the portal's sign-out cookie disappears, and asks the
// portal again whenever the tab comes back into view.
//
// All paths are relative ("api/entries", not "/api/entries"), so the page
// works at "/" locally and at "/kim/" behind the ATS gateway.
//
// Every value from the database is put on the page with textContent, never
// as HTML, so a name containing "<" cannot inject anything.

const OLD_TOKEN_KEY = "kim_admin_token";  // used by the first version; removed on load
const SLO_COOKIE = "ats_sso_logged_in=true";
const $ = (id) => document.getElementById(id);

let accessToken = null;   // this app's access token, in memory only
let signedInAs = null;    // username the token belongs to
let viaPortal = false;    // signed in through the portal (not a demo ?sso_token= link)

let entries = [];      // what the table shows right now
let editingId = null;  // null = new entry, otherwise the id being changed

// ----- talking to the service --------------------------------------------

async function request(path, { method = "GET", body } = {}) {
  const headers = {};
  if (accessToken) headers.Authorization = `Bearer ${accessToken}`;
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
  let handoff = params.get("sso_token");
  if (handoff) {
    // The hand-off token is single-use; keep it out of the address bar and history.
    ["sso_token", "theme", "lang"].forEach((name) => params.delete(name));
    const query = params.toString();
    history.replaceState({}, "", location.pathname + (query ? `?${query}` : ""));
  } else {
    handoff = await portalHandoff();
    viaPortal = true;
  }
  const session = await request("api/auth/session", { method: "POST", body: { sso_token: handoff } });
  accessToken = session.access_token;
  signedInAs = session.user.username;
  return session.user;
}

// Opened directly at https://<ATS>/kim/ (there is no portal tile). This page
// is on the same server as the portal, so the browser sends the portal's
// sign-in cookie with this request, and the portal gives us the one-time
// token it gives every ATS app, for whoever is signed in to the portal now.
async function portalHandoff() {
  const response = await fetch("/api/portal/sso-token", {
    method: "POST",
    credentials: "same-origin",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ app_id: "kim-addressbook" }),
  }).catch(() => null);
  if (response?.status === 401) throw new SignInNeeded();
  if (response?.status === 403) throw new Error("Nur Administratoren können das KIM-Adressbuch bearbeiten.");
  if (!response?.ok) throw new Error("Das ATS-Portal ist nicht erreichbar.");
  return (await response.json()).token;
}

// Forget the access token and hide everything that came from the service.
function lock(error) {
  accessToken = null;
  signedInAs = null;
  entries = [];
  $("rows").replaceChildren();
  $("app").hidden = true;
  $("user-name").textContent = "";
  if ($("editor").open) $("editor").close();
  showMessage(error.message);
  if (error instanceof SignInNeeded) {
    const link = document.createElement("a");
    link.href = "/";
    link.textContent = " Zum ATS-Portal";
    $("message").append(link);
  }
}

// Ask the portal again who is signed in. Anyone else than before (or no admin,
// or nobody) locks the page; the same admin just gets a fresh access token.
// Returns true when the same admin is still signed in.
async function recheck() {
  if (!accessToken) return false;
  if (!viaPortal) return true;  // local demo: there is no portal to ask
  const before = signedInAs;
  try {
    const user = await signIn();
    if (user.username === before) return true;
    location.reload();  // another admin signed in meanwhile: start over as them
  } catch (error) {
    lock(error);
  }
  return false;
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
  if (!(await recheck())) return;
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
  if (!(await recheck())) return;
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
  sessionStorage.removeItem(OLD_TOKEN_KEY);
  try {
    const user = await signIn();
    $("user-name").textContent = user.display_name;
    $("app").hidden = false;
    await load();
  } catch (error) {
    lock(error);
    return;
  }

  // Signed out of the portal (here or in another tab): lock at once. Same
  // signal the other ATS apps watch. Only when the portal set it, so the
  // local demo (?sso_token= link, no portal) keeps working.
  if (document.cookie.includes(SLO_COOKIE)) {
    const timer = setInterval(() => {
      if (!document.cookie.includes(SLO_COOKIE)) {
        clearInterval(timer);
        lock(new SignInNeeded());
      }
    }, 2000);
  }
})();

// Back in view (other tab, other window, browser "back"), and once a minute:
// ask the portal again. Every change asks first as well (see above).
document.addEventListener("visibilitychange", () => {
  if (document.visibilityState === "visible") recheck();
});
window.addEventListener("focus", () => recheck());
setInterval(() => recheck(), 60_000);
window.addEventListener("pageshow", (event) => {
  if (event.persisted) location.reload();  // restored from the back/forward cache
});

$("search").addEventListener("input", () => {
  clearTimeout(searchTimer);
  searchTimer = setTimeout(load, 250);  // wait until typing pauses
});
$("show-inactive").addEventListener("change", load);
$("new-button").addEventListener("click", () => openEditor(null));
$("cancel-button").addEventListener("click", () => $("editor").close());
$("editor-form").addEventListener("submit", saveEditor);
