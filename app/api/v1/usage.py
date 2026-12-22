from __future__ import annotations

from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, Request
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.dependencies import AuthenticatedUser, get_current_user, get_request_id
from app.core.responses import ok
from app.database.session import get_db
from app.models.ai import AIUsageLog

router = APIRouter(prefix="/usage", tags=["AI Usage"])


@router.get("/summary")
async def usage_summary(
    request: Request,
    auth: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    settings = get_settings()
    now = datetime.now(UTC)
    day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    month_start = now - timedelta(days=30)

    daily_res = await db.execute(
        select(func.count(AIUsageLog.id)).where(
            AIUsageLog.user_id == auth.id, AIUsageLog.created_at >= day_start
        )
    )
    monthly_res = await db.execute(
        select(
            func.count(AIUsageLog.id),
            func.coalesce(func.sum(AIUsageLog.input_tokens), 0),
            func.coalesce(func.sum(AIUsageLog.output_tokens), 0),
            func.coalesce(func.sum(AIUsageLog.estimated_cost_usd), 0),
        ).where(AIUsageLog.user_id == auth.id, AIUsageLog.created_at >= month_start)
    )
    m_count, m_in, m_out, m_cost = monthly_res.one()

    return ok(
        {
            "daily_requests": int(daily_res.scalar_one()),
            "daily_limit_free": settings.openrouter_daily_user_limit_free,
            "daily_limit_premium": settings.openrouter_daily_user_limit_premium,
            "monthly_requests": int(m_count),
            "monthly_input_tokens": int(m_in),
            "monthly_output_tokens": int(m_out),
            "monthly_estimated_cost_usd": float(m_cost),
            "cost_is_estimate": True,
        },
        request_id=get_request_id(request),
    )


@router.get("/history")
async def usage_history(
    request: Request,
    auth: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(
        select(AIUsageLog)
        .where(AIUsageLog.user_id == auth.id)
        .order_by(AIUsageLog.created_at.desc())
        .limit(100)
    )
    items = [
        {
            "id": str(u.id),
            "provider": u.provider,
            "model": u.model,
            "feature": u.feature,
            "input_tokens": u.input_tokens,
            "output_tokens": u.output_tokens,
            "image_count": u.image_count,
            "estimated_cost_usd": float(u.estimated_cost_usd),
            "cost_is_estimate": u.cost_is_estimate,
            "status": u.status,
            "created_at": u.created_at.isoformat(),
        }
        for u in res.scalars().all()
    ]
    return ok(items, request_id=get_request_id(request))
