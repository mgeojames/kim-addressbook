"""Sign-in for the admin page.

The Firefox extension (staff) does not sign in: it can only look up, and the
address book holds doctors' business contact details that are also in the
national KIM directory. Only the admin page can add or change entries.

The admin page (add, edit, switch off), following the ATS single sign-on contract:
1. The admin opens https://<ATS>/kim/ (there is no portal tile). The page
   asks the portal for a 5-minute *hand-off token* for this app, using the
   admin's portal sign-in (same server). The portal only gives it to admins.
2. The admin page sends it to POST /api/auth/session here. We check the
   signature (shared SSO_SECRET), the age and the app id ("aud"), and answer
   with this app's own *access token*, valid for SESSION_TTL_SECONDS.
3. Every other request carries "Authorization: Bearer <access token>".

Both tokens have the same shape: base64(JSON).hex(HMAC-SHA256 signature).
An HMAC is a signature made with a secret key: anyone without the key can
read the JSON but cannot change it or make a new one.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from typing import Optional

from fastapi import Header, HTTPException, status
from pydantic import BaseModel

from .config import settings

HANDOFF_MAX_AGE_SECONDS = 300


class CurrentUser(BaseModel):
    username: str
    display_name: str
    is_admin: bool = False


def _sign(secret: str, payload: bytes) -> str:
    return hmac.new(secret.encode("utf-8"), payload, hashlib.sha256).hexdigest()


def _decode(token: str, secret: str) -> Optional[dict]:
    """Return the JSON inside a token if its signature is right, else None."""
    if not secret or not token or "." not in token:
        return None
    try:
        payload_b64, signature = token.split(".", 1)
        payload = base64.b64decode(payload_b64 + "=" * (-len(payload_b64) % 4))
        # compare_digest takes the same time whether the first or the last
        # character differs, so the signature cannot be guessed bit by bit.
        if not hmac.compare_digest(_sign(secret, payload), signature):
            return None
        return json.loads(payload.decode("utf-8"))
    except Exception:  # noqa: BLE001 - anything unreadable is simply "invalid"
        return None


def _encode(claims: dict, secret: str) -> str:
    payload = json.dumps(claims, separators=(",", ":")).encode("utf-8")
    return f"{base64.b64encode(payload).decode('ascii')}.{_sign(secret, payload)}"


def _is_admin(claims: dict) -> bool:
    if claims.get("role") in settings.admin_roles:
        return True
    return bool({str(g) for g in claims.get("groups") or []} & settings.admin_groups)


def exchange_handoff(handoff_token: str) -> tuple[CurrentUser, str]:
    """Check a portal hand-off token; return the user and a new access token."""
    claims = _decode(handoff_token, settings.sso_secret)
    too_old = claims is None or abs(time.time() - int(claims.get("timestamp", 0))) > HANDOFF_MAX_AGE_SECONDS
    if too_old or claims.get("aud") != settings.sso_audience:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or expired ATS hand-off. Sign in to the ATS portal again.")
    username = claims.get("username") or claims.get("email")
    if not username:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Hand-off token has no user.")
    user = CurrentUser(
        username=username,
        display_name=claims.get("display_name") or username,
        is_admin=_is_admin(claims),
    )
    return user, issue_access_token(user)


def issue_access_token(user: CurrentUser) -> str:
    now = int(time.time())
    claims = {**user.model_dump(), "iat": now, "exp": now + settings.access_token_ttl_seconds}
    return _encode(claims, settings.app_secret_key)


def current_user(authorization: Optional[str] = Header(default=None)) -> CurrentUser:
    """FastAPI dependency: the signed-in user, or 401 for every protected route."""
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Missing access token.")
    claims = _decode(authorization.split(" ", 1)[1].strip(), settings.app_secret_key)
    if claims is None or time.time() > int(claims.get("exp", 0)):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Access token invalid or expired.")
    return CurrentUser(username=claims["username"], display_name=claims["display_name"], is_admin=bool(claims.get("is_admin")))


def require_admin(authorization: Optional[str] = Header(default=None)) -> CurrentUser:
    """FastAPI dependency for the admin page: signed in AND an ATS admin."""
    user = current_user(authorization)
    if not user.is_admin:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only admins can manage the KIM address book.")
    return user

