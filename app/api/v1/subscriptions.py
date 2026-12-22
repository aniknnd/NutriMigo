from __future__ import annotations

import base64
import json
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Header, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.dependencies import AuthenticatedUser, get_current_user, get_request_id
from app.core.exceptions import BadRequestError, IntegrationNotConfiguredError, UnauthorizedError
from app.core.responses import ok
from app.core.security import hash_token
from app.database.session import get_db
from app.models.subscription import (
    EntitlementHistory,
    PurchaseEvent,
    Subscription,
    SubscriptionEvent,
    SubscriptionProduct,
)
from app.subscriptions.google_play import GooglePlayClient

router = APIRouter(prefix="/subscriptions", tags=["Subscriptions"])

FREE_ENTITLEMENTS = ["meal_diary", "manual_food_search", "health_tracking", "basic_reports"]


class VerifyPurchaseRequest(BaseModel):
    product_id: str = Field(min_length=1, max_length=128)
    purchase_token: str = Field(min_length=10, max_length=1024)
    idempotency_key: str | None = Field(default=None, max_length=160)


class RestorePurchaseRequest(BaseModel):
    purchase_tokens: list[str] = Field(min_length=1, max_length=10)


class RTDNMessageBody(BaseModel):
    data: str
    messageId: str | None = None


class RTDNWebhookRequest(BaseModel):
    message: RTDNMessageBody
    subscription: str | None = None


@router.get("/products")
async def list_products(
    request: Request,
    auth: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(
        select(SubscriptionProduct)
        .where(SubscriptionProduct.is_active.is_(True))
        .order_by(SubscriptionProduct.price_usd.asc())
    )
    products = [
        {
            "product_id": p.product_id,
            "base_plan_id": p.base_plan_id,
            "name": p.name,
            "description": p.description,
            "tier": p.tier,
            "billing_period": p.billing_period,
            "price_usd": float(p.price_usd),
            "entitlements": p.entitlements or [],
        }
        for p in res.scalars().all()
    ]
    return ok(products, request_id=get_request_id(request))


@router.get("/status")
async def get_subscription_status(
    request: Request,
    auth: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(
        select(Subscription)
        .where(Subscription.user_id == auth.id)
        .order_by(Subscription.updated_at.desc())
        .limit(1)
    )
    sub = res.scalar_one_or_none()
    if sub is None:
        return ok(
            {
                "tier": "free",
                "status": "free",
                "auto_renewing": False,
                "entitlements": FREE_ENTITLEMENTS,
                "google_play_configured": get_settings().google_play_configured,
            },
            request_id=get_request_id(request),
        )

    ent_res = await db.execute(
        select(EntitlementHistory).where(
            EntitlementHistory.user_id == auth.id, EntitlementHistory.granted.is_(True)
        )
    )
    entitlements = sorted(
        set(FREE_ENTITLEMENTS) | {e.entitlement for e in ent_res.scalars().all()}
    )
    return ok(
        {
            "id": str(sub.id),
            "product_id": sub.product_id,
            "tier": sub.tier,
            "status": sub.status,
            "auto_renewing": sub.auto_renewing,
            "expires_at": sub.expires_at.isoformat() if sub.expires_at else None,
            "entitlements": entitlements if sub.status in ("active", "grace_period") else FREE_ENTITLEMENTS,
            "google_play_configured": get_settings().google_play_configured,
        },
        request_id=get_request_id(request),
    )


@router.post("/verify")
async def verify_purchase(
    payload: VerifyPurchaseRequest,
    request: Request,
    auth: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    request_id = get_request_id(request)
    token_hash = hash_token(payload.purchase_token)
    idem_key = payload.idempotency_key or f"verify:{token_hash}:{payload.product_id}"

    # Check idempotency record
    existing_evt = await db.execute(
        select(PurchaseEvent).where(PurchaseEvent.idempotency_key == idem_key)
    )
    if existing_evt.scalar_one_or_none() is not None:
        return ok(
            {"already_processed": True, "idempotency_key": idem_key},
            request_id=request_id,
        )

    gp = GooglePlayClient()
    if not gp.is_configured:
        # Record failed verification attempt without ever granting Premium
        db.add(
            PurchaseEvent(
                user_id=auth.id,
                provider="google_play",
                event_type="verify_attempt",
                idempotency_key=f"unconfigured:{idem_key}:{datetime.now(UTC).timestamp()}",
                purchase_token_hash=token_hash,
                verification_status="not_configured",
                payload_sanitized={"product_id": payload.product_id},
            )
        )
        await db.commit()
        raise IntegrationNotConfiguredError(
            "Google Play Developer API",
            message=(
                "Live Google Play purchase verification is not configured. "
                "Premium entitlements were NOT granted."
            ),
        )

    raw_v2 = await gp.get_subscription_v2(payload.purchase_token)
    state_str = raw_v2.get("subscriptionState", "SUBSCRIPTION_STATE_UNSPECIFIED")
    status_val, grants_premium = gp.map_google_state(state_str)
    expires_at = gp.parse_expiry(raw_v2)

    sub_res = await db.execute(
        select(Subscription).where(Subscription.purchase_token_hash == token_hash)
    )
    sub = sub_res.scalar_one_or_none()
    prev_status = sub.status if sub else None
    if sub is None:
        sub = Subscription(
            user_id=auth.id,
            product_id=payload.product_id,
            purchase_token_hash=token_hash,
            status=status_val,
            tier="premium" if grants_premium else "free",
            expires_at=expires_at,
            latest_raw_state=raw_v2,
        )
        db.add(sub)
        await db.flush()
    else:
        sub.status = status_val
        sub.tier = "premium" if grants_premium else "free"
        sub.expires_at = expires_at
        sub.latest_raw_state = raw_v2

    db.add(
        PurchaseEvent(
            user_id=auth.id,
            subscription_id=sub.id,
            provider="google_play",
            event_type="verify",
            idempotency_key=idem_key,
            purchase_token_hash=token_hash,
            verification_status="verified",
            payload_sanitized={"product_id": payload.product_id, "google_state": state_str},
        )
    )
    db.add(
        SubscriptionEvent(
            subscription_id=sub.id,
            event_type="verify",
            previous_status=prev_status,
            new_status=status_val,
            metadata_json={"google_state": state_str},
        )
    )
    await db.commit()
    return ok(
        {
            "subscription_id": str(sub.id),
            "status": sub.status,
            "tier": sub.tier,
            "expires_at": expires_at.isoformat() if expires_at else None,
        },
        request_id=request_id,
    )


@router.post("/restore")
async def restore_purchases(
    payload: RestorePurchaseRequest,
    request: Request,
    auth: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    gp = GooglePlayClient()
    if not gp.is_configured:
        raise IntegrationNotConfiguredError(
            "Google Play Developer API",
            message="Live Google Play purchase restore requires configured Google Play credentials.",
        )
    restored = []
    for tok in payload.purchase_tokens:
        raw_v2 = await gp.get_subscription_v2(tok)
        state_str = raw_v2.get("subscriptionState", "SUBSCRIPTION_STATE_UNSPECIFIED")
        status_val, grants_premium = gp.map_google_state(state_str)
        restored.append({"status": status_val, "grants_premium": grants_premium})
    return ok({"restored": restored}, request_id=get_request_id(request))


@router.post("/webhooks/google-play/rtdn")
async def google_play_rtdn_webhook(
    payload: RTDNWebhookRequest,
    request: Request,
    x_rtdn_token: str | None = Header(default=None, alias="X-RTDN-Token"),
    db: AsyncSession = Depends(get_db),
):
    settings = get_settings()
    if not settings.google_play_rtdn_verification_token:
        raise UnauthorizedError(
            "RTDN webhook verification token is not configured.",
            code="WEBHOOK_NOT_CONFIGURED",
        )
    if x_rtdn_token != settings.google_play_rtdn_verification_token:
        raise UnauthorizedError("Invalid webhook verification token.", code="INVALID_WEBHOOK_TOKEN")

    try:
        decoded = json.loads(base64.b64decode(payload.message.data).decode("utf-8"))
    except Exception as exc:
        raise BadRequestError("Malformed RTDN Pub/Sub payload.", code="INVALID_RTDN_PAYLOAD") from exc

    ext_id = payload.message.messageId
    if ext_id:
        dup = await db.execute(
            select(SubscriptionEvent).where(SubscriptionEvent.external_event_id == ext_id)
        )
        if dup.scalar_one_or_none() is not None:
            return ok({"duplicate_ignored": True}, request_id=get_request_id(request))

    db.add(
        SubscriptionEvent(
            event_type="rtdn_received",
            external_event_id=ext_id,
            new_status="pending_reconciliation",
            metadata_json={
                "packageName": decoded.get("packageName"),
                "eventTimeMillis": decoded.get("eventTimeMillis"),
            },
        )
    )
    await db.commit()
    return ok({"received": True}, request_id=get_request_id(request))
