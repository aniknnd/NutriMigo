from __future__ import annotations

import pytest
from pydantic import SecretStr, ValidationError
from sqlalchemy import select

from app.core.config import Settings
from app.core.permissions import Role
from app.database.session import get_session_factory
from app.models.auth import UserRole
from app.services.admin_bootstrap import bootstrap_admin_user


@pytest.mark.asyncio
async def test_bootstrap_creates_and_reuses_super_admin():
    settings = Settings(
        app_env="test",
        admin_username="admin",
        admin_email="admin-bootstrap@example.com",
        admin_password=SecretStr("a-long-test-admin-password-2026"),
    )
    factory = get_session_factory()
    async with factory() as db:
        user = await bootstrap_admin_user(db, settings)
        await db.commit()
        user_id = user.id

        updated_user = await bootstrap_admin_user(db, settings)
        await db.commit()

        roles = (
            await db.execute(select(UserRole.role).where(UserRole.user_id == user_id))
        ).scalars().all()
        assert updated_user.id == user_id
        assert Role.SUPER_ADMIN.value in roles


def test_admin_bootstrap_rejects_weak_password():
    with pytest.raises(ValidationError, match="at least 16 characters"):
        Settings(app_env="test", admin_password=SecretStr("123"))

    with pytest.raises(ValidationError, match="valid email"):
        Settings(app_env="test", admin_email="not-an-email")
