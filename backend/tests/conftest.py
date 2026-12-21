"""Test setup: fixed test secrets (set before the app reads its settings)."""

import os

os.environ.setdefault("SSO_SECRET", "test-sso-secret-0123456789abcdefghijklmnop")
os.environ.setdefault("APP_SECRET_KEY", "test-app-secret-0123456789abcdefghijklmnop")
