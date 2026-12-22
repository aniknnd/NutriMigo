from __future__ import annotations

import uuid
from collections.abc import Callable
from dataclasses import dataclass

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ForbiddenError, UnauthorizedError
from app.core.permissions import Permission, has_permission
from app.core.security import decode_access_token
from app.database.session import get_db
from app.models.auth import User, UserRole

bearer_scheme = HTTPBearer(auto_error=False)


@dataclass
class AuthenticatedUser:
    user: User
    roles: list[str]

    @property
    def id(self) -> uuid.UUID:
        return self.user.id


def get_request_id(request: Request) -> str:
    return getattr(request.state, "request_id", str(uuid.uuid4()))


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db),
) -> AuthenticatedUser:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise UnauthorizedError("Missing or invalid Authorization header")
    payload = decode_access_token(credentials.credentials)
    sub = payload.get("sub")
    if not sub:
        raise UnauthorizedError("Invalid token subject")
    try:
        user_id = uuid.UUID(str(sub))
    except ValueError as exc:
        raise UnauthorizedError("Invalid token subject") from exc

    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if user is None or not user.is_active or user.status != "active":
        raise UnauthorizedError("User account is unavailable or inactive")

    roles_res = await db.execute(select(UserRole.role).where(UserRole.user_id == user.id))
    roles = list(roles_res.scalars().all()) or ["user"]
    return AuthenticatedUser(user=user, roles=roles)


def require_permission(permission: Permission) -> Callable:
    async def _checker(
        auth: AuthenticatedUser = Depends(get_current_user),
    ) -> AuthenticatedUser:
        if not has_permission(auth.roles, permission):
            raise ForbiddenError(f"Missing required permission: {permission.value}")
        return auth

    return _checker
