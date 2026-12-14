"""Feature #19: SMS keyword handling and one-click email unsubscribe.

Keywords follow the CTIA / Twilio defaults plus the words the FCC lists as a
"reasonable means" of revoking consent (47 CFR 64.1200(a)(10)): stop, quit,
end, revoke, opt out, cancel, unsubscribe. A message counts as a keyword only
when the whole message is the keyword, the same rule Twilio applies.

Unsubscribe tokens use the same format in all four backends, so a link sent by
one backend is honored by any of them.
"""
import base64
import hashlib
import hmac
import os
import re
from typing import Optional
from urllib.parse import quote

OPT_OUT = "OPT_OUT"
OPT_IN = "OPT_IN"

_OPT_OUT_KEYWORDS = {
    "STOP", "STOPALL", "UNSUBSCRIBE", "CANCEL", "END", "QUIT", "REVOKE", "OPTOUT", "OPT OUT",
}
_OPT_IN_KEYWORDS = {"START", "UNSTOP", "YES"}


def classify_sms_keyword(body) -> Optional[str]:
    if not isinstance(body, str):
        return None
    normalized = re.sub(r"[.!?]+$", "", body.strip())
    normalized = re.sub(r"[\s-]+", " ", normalized).upper()
    if normalized in _OPT_OUT_KEYWORDS:
        return OPT_OUT
    if normalized in _OPT_IN_KEYWORDS:
        return OPT_IN
    return None


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(data: str) -> bytes:
    return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4))


def _sign(payload: str, secret: str) -> str:
    digest = hmac.new(secret.encode(), f"unsubscribe:{payload}".encode(), hashlib.sha256).digest()
    return _b64url(digest)


def sign_unsubscribe_token(customer_id: str) -> Optional[str]:
    """Stateless token: base64url(customer_id).hmac. None when no secret is configured."""
    secret = os.environ.get("UNSUBSCRIBE_SECRET")
    if not secret:
        return None
    payload = _b64url(str(customer_id).encode())
    return f"{payload}.{_sign(payload, secret)}"


def verify_unsubscribe_token(token) -> Optional[str]:
    """Returns the customer id the token was issued for, or None if it is invalid."""
    secret = os.environ.get("UNSUBSCRIBE_SECRET")
    if not secret or not isinstance(token, str):
        return None
    parts = token.split(".")
    if len(parts) != 2 or not parts[0] or not parts[1]:
        return None
    payload, signature = parts
    if not hmac.compare_digest(_sign(payload, secret), signature):
        return None
    try:
        customer_id = _b64url_decode(payload).decode()
    except Exception:
        return None
    return customer_id or None


def build_unsubscribe_url(customer_id: str) -> Optional[str]:
    """Public one-click unsubscribe URL, or None when PUBLIC_API_URL / UNSUBSCRIBE_SECRET are unset."""
    base = os.environ.get("PUBLIC_API_URL")
    token = sign_unsubscribe_token(customer_id)
    if not base or not token:
        return None
    return f"{base.rstrip('/')}/api/v1/public/unsubscribe?token={quote(token, safe='')}"


def list_unsubscribe_headers(customer_id: str) -> Optional[dict]:
    """RFC 2369 / RFC 8058 headers that let mail clients show a one-click unsubscribe button."""
    url = build_unsubscribe_url(customer_id)
    if not url:
        return None
    return {
        "List-Unsubscribe": f"<{url}>",
        "List-Unsubscribe-Post": "List-Unsubscribe=One-Click",
    }
