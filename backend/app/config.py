"""Settings read from environment variables (set in ATS's .env / Compose file).

Same style as the PDF Mailer: a plain object, no extra library. Secrets are
checked at start: a weak or published value stops the app instead of
running unsafely.
"""

from __future__ import annotations

import os
import secrets

_MIN_SECRET_LENGTH = 32
_KNOWN_PUBLIC_SECRETS = {"change-me", "change-me-to-a-random-secret"}


def _split_csv(value: str) -> set[str]:
    return {item.strip() for item in value.split(",") if item.strip()}


def _secret(name: str, *, required: bool) -> str:
    """Read a secret and refuse weak values.

    Missing and optional -> "" (the feature it protects is off).
    Missing and required -> a random value for this run only, so tokens stop
    working after a restart instead of being forgeable.
    """
    value = os.environ.get(name, "").strip()
    if not value:
        print(f"[Security] {name} is not set.")
        return secrets.token_hex(32) if required else ""
    if value in _KNOWN_PUBLIC_SECRETS or len(value) < _MIN_SECRET_LENGTH:
        raise RuntimeError(f"{name} is too weak. Use at least {_MIN_SECRET_LENGTH} random characters.")
    return value


class Settings:
    # Own database in the shared ATS PostgreSQL. No default with a password:
    # without DATABASE_URL the app cannot reach a database and says so.
    database_url: str = os.environ.get("DATABASE_URL", "")

    # Shared with the ATS portal, which signs the 5-minute hand-off token.
    sso_secret: str = _secret("SSO_SECRET", required=False)
    # This app's id in the portal table portal_apps; hand-off tokens must name it.
    sso_audience: str = os.environ.get("SSO_AUDIENCE", "").strip() or "kim-addressbook"

    # Signs this app's own access tokens (valid for a work day, not 5 minutes).
    app_secret_key: str = _secret("APP_SECRET_KEY", required=True)
    access_token_ttl_seconds: int = int(os.environ.get("SESSION_TTL_SECONDS", "18000"))

    # Where staff report a missing recipient (shown in the extension).
    report_email: str = os.environ.get("REPORT_EMAIL", "").strip() or "admin@ats.de"

    # Only these ATS roles/groups may use the admin page (add, edit, switch off).
    admin_roles: set[str] = _split_csv(os.environ.get("ADMIN_ROLES", "Admin,ATS_Admin"))
    admin_groups: set[str] = _split_csv(os.environ.get("ADMIN_GROUPS", "ATS_Admin,Admin"))


settings = Settings()

