"""KIM address book web service (FastAPI).

Routes (behind the ATS gateway they start with /kim):

  For the Firefox extension (staff, no sign-in; read only):
    POST /api/lookup            recipient from a letter -> matching KIM addresses

  For the admin page (ATS sign-in, admins only):
    POST /api/auth/session      swap the ATS hand-off token for an access token
    GET  /api/me                who is signed in
    GET  /api/entries?q=...     search the address book (all entries when q is empty)
    POST /api/entries           add an entry
    PUT  /api/entries/{id}      change an entry, or switch it off / on

  GET  /api/health              is the service up (no sign-in)
  /                             the admin page itself (frontend/)

Run locally:  uvicorn backend.app.main:app --port 8890
"""

from __future__ import annotations

import pathlib

from fastapi import Depends, FastAPI, HTTPException, Query, Request, status
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator

from .auth import CurrentUser, current_user, exchange_handoff, require_admin
from .config import settings
from .matching import Entry, Recipient, differences, find_matches, is_confident, is_kim_address
from .store import AddressBook, DuplicateEntry, EntryNotFound, get_address_book

app = FastAPI(title="KIM address book", docs_url=None, redoc_url=None, openapi_url=None)

POSTCODE = r"^\d{5}$"


class HandoffIn(BaseModel):
    sso_token: str


class RecipientIn(BaseModel):
    """The address block the extension read from the letter."""

    name: str = Field(min_length=1, max_length=200)
    street: str = Field(default="", max_length=200)
    postcode: str = Field(pattern=POSTCODE)
    town: str = Field(default="", max_length=100)


class EntryIn(RecipientIn):
    """An entry as the admin page sends it."""

    kim_address: str = Field(max_length=200)
    note: str = Field(default="", max_length=500)
    is_active: bool = True

    @field_validator("kim_address")
    @classmethod
    def must_be_kim(cls, value: str) -> str:
        value = value.strip()
        if not is_kim_address(value):
            raise ValueError("Not a KIM address (it must end in .kim.telematik).")
        return value

    def to_entry(self, entry_id: int = 0) -> Entry:
        return Entry(id=entry_id, display_name=self.name.strip(), street=self.street.strip(),
                     postcode=self.postcode, town=self.town.strip(), kim_address=self.kim_address,
                     note=self.note.strip(), is_active=self.is_active)


class MatchOut(BaseModel):
    """What the extension gets: only what staff need to see and copy."""

    display_name: str
    street: str
    postcode: str
    town: str
    kim_address: str
    score: float
    differs: list[str]  # "name" and/or "street": not the same as in the letter


class EntryOut(BaseModel):
    """What the admin page gets: the whole entry."""

    id: int
    display_name: str
    street: str
    postcode: str
    town: str
    kim_address: str
    note: str
    is_active: bool
    changed_by: str
    changed_at: str


@app.middleware("http")
async def no_stale_pages(request: Request, call_next):
    # Browsers must check for a newer admin page after each deploy.
    response = await call_next(request)
    if not request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-cache"
    return response


@app.get("/api/health")
def health() -> dict:
    return {"status": "ok"}


# ----- Extension (staff) -------------------------------------------------

@app.post("/api/lookup")
def lookup(body: RecipientIn, book: AddressBook = Depends(get_address_book)) -> dict:
    recipient = Recipient(name=body.name, street=body.street, postcode=body.postcode, town=body.town)
    matches = find_matches(recipient, book.candidates(body.postcode))
    return {
        "matches": [
            MatchOut(display_name=m.entry.display_name, street=m.entry.street, postcode=m.entry.postcode,
                     town=m.entry.town, kim_address=m.entry.kim_address, score=m.score,
                     differs=differences(recipient, m.entry))
            for m in matches[:10]
        ],
        "confident": is_confident(matches),
        # Shown when nothing matches: where staff report the missing recipient.
        "report_email": settings.report_email,
    }


# ----- Admin page --------------------------------------------------------

@app.post("/api/auth/session")
def create_session(body: HandoffIn) -> dict:
    user, token = exchange_handoff(body.sso_token)
    if not user.is_admin:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only admins can manage the KIM address book.")
    return {"access_token": token, "user": user.model_dump()}


@app.get("/api/me")
def me(user: CurrentUser = Depends(current_user)) -> dict:
    return user.model_dump()


@app.get("/api/entries")
def search_entries(
    q: str = Query(default="", max_length=100),
    include_inactive: bool = False,
    admin: CurrentUser = Depends(require_admin),
    book: AddressBook = Depends(get_address_book),
) -> dict:
    return {"entries": [EntryOut(**e.__dict__) for e in book.search(q, include_inactive)]}


@app.post("/api/entries", status_code=status.HTTP_201_CREATED)
def add_entry(
    body: EntryIn,
    admin: CurrentUser = Depends(require_admin),
    book: AddressBook = Depends(get_address_book),
) -> EntryOut:
    try:
        return EntryOut(**book.add(body.to_entry(), by=admin.username).__dict__)
    except DuplicateEntry:
        raise HTTPException(status.HTTP_409_CONFLICT, "This entry is already in the address book.")


@app.put("/api/entries/{entry_id}")
def update_entry(
    entry_id: int,
    body: EntryIn,
    admin: CurrentUser = Depends(require_admin),
    book: AddressBook = Depends(get_address_book),
) -> EntryOut:
    try:
        return EntryOut(**book.update(body.to_entry(entry_id), by=admin.username).__dict__)
    except DuplicateEntry:
        raise HTTPException(status.HTTP_409_CONFLICT, "Another active entry already has this name and KIM address.")
    except EntryNotFound:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such entry.")


# The admin page. Mounted last so the /api routes above always win.
FRONTEND_DIR = pathlib.Path(__file__).resolve().parent.parent.parent / "frontend"
if FRONTEND_DIR.is_dir():
    app.mount("/", StaticFiles(directory=FRONTEND_DIR, html=True), name="frontend")
