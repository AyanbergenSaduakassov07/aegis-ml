"""API-key authentication. Phase 1 stand-in for OIDC (Phase 6).

Keys are 32 random bytes (urlsafe); only their SHA-256 is stored. A fast hash is
appropriate for high-entropy random tokens (no dictionary attack surface).
"""

import hashlib
import secrets
import uuid
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Header
from sqlalchemy import select
from sqlalchemy.orm import Session

from aegis.db import get_session
from aegis.errors import AegisError, Forbidden
from aegis.models import User

KEY_PREFIX = "aegis_"


class Unauthorized(AegisError):
    status_code = 401


@dataclass(frozen=True)
class Principal:
    user_id: uuid.UUID
    org_id: uuid.UUID
    role: str

    def require_role(self, *roles: str) -> None:
        if self.role not in roles:
            raise Forbidden(f"role '{self.role}' cannot perform this action")


def new_api_key() -> tuple[str, str]:
    key = KEY_PREFIX + secrets.token_urlsafe(32)
    return key, hash_key(key)


def hash_key(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


def get_principal(
    session: Annotated[Session, Depends(get_session)],
    authorization: Annotated[str | None, Header()] = None,
) -> Principal:
    if not authorization or not authorization.startswith("Bearer "):
        raise Unauthorized("missing bearer token")
    user = session.scalar(
        select(User).where(
            User.api_key_hash == hash_key(authorization.removeprefix("Bearer "))
        )
    )
    if user is None:
        raise Unauthorized("invalid API key")
    return Principal(user_id=user.id, org_id=user.org_id, role=user.role)


CurrentPrincipal = Annotated[Principal, Depends(get_principal)]
