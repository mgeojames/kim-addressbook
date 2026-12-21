"""An address book kept in memory: for the tests and the local demo only.

It has the same functions as PostgresAddressBook in store.py, so the web
routes cannot tell the difference. Everything is lost when the program stops.
"""

from dataclasses import replace

from .matching import Entry
from .store import DuplicateEntry, EntryNotFound


class MemoryAddressBook:
    """Same functions as PostgresAddressBook, kept in a list."""

    def __init__(self):
        self.rows: list[Entry] = []

    def _clash(self, entry):
        return entry.is_active and any(
            e.is_active and e.id != entry.id
            and (e.postcode, e.display_name.lower(), e.kim_address.lower())
            == (entry.postcode, entry.display_name.lower(), entry.kim_address.lower())
            for e in self.rows
        )

    def candidates(self, postcode):
        return [e for e in self.rows if e.postcode == postcode and e.is_active]

    def search(self, text, include_inactive=False, limit=200):
        return [e for e in self.rows
                if (e.is_active or include_inactive) and text.lower() in e.display_name.lower()][:limit]

    def add(self, entry, by):
        entry = replace(entry, id=len(self.rows) + 1, changed_by=by, changed_at="2026-12-21 10:00")
        if self._clash(entry):
            raise DuplicateEntry()
        self.rows.append(entry)
        return entry

    def update(self, entry, by):
        if self._clash(entry):
            raise DuplicateEntry()
        for i, e in enumerate(self.rows):
            if e.id == entry.id:
                self.rows[i] = replace(entry, changed_by=by, changed_at="2026-12-21 11:00")
                return self.rows[i]
        raise EntryNotFound()
