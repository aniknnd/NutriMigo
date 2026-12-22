from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.dependencies import AuthenticatedUser, get_current_user, get_request_id
from app.core.exceptions import AppError, BadRequestError, ConflictError, UnauthorizedError
from app.core.logging import get_logger
from app.core.permissions import Role
from app.core.rate_limiter import check_rate_limit
from app.core.responses import ok
from app.core.security import (
    create_access_token,
    generate_opaque_token,
    hash_password,
    hash_token,
    verify_password,
)
from app.database.session import get_db
from app.models.auth import (
    EmailVerificationToken,
    PasswordResetToken,
    RefreshToken,
    User,
    UserProfile,
    UserRole,
)
from app.schemas.auth import (
    ForgotPasswordRequest,
    LoginRequest,
    LogoutRequest,
    RefreshRequest,
    RegisterRequest,
    ResendVerificationRequest,
    ResetPasswordRequest,
    VerifyEmailRequest,
)
from app.services.audit import record_audit
from app.services.email import send_email

router = APIRouter(prefix="/auth", tags=["Authentication"])
logger = get_logger("auth")


def _serialize_user(user: User, roles: list[str]) -> dict:
    return {
        "id": str(user.id),
        "email": user.email,
        "is_active": user.is_active,
        "is_email_verified": user.is_email_verified,
        "status": user.status,
        "roles": roles,
        "created_at": user.created_at.isoformat(),
        "last_login_at": user.last_login_at.isoformat() if user.last_login_at else None,
    }


def _client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


async def _send_auth_email(
    *,
    to: str,
    subject: str,
    body: str,
    token_hint: str,
    purpose: str,
    request_id: str,
) -> None:
    try:
        await send_email(to=to, subject=subject, body=body, token_hint=token_hint)
    except AppError as exc:
        logger.error(
            "auth_email_delivery_failed",
            purpose=purpose,
            request_id=request_id,
            error_code=exc.code,
        )


@router.post("/register", status_code=status.HTTP_201_CREATED)
async def register(
    payload: RegisterRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    settings = get_settings()
    check_rate_limit(f"auth:register:{_client_ip(request)}", settings.auth_rate_limit_per_minute)
    request_id = get_request_id(request)
    email = payload.email.lower().strip()

    existing = await db.execute(select(User).where(User.email == email))
    if existing.scalar_one_or_none() is not None:
        raise ConflictError("An account with this email already exists.", code="EMAIL_EXISTS")

    user = User(
        email=email,
        password_hash=hash_password(payload.password),
        is_active=True,
        is_email_verified=False,
        status="active",
    )
    db.add(user)
    await db.flush()

    db.add(UserRole(user_id=user.id, role=Role.USER.value))
    db.add(
        UserProfile(
            user_id=user.id,
            display_name=payload.display_name,
            country=payload.country.upper() if payload.country else None,
            timezone=payload.timezone or "UTC",
        )
    )

    raw_verify_token = generate_opaque_token()
    db.add(
        EmailVerificationToken(
            user_id=user.id,
            token_hash=hash_token(raw_verify_token),
            expires_at=datetime.now(UTC) + timedelta(hours=settings.email_verification_expire_hours),
        )
    )

    await record_audit(
        db,
        action="auth.register",
        resource_type="user",
        actor_user_id=user.id,
        target_user_id=user.id,
        resource_id=str(user.id),
        request_id=request_id,
        ip_address=_client_ip(request),
    )
    await db.commit()
    await db.refresh(user)

    # Registration succeeded even if email delivery is not configured
    await _send_auth_email(
        to=email,
        subject="Verify your AI Health Companion email",
        body=f"Your verification token is: {raw_verify_token}",
        token_hint=raw_verify_token,
        purpose="email_verification",
        request_id=request_id,
    )

    return ok(
        {
            "user": _serialize_user(user, [Role.USER.value]),
            "verification_required": True,
        },
        request_id=request_id,
        status_code=201,
    )


@router.post("/verify-email")
async def verify_email(
    payload: VerifyEmailRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    request_id = get_request_id(request)
    token_hash = hash_token(payload.token)
    res = await db.execute(
        select(EmailVerificationToken).where(EmailVerificationToken.token_hash == token_hash)
    )
    record = res.scalar_one_or_none()
    if record is None or record.used_at is not None:
        raise BadRequestError("Invalid or already used verification token.", code="INVALID_TOKEN")
    expires_at = record.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=UTC)
    if expires_at < datetime.now(UTC):
        raise BadRequestError("Verification token has expired.", code="TOKEN_EXPIRED")

    record.used_at = datetime.now(UTC)
    user_res = await db.execute(select(User).where(User.id == record.user_id))
    user = user_res.scalar_one_or_none()
    if user is None:
        raise BadRequestError("User no longer exists.", code="INVALID_TOKEN")
    user.is_email_verified = True
    await record_audit(
        db,
        action="auth.verify_email",
        resource_type="user",
        actor_user_id=user.id,
        target_user_id=user.id,
        resource_id=str(user.id),
        request_id=request_id,
    )
    await db.commit()
    return ok({"verified": True}, request_id=request_id)


@router.post("/resend-verification")
async def resend_verification(
    payload: ResendVerificationRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    settings = get_settings()
    check_rate_limit(f"auth:resend:{_client_ip(request)}", settings.auth_rate_limit_per_minute)
    request_id = get_request_id(request)
    email = payload.email.lower().strip()
    res = await db.execute(select(User).where(User.email == email))
    user = res.scalar_one_or_none()
    if user is not None and not user.is_email_verified and user.is_active:
        raw_token = generate_opaque_token()
        db.add(
            EmailVerificationToken(
                user_id=user.id,
                token_hash=hash_token(raw_token),
                expires_at=datetime.now(UTC)
                + timedelta(hours=settings.email_verification_expire_hours),
            )
        )
        await db.commit()
        await _send_auth_email(
            to=email,
            subject="Verify your AI Health Companion email",
            body=f"Your verification token is: {raw_token}",
            token_hint=raw_token,
            purpose="email_verification",
            request_id=request_id,
        )
    return ok(
        {"message": "If the account exists and is unverified, a verification email has been sent."},
        request_id=request_id,
    )


@router.post("/login")
async def login(
    payload: LoginRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    settings = get_settings()
    ip = _client_ip(request)
    check_rate_limit(f"auth:login:{ip}", settings.auth_rate_limit_per_minute)
    request_id = get_request_id(request)
    email = payload.email.lower().strip()

    res = await db.execute(select(User).where(User.email == email))
    user = res.scalar_one_or_none()
    if user is None or not verify_password(payload.password, user.password_hash):
        raise UnauthorizedError("Invalid email or password.", code="INVALID_CREDENTIALS")
    if not user.is_active or user.status != "active":
        raise UnauthorizedError("Account is disabled or suspended.", code="ACCOUNT_DISABLED")

    roles_res = await db.execute(select(UserRole.role).where(UserRole.user_id == user.id))
    roles = list(roles_res.scalars().all()) or [Role.USER.value]

    access_token, access_exp = create_access_token(subject=str(user.id), roles=roles)
    raw_refresh = generate_opaque_token(48)
    family_id = uuid.uuid4()
    db.add(
        RefreshToken(
            user_id=user.id,
            token_hash=hash_token(raw_refresh),
            family_id=family_id,
            expires_at=datetime.now(UTC) + timedelta(days=settings.refresh_token_expire_days),
            user_agent=(request.headers.get("user-agent") or "")[:255],
            ip_address=ip,
        )
    )
    user.last_login_at = datetime.now(UTC)
    await record_audit(
        db,
        action="auth.login",
        resource_type="user",
        actor_user_id=user.id,
        target_user_id=user.id,
        resource_id=str(user.id),
        request_id=request_id,
        ip_address=ip,
    )
    await db.commit()

    return ok(
        {
            "access_token": access_token,
            "refresh_token": raw_refresh,
            "token_type": "bearer",
            "expires_at": access_exp.isoformat(),
            "user": _serialize_user(user, roles),
        },
        request_id=request_id,
    )


@router.post("/refresh")
async def refresh(
    payload: RefreshRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    settings = get_settings()
    request_id = get_request_id(request)
    token_hash = hash_token(payload.refresh_token)
    res = await db.execute(select(RefreshToken).where(RefreshToken.token_hash == token_hash))
    stored = res.scalar_one_or_none()
    if stored is None:
        raise UnauthorizedError("Invalid refresh token.", code="INVALID_REFRESH_TOKEN")

    now = datetime.now(UTC)
    if stored.revoked_at is not None:
        # Refresh token reuse detected: revoke the entire family
        await db.execute(
            update(RefreshToken)
            .where(RefreshToken.family_id == stored.family_id, RefreshToken.revoked_at.is_(None))
            .values(revoked_at=now)
        )
        await db.commit()
        raise UnauthorizedError("Refresh token has been revoked.", code="REFRESH_TOKEN_REVOKED")

    expires_at = stored.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=UTC)
    if expires_at < now:
        raise UnauthorizedError("Refresh token has expired.", code="REFRESH_TOKEN_EXPIRED")

    user_res = await db.execute(select(User).where(User.id == stored.user_id))
    user = user_res.scalar_one_or_none()
    if user is None or not user.is_active or user.status != "active":
        raise UnauthorizedError("User account is unavailable.", code="ACCOUNT_DISABLED")

    roles_res = await db.execute(select(UserRole.role).where(UserRole.user_id == user.id))
    roles = list(roles_res.scalars().all()) or [Role.USER.value]

    raw_new_refresh = generate_opaque_token(48)
    new_token = RefreshToken(
        user_id=user.id,
        token_hash=hash_token(raw_new_refresh),
        family_id=stored.family_id,
        expires_at=now + timedelta(days=settings.refresh_token_expire_days),
        user_agent=(request.headers.get("user-agent") or "")[:255],
        ip_address=_client_ip(request),
    )
    db.add(new_token)
    await db.flush()
    stored.revoked_at = now
    stored.replaced_by_id = new_token.id

    access_token, access_exp = create_access_token(subject=str(user.id), roles=roles)
    await db.commit()

    return ok(
        {
            "access_token": access_token,
            "refresh_token": raw_new_refresh,
            "token_type": "bearer",
            "expires_at": access_exp.isoformat(),
            "user": _serialize_user(user, roles),
        },
        request_id=request_id,
    )


@router.post("/logout")
async def logout(
    payload: LogoutRequest,
    request: Request,
    auth: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    request_id = get_request_id(request)
    if payload.refresh_token:
        token_hash = hash_token(payload.refresh_token)
        await db.execute(
            update(RefreshToken)
            .where(
                RefreshToken.token_hash == token_hash,
                RefreshToken.user_id == auth.id,
                RefreshToken.revoked_at.is_(None),
            )
            .values(revoked_at=datetime.now(UTC))
        )
        await db.commit()
    return ok({"logged_out": True}, request_id=request_id)


@router.post("/logout-all")
async def logout_all(
    request: Request,
    auth: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    request_id = get_request_id(request)
    await db.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == auth.id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=datetime.now(UTC))
    )
    await record_audit(
        db,
        action="auth.logout_all",
        resource_type="user",
        actor_user_id=auth.id,
        target_user_id=auth.id,
        resource_id=str(auth.id),
        request_id=request_id,
    )
    await db.commit()
    return ok({"logged_out_all": True}, request_id=request_id)


@router.post("/forgot-password")
async def forgot_password(
    payload: ForgotPasswordRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    settings = get_settings()
    check_rate_limit(f"auth:forgot:{_client_ip(request)}", settings.password_reset_rate_limit_per_minute)
    request_id = get_request_id(request)
    email = payload.email.lower().strip()
    res = await db.execute(select(User).where(User.email == email))
    user = res.scalar_one_or_none()
    if user is not None and user.is_active:
        roles_res = await db.execute(select(UserRole.role).where(UserRole.user_id == user.id))
        roles = list(roles_res.scalars().all())
        if Role.SUPER_ADMIN.value not in roles:
            raw_reset = generate_opaque_token()
            db.add(
                PasswordResetToken(
                    user_id=user.id,
                    token_hash=hash_token(raw_reset),
                    expires_at=datetime.now(UTC)
                    + timedelta(minutes=settings.password_reset_expire_minutes),
                )
            )
            await db.commit()
            await _send_auth_email(
                to=email,
                subject="Reset your AI Health Companion password",
                body=f"Your password reset token is: {raw_reset}",
                token_hint=raw_reset,
                purpose="password_reset",
                request_id=request_id,
            )
    # Always return identical message to prevent account enumeration
    return ok(
        {"message": "If an account exists for that email, password reset instructions have been sent."},
        request_id=request_id,
    )


@router.post("/reset-password")
async def reset_password(
    payload: ResetPasswordRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    request_id = get_request_id(request)
    token_hash = hash_token(payload.token)
    res = await db.execute(
        select(PasswordResetToken).where(PasswordResetToken.token_hash == token_hash)
    )
    record = res.scalar_one_or_none()
    if record is None or record.used_at is not None:
        raise BadRequestError("Invalid or already used password reset token.", code="INVALID_TOKEN")
    expires_at = record.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=UTC)
    if expires_at < datetime.now(UTC):
        raise BadRequestError("Password reset token has expired.", code="TOKEN_EXPIRED")

    user_res = await db.execute(select(User).where(User.id == record.user_id))
    user = user_res.scalar_one_or_none()
    if user is None:
        raise BadRequestError("User account not found.", code="INVALID_TOKEN")
    roles_res = await db.execute(select(UserRole.role).where(UserRole.user_id == user.id))
    if Role.SUPER_ADMIN.value in roles_res.scalars().all():
        raise BadRequestError("Invalid or already used password reset token.", code="INVALID_TOKEN")

    user.password_hash = hash_password(payload.new_password)
    record.used_at = datetime.now(UTC)
    # Revoke all existing refresh tokens on password reset
    await db.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == user.id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=datetime.now(UTC))
    )
    await record_audit(
        db,
        action="auth.reset_password",
        resource_type="user",
        actor_user_id=user.id,
        target_user_id=user.id,
        resource_id=str(user.id),
        request_id=request_id,
    )
    await db.commit()
    return ok({"password_reset": True}, request_id=request_id)


@router.get("/me")
async def me(
    request: Request,
    auth: AuthenticatedUser = Depends(get_current_user),
):
    request_id = get_request_id(request)
    return ok(_serialize_user(auth.user, auth.roles), request_id=request_id)


@router.delete("/account", status_code=status.HTTP_204_NO_CONTENT)
async def delete_account(
    request: Request,
    auth: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    request_id = get_request_id(request)
    await record_audit(
        db,
        action="auth.delete_account",
        resource_type="user",
        actor_user_id=auth.id,
        target_user_id=auth.id,
        resource_id=str(auth.id),
        request_id=request_id,
    )
    await db.delete(auth.user)
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
