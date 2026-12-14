"""CSRF double-submit cookie pattern.

Chaque session recoit un token CSRF cote cookie + cote header. Les writes
doivent presenter les deux et ils doivent matcher (comparison timing-safe).
"""

import secrets
import hmac
from fastapi import Request, HTTPException, status


CSRF_COOKIE_NAME = "greg_csrf"
CSRF_HEADER_NAME = "x-greg-csrf"


def new_token() -> str:
    return secrets.token_urlsafe(32)


def verify(request: Request) -> None:
    cookie_token = request.cookies.get(CSRF_COOKIE_NAME)
    header_token = request.headers.get(CSRF_HEADER_NAME)
    if not cookie_token or not header_token:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="CSRF token manquant",
        )
    if not hmac.compare_digest(cookie_token.encode("utf-8"), header_token.encode("utf-8")):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="CSRF token invalide",
        )
