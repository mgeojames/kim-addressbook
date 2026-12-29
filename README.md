# KIM address book (prototype)

Finds the KIM address for the recipient of an ifa|NX letter, so staff can
copy it and paste it into the KIM send dialog instead of searching the KIM
module every time.

| Part | Folder | Who uses it | What it does |
| --- | --- | --- | --- |
| Firefox extension "KIM-Adresse finden" | `extension/` | all staff, **no sign-in** (only ifa\|NX) | Off until clicked. Reads the address block of the open letter, looks it up, shows the KIM address with a "Kopieren" button. If the recipient is missing, asks staff to report it by email. **Can only read.** |
| Admin page "KIM-Adressbuch" | `frontend/` | admins, at `https://<ATS>/kim/` (no portal tile) | Search, add, change and switch off entries. The only way to write to the address book. |
| Address book service | `backend/` | both of the above | FastAPI app with a PostgreSQL table. Planned as an ATS suite app at `/kim/`, following the PDF Mailer pattern. It also serves the admin page. |

Background and design decisions: the feasibility report "KIM address lookup
extension for IFA" (Claude doc).

## How it works

**Lookup (staff):**
1. Staff open a letter in ifa|NX and choose the recipient.
2. They click the toolbar button. Firefox runs `extension/reader.js` in that
   tab only (permission `activeTab`). It reads at most the first 15 lines and
   stops at the postcode line, so the medical text is never read.
3. `POST /api/lookup` compares the recipient with every active entry in the
   same postcode (`backend/app/matching.py`: titles removed, umlauts spelled
   out, street spellings joined; name 70 %, street 30 %).
4. The popup shows the matches and says for each whether name and street are
   as in the letter (`differences` in `matching.py`; stricter than the score:
   a missing first name counts as different). Only when both are the same is
   the copy button blue and ready for Enter. Nothing is ever copied by itself.

**Recipient not found:** the popup asks staff to look the address up in the
KIM module as before, and to report the recipient to the admin
(`REPORT_EMAIL`, default `admin@ats.de`):
- "Per E-Mail melden" opens the PC's mail program with a ready email: name,
  street, postcode and town from the letter, plus the KIM address if staff
  pasted one in the optional field. Firefox closes the popup when staff click
  into the KIM module, so the field is kept in memory until Firefox closes
  (permission `storage`).
- "Angaben kopieren" copies the same text, e.g. for Teams.

**Adding and changing (admin):** the admin signs in to the ATS portal and
opens `https://<ATS>/kim/` (also `/kim`) in the same browser. There is no
portal tile. The page asks the portal for a 5-minute hand-off token itself,
using the portal sign-in, as every ATS app gets one. Only ATS admins
(`ADMIN_ROLES`, `ADMIN_GROUPS`) are let in; others see a message. Not signed
in to the portal: the page says so and links to the portal.
The page keeps its access token only in memory, so every page load asks the
portal who is signed in now. While it is open, it locks itself when the
portal's sign-out cookie `ats_sso_logged_in` disappears, and asks the portal
again before every change, when the tab or window comes back into view, and
once a minute. Anyone other than the admin who opened it (a test user who
signed in meanwhile, say) sees only the message.
A wrong entry is switched off, not deleted, and can be switched
on again. Each entry records which admin last changed it and when.

**Why lookups need no sign-in:** the extension can only read, and the
address book holds doctors' business contact details that are also in the
national KIM directory. The service must only be reachable inside the
practice network (as the ATS server is).

The database refuses bad values itself (KIM address not ending in
`.kim.telematik`, postcode not 5 digits, empty name), so the rules also hold
for changes made directly in the database.

## Files

```
backend/app/matching.py      compare letter and address book (no database, no web)
backend/app/store.py         the kim_entries table in PostgreSQL
backend/app/memory_store.py  the same in memory, for tests and the demo
backend/app/auth.py          ATS hand-off token -> access token, admin check
backend/app/config.py        settings from environment variables
backend/app/main.py          the web routes
backend/tests/               pytest tests
frontend/                    the admin page (index.html, admin.js, admin.css)
extension/manifest.json      Firefox extension definition (Manifest V2)
extension/config.js          ifa|NX address, address book address, report email
extension/reader.js          reads the address block from the letter
extension/popup.*            the window that opens on click
extension/test/              reader.js tests (Node) and popup-preview.html (demo data)
scripts/demo_server.py       the whole service with demo entries, no database
Dockerfile                   container for the ATS Compose stack
```

## Run the tests

```powershell
cd C:\Developer\kim-addressbook
python -m pytest
node extension/test/reader.test.mjs
```

## Try it locally (no database needed)

```powershell
cd C:\Developer\kim-addressbook
python -u scripts/demo_server.py
```

It prints an admin page link with a sign-in token (open it within 5
minutes). To try the extension against it:

1. In `extension/config.js`, set `apiUrl` to `"http://localhost:8890"`.
2. In Firefox, open `about:debugging#/runtime/this-firefox`, click
   "Temporäres Add-on laden" and choose `extension/manifest.json`. (It stays
   until Firefox closes and needs no signing.)
3. Open a test letter in ifa|NX, choose a recipient, click the toolbar button.

For the real service, set `DATABASE_URL`, `SSO_SECRET` (same as the ATS
portal), `APP_SECRET_KEY` and optionally `REPORT_EMAIL`, then run
`python -m uvicorn backend.app.main:app --port 8890`.

## Not done yet

- **Production server.** Deployed on the test server (2026-12-21). A new
  server needs `KIM_SESSION_SECRET` (64 random hex characters:
  `openssl rand -hex 32`) in its `.env`; `deploy.sh check` reports it until
  then. The database `kim_addressbook` is created by the deploy.
- **ATS address.** The extension points at `https://ats.augen-franziskus.de/kim`
  (`extension/config.js` and the matching permission in
  `extension/manifest.json`). Change both if the production host differs.
- **Certificate.** Firefox must trust the ATS certificate, otherwise the
  extension reports "nicht erreichbar" (self-signed today). Best: a
  certificate from the practice's own certificate authority or a public one.
- **Real database test.** `store.py` has only been run through the in-memory
  stand-in so far.
- **Email button in Firefox.** Check that "Per E-Mail melden" opens Outlook
  from the extension popup on a practice PC.
- **CSV import** for a first list of entries.
- **Signing and rollout.** Sign the extension as "unlisted" on
  addons.mozilla.org, then install it with the Firefox `ExtensionSettings`
  policy. Remove the `localhost` permission from `manifest.json` first.
- **Data protection.** Tell the data protection officer: the table holds
  doctors' business contact details and the ATS admin who changed each entry.
