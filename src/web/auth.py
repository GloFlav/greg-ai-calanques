"""Basic auth optionnelle pour proteger le dashboard en mode serveur.

Active uniquement si DASHBOARD_PASSWORD est defini dans l'environnement.
Hash + comparaison en temps constant pour eviter timing attacks.
"""

import os
import secrets
import hashlib
import hmac
import logging
from fastapi import Request, HTTPException, status


logger = logging.getLogger("greg.auth")


def _hash_password(password: str, salt: str = "greg-ai-static-salt-v1") -> str:
    """PBKDF2-SHA256 avec salt fixe (volontaire pour comparaison deterministe)."""
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 50_000).hex()


def _timing_safe_equal(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode("utf-8"), b.encode("utf-8"))


def _expected_hash() -> str | None:
    pwd = os.getenv("DASHBOARD_PASSWORD")
    if not pwd:
        return None
    return _hash_password(pwd)


def is_auth_enabled() -> bool:
    return os.getenv("DASHBOARD_PASSWORD") is not None


def issue_token() -> str:
    """Genere un token de session simple (en memoire, perd a chaque restart)."""
    return secrets.token_urlsafe(32)


_SESSIONS: set[str] = set()


def create_session() -> str:
    token = issue_token()
    _SESSIONS.add(token)
    return token


def verify_session(token: str | None) -> bool:
    if not token:
        return False
    return token in _SESSIONS


def verify_password(provided: str) -> bool:
    expected = _expected_hash()
    if expected is None:
        logger.warning("verify_password appele mais DASHBOARD_PASSWORD non defini")
        return False
    return _timing_safe_equal(_hash_password(provided), expected)


async def require_session(request: Request):
    if not is_auth_enabled():
        return True
    token = request.cookies.get("greg_session")
    if not verify_session(token):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentification requise",
            headers={"Location": "/login"},
        )
    return True
