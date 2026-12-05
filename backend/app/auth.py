"""Single-user password login with a signed session cookie.

Mutating requests must also send the X-Dashboard header, which a cross-site
form post cannot set, so the SameSite cookie is not the only CSRF guard.
With DASH_AUTH=off (LAN-only installs) the header check is the only guard,
and it still stops other sites from driving the controls through your browser.
"""
import hashlib
import hmac
import secrets

from fastapi import HTTPException, Request
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

COOKIE = "dash_session"
MAX_AGE = 30 * 24 * 3600


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)
    return f"scrypt${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, salt_hex, digest_hex = stored.split("$")
    except ValueError:
        return False
    if scheme != "scrypt":
        return False
    digest = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt_hex), n=2**14, r=8, p=1)
    return hmac.compare_digest(digest.hex(), digest_hex)


class Sessions:
    def __init__(self, secret_key: str):
        self._s = URLSafeTimedSerializer(secret_key, salt="dash-session")

    def issue(self) -> str:
        return self._s.dumps({"u": "owner"})

    def valid(self, token: str | None) -> bool:
        if not token:
            return False
        try:
            self._s.loads(token, max_age=MAX_AGE)
            return True
        except (BadSignature, SignatureExpired):
            return False


def require_session(request: Request) -> None:
    if request.app.state.settings.auth_enabled:
        sessions: Sessions = request.app.state.sessions
        if not sessions.valid(request.cookies.get(COOKIE)):
            raise HTTPException(401, "login required")
    if request.method not in ("GET", "HEAD") and request.headers.get("x-dashboard") != "1":
        raise HTTPException(403, "missing X-Dashboard header")
