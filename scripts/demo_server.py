"""Run the KIM address book locally WITHOUT a database, with demo entries.

For trying the admin page and the extension on your own PC only. Everything
lives in memory and is gone when you stop the program (Ctrl+C).

    python scripts/demo_server.py

It prints an admin page address with a one-time sign-in token (valid for
5 minutes), the same kind the ATS portal gives the admin page.
"""

import base64
import hashlib
import hmac
import json
import os
import secrets
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

# Random secrets for this run only (the real ones live in ATS's .env).
os.environ.setdefault("SSO_SECRET", secrets.token_hex(32))
os.environ.setdefault("APP_SECRET_KEY", secrets.token_hex(32))

import uvicorn  # noqa: E402

from backend.app.main import app  # noqa: E402
from backend.app.matching import Entry  # noqa: E402
from backend.app.memory_store import MemoryAddressBook  # noqa: E402
from backend.app.store import get_address_book  # noqa: E402

PORT = 8890

book = MemoryAddressBook()
# Made-up KIM addresses, for the demo only.
for name, street, postcode, town, kim in [
    ("Dr. med. Erika Mustermann", "Lindenstraße 12", "48488", "Emsbüren", "praxis-mustermann@demo-anbieter.kim.telematik"),
    ("Gemeinschaftspraxis am Dom", "Domplatz 3", "48143", "Münster", "gp-am-dom@demo-anbieter.kim.telematik"),
    ("Dr. Anna Müller", "Hauptstraße 1", "48488", "Emsbüren", "a.mueller@demo-anbieter.kim.telematik"),
]:
    book.add(Entry(id=0, display_name=name, street=street, postcode=postcode, town=town, kim_address=kim), by="demo")
app.dependency_overrides[get_address_book] = lambda: book


def admin_handoff() -> str:
    """A hand-off token like the ATS portal makes for an admin."""
    payload = json.dumps({"aud": "kim-addressbook", "username": "demo-admin", "display_name": "Demo-Admin",
                          "role": "Admin", "groups": [], "timestamp": int(time.time())}).encode()
    signature = hmac.new(os.environ["SSO_SECRET"].encode(), payload, hashlib.sha256).hexdigest()
    return f"{base64.b64encode(payload).decode()}.{signature}"


print(f"\nAdmin page (open within 5 minutes):\n  http://127.0.0.1:{PORT}/?sso_token={admin_handoff()}\n")
print(f"Extension: set apiUrl in extension/config.js to http://localhost:{PORT}\n")
uvicorn.run(app, host="127.0.0.1", port=PORT)
