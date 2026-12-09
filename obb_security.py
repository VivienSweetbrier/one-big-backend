# SPDX-License-Identifier: AGPL-3.0-or-later
"""One Big Backend — Shared Security, CSRF, Secret-Key & SQLite WAL Helpers (`obb_security.py`).

Provides zero-dependency hardening primitives shared across all OBB Flask services:
- Fail-safe ephemeral `OBB_SECRET` fallback (never a hardcoded public string).
- Hardened session cookie flags (`HttpOnly`, `SameSite=Lax`, optional `Secure`).
- Zero-JS synchronizer-token CSRF protection (`_csrf_token` / `X-CSRF-Token`) compatible
  with `script-src 'none'` CSP and auto-injected into HTML `<form method="post">` tags.
- SQLite WAL + busy-timeout + foreign-key connection configuration.
"""

from __future__ import annotations

import hmac
import os
import re
import secrets
import sqlite3
import sys
from flask import abort, request, session
from markupsafe import Markup

_POST_FORM_RE = re.compile(
    r"(<form\b[^>]*\bmethod\s*=\s*['\"]?post['\"]?[^>]*>)",
    re.IGNORECASE,
)


def resolve_secret_key(service_name: str = "obb") -> str:
    """Return `OBB_SECRET` from environment or generate an ephemeral random key with warning."""
    env_key = os.environ.get("OBB_SECRET", "").strip()
    if env_key:
        return env_key
    ephemeral = secrets.token_hex(32)
    print(
        f"WARNING [{service_name}]: OBB_SECRET is not set — generated an ephemeral "
        "random session key for this process. Set OBB_SECRET in production so "
        "multi-worker sessions remain valid across workers and restarts.",
        file=sys.stderr,
    )
    return ephemeral


def configure_session_cookies(app) -> None:
    """Apply baseline hardened session cookie attributes."""
    app.config["SESSION_COOKIE_HTTPONLY"] = True
    app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
    app.config["SESSION_COOKIE_SECURE"] = os.environ.get("OBB_COOKIE_SECURE", "0") == "1"


def configure_sqlite_wal(conn: sqlite3.Connection) -> sqlite3.Connection:
    """Enable WAL journaling, normal sync, 30s busy timeout, and foreign keys."""
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA synchronous = NORMAL")
    conn.execute("PRAGMA busy_timeout = 30000")
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def get_csrf_token() -> str:
    """Retrieve or lazily create the per-session CSRF synchronizer token."""
    token = session.get("_csrf_token")
    if not token:
        token = secrets.token_urlsafe(32)
        session["_csrf_token"] = token
    return token


def csrf_hidden_input() -> Markup:
    """Return an HTML hidden input tag carrying the active session CSRF token."""
    return Markup(f'<input type="hidden" name="_csrf_token" value="{get_csrf_token()}">')


def _csrf_is_active(app) -> bool:
    """Active by default in production; disabled only when explicitly configured or under legacy TESTING."""
    explicit = app.config.get("CSRF_ENABLED")
    if explicit is not None:
        return bool(explicit)
    if os.environ.get("OBB_DISABLE_CSRF", "0") == "1":
        return False
    return not bool(app.config.get("TESTING", False))


def install_csrf_protection(app) -> None:
    """Attach zero-JS CSRF token verification & HTML form injection to a Flask app."""
    app.jinja_env.globals["csrf_token"] = get_csrf_token
    app.jinja_env.globals["csrf_input"] = csrf_hidden_input

    @app.before_request
    def _verify_csrf_token():
        if not _csrf_is_active(app):
            return None
        if request.method not in ("POST", "PUT", "PATCH", "DELETE"):
            return None
        expected = session.get("_csrf_token")
        provided = (
            request.form.get("_csrf_token")
            or request.headers.get("X-CSRF-Token")
            or request.headers.get("X-CSRFToken")
            or ""
        )
        if not expected or not provided or not hmac.compare_digest(str(expected), str(provided)):
            abort(403)
        return None

    @app.after_request
    def _inject_csrf_into_post_forms(response):
        if (
            response.status_code < 400
            and response.mimetype == "text/html"
            and not response.direct_passthrough
        ):
            try:
                html_text = response.get_data(as_text=True)
            except Exception:
                return response
            if _POST_FORM_RE.search(html_text):
                token = get_csrf_token()
                hidden = f'<input type="hidden" name="_csrf_token" value="{token}">'

                def _add_token(match: re.Match) -> str:
                    tag = match.group(1)
                    after = html_text[match.end() : match.end() + 120]
                    if 'name="_csrf_token"' in after or "name='_csrf_token'" in after:
                        return tag
                    return tag + hidden

                updated = _POST_FORM_RE.sub(_add_token, html_text)
                if updated != html_text:
                    response.set_data(updated)
        return response
