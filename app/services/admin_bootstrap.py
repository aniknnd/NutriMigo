from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.permissions import Role
from app.core.security import hash_password
from app.models.auth import User, UserProfile, UserRole
from app.services.audit import record_audit


async def bootstrap_admin_user(db: AsyncSession, settings: Settings) -> User:
    username = settings.admin_username.strip()
    if not username:
        raise ValueError("ADMIN_USERNAME cannot be empty.")
    if settings.admin_password is None:
        raise ValueError("Set ADMIN_PASSWORD in .env before bootstrapping the administrator.")
    password = settings.admin_password.get_secret_value()
    if len(password) < 16:
        raise ValueError("ADMIN_PASSWORD must contain at least 16 characters.")

    email = settings.resolved_admin_email
    result = await db.execute(select(User).where(User.email == email))
    user = result.scalar_one_or_none()

    if user is None:
        existing_admins = await db.execute(
            select(User)
            .join(UserRole, UserRole.user_id == User.id)
            .join(UserProfile, UserProfile.user_id == User.id)
            .where(
                UserRole.role == Role.SUPER_ADMIN.value,
                UserProfile.display_name == username,
            )
        )
        matches = list(existing_admins.scalars().unique().all())
        if len(matches) > 1:
            raise ValueError("More than one super-admin matches ADMIN_USERNAME.")
        if matches:
            user = matches[0]
            user.email = email

    created = user is None
    if user is None:
        user = User(
            email=email,
            password_hash=hash_password(password),
            is_active=True,
            is_email_verified=True,
            status="active",
        )
        db.add(user)
        await db.flush()
        db.add(UserRole(user_id=user.id, role=Role.SUPER_ADMIN.value))
        db.add(UserProfile(user_id=user.id, display_name=username))
    else:
        roles = await db.execute(select(UserRole.role).where(UserRole.user_id == user.id))
        if Role.SUPER_ADMIN.value not in roles.scalars().all():
            raise ValueError(
                f"Refusing to grant super-admin to existing non-admin account {email}."
            )
        user.password_hash = hash_password(password)
        user.is_active = True
        user.is_email_verified = True
        user.status = "active"
        profile = (
            await db.execute(select(UserProfile).where(UserProfile.user_id == user.id))
        ).scalar_one_or_none()
        if profile is None:
            db.add(UserProfile(user_id=user.id, display_name=username))
        else:
            profile.display_name = username

    await db.flush()
    if created:
        await record_audit(
            db,
            action="admin.bootstrap",
            resource_type="user",
            actor_user_id=user.id,
            target_user_id=user.id,
            resource_id=str(user.id),
            details={"username": username},
        )
    return user
