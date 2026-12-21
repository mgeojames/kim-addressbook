"""The address book table in PostgreSQL.

One row per doctor or practice. Only admins add or change rows (on the admin
page in the ATS portal); the extension only reads. A wrong entry is switched
off (is_active = false) rather than deleted, so it can be switched back on.

The web routes only use the functions of AddressBook; the tests replace it
with an in-memory version, so they run without a database.
"""

from __future__ import annotations

from typing import Optional, Protocol

from .matching import Entry

SCHEMA = """
CREATE TABLE IF NOT EXISTS kim_entries (
    id           BIGSERIAL PRIMARY KEY,
    display_name TEXT        NOT NULL,          -- as staff should see it, with titles
    street       TEXT        NOT NULL DEFAULT '',
    postcode     CHAR(5)     NOT NULL,          -- German postcodes have 5 digits
    town         TEXT        NOT NULL DEFAULT '',
    kim_address  TEXT        NOT NULL,
    note         TEXT        NOT NULL DEFAULT '',
    is_active    BOOLEAN     NOT NULL DEFAULT TRUE,
    created_by   TEXT        NOT NULL,          -- admin who added it
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    changed_by   TEXT        NOT NULL,          -- admin who last changed it
    changed_at   TIMESTAMPTZ NOT NULL DEFAULT now(),

    -- The same rules the web service checks, kept in the database too, so
    -- they also hold for changes made by hand (e.g. in pgAdmin).
    CONSTRAINT kim_entries_postcode_format CHECK (postcode ~ '^[0-9]{5}$'),
    CONSTRAINT kim_entries_kim_format CHECK (kim_address ~* '^[^@[:space:]]+@[a-z0-9.-]+\\.kim\\.telematik$'),
    CONSTRAINT kim_entries_name_present CHECK (length(trim(display_name)) > 0)
);
-- Every lookup starts with "active entries in this postcode", so index that.
CREATE INDEX IF NOT EXISTS kim_entries_lookup ON kim_entries (postcode) WHERE is_active;
-- The same person with the same KIM address in the same postcode only once.
CREATE UNIQUE INDEX IF NOT EXISTS kim_entries_no_duplicates
    ON kim_entries (postcode, lower(display_name), lower(kim_address)) WHERE is_active;
"""

_COLUMNS = ("id, display_name, street, postcode, town, kim_address, note, is_active, changed_by,"
            " to_char(changed_at AT TIME ZONE 'Europe/Berlin', 'YYYY-MM-DD HH24:MI')")


class DuplicateEntry(Exception):
    pass


class EntryNotFound(Exception):
    pass


class AddressBook(Protocol):
    def candidates(self, postcode: str) -> list[Entry]: ...
    def search(self, text: str, include_inactive: bool = False, limit: int = 200) -> list[Entry]: ...
    def add(self, entry: Entry, by: str) -> Entry: ...
    def update(self, entry: Entry, by: str) -> Entry: ...


class PostgresAddressBook:
    """AddressBook backed by PostgreSQL (psycopg 3).

    %s placeholders: psycopg fills them in safely; values are never pasted
    into the SQL text, so a name like O'Brien cannot break the query.
    """

    def __init__(self, database_url: str):
        if not database_url:
            raise RuntimeError("DATABASE_URL is not set.")
        self.database_url = database_url

    def _connect(self):
        import psycopg  # imported here so the tests do not need it

        return psycopg.connect(self.database_url)

    def create_schema(self) -> None:
        with self._connect() as conn:
            conn.execute(SCHEMA)

    @staticmethod
    def _row(row) -> Entry:
        return Entry(id=row[0], display_name=row[1], street=row[2], postcode=row[3], town=row[4],
                     kim_address=row[5], note=row[6], is_active=row[7], changed_by=row[8], changed_at=row[9])

    def candidates(self, postcode: str) -> list[Entry]:
        """Active entries in one postcode: the only ones a lookup may show."""
        with self._connect() as conn:
            rows = conn.execute(
                f"SELECT {_COLUMNS} FROM kim_entries WHERE postcode = %s AND is_active", (postcode,)
            ).fetchall()
        return [self._row(r) for r in rows]

    def search(self, text: str, include_inactive: bool = False, limit: int = 200) -> list[Entry]:
        """For the admin page: entries whose name, street, postcode, town or
        KIM address contains the text (all entries when the text is empty)."""
        pattern = f"%{text.strip()}%"
        with self._connect() as conn:
            rows = conn.execute(
                f"SELECT {_COLUMNS} FROM kim_entries"
                " WHERE (is_active OR %s)"
                " AND (display_name ILIKE %s OR street ILIKE %s OR postcode LIKE %s"
                "      OR town ILIKE %s OR kim_address ILIKE %s)"
                " ORDER BY postcode, display_name LIMIT %s",
                (include_inactive, pattern, pattern, pattern, pattern, pattern, limit),
            ).fetchall()
        return [self._row(r) for r in rows]

    def add(self, entry: Entry, by: str) -> Entry:
        import psycopg

        try:
            with self._connect() as conn:
                row = conn.execute(
                    "INSERT INTO kim_entries (display_name, street, postcode, town, kim_address, note,"
                    " created_by, changed_by) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)"
                    f" RETURNING {_COLUMNS}",
                    (entry.display_name, entry.street, entry.postcode, entry.town, entry.kim_address,
                     entry.note, by, by),
                ).fetchone()
        except psycopg.errors.UniqueViolation as exc:
            raise DuplicateEntry() from exc
        return self._row(row)

    def update(self, entry: Entry, by: str) -> Entry:
        """Change every field of one entry, including switching it off or on."""
        import psycopg

        try:
            with self._connect() as conn:
                row = conn.execute(
                    "UPDATE kim_entries SET display_name = %s, street = %s, postcode = %s, town = %s,"
                    " kim_address = %s, note = %s, is_active = %s, changed_by = %s, changed_at = now()"
                    f" WHERE id = %s RETURNING {_COLUMNS}",
                    (entry.display_name, entry.street, entry.postcode, entry.town, entry.kim_address,
                     entry.note, entry.is_active, by, entry.id),
                ).fetchone()
        except psycopg.errors.UniqueViolation as exc:
            raise DuplicateEntry() from exc
        if row is None:
            raise EntryNotFound()
        return self._row(row)


_book: Optional[AddressBook] = None


def get_address_book() -> AddressBook:
    """FastAPI dependency: one shared PostgresAddressBook, created on first use."""
    global _book
    if _book is None:
        from .config import settings

        book = PostgresAddressBook(settings.database_url)
        book.create_schema()
        _book = book
    return _book
