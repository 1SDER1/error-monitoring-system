"""
JSON API для дашборда мониторинга.
Отдаёт данные в формате JSON (для fetch из шаблонов и внешних клиентов).
"""
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from sqlalchemy import func, case, and_
from datetime import datetime, timezone, timedelta

from app.core.db import get_db
from app.models.incident import Incident
from app.models.raw_error import RawError

router = APIRouter()


@router.get("/incidents")
async def list_incidents(
    stage: Optional[str] = None,
    status: Optional[str] = None,
    critical_only: bool = False,
    db: AsyncSession = Depends(get_db),
):
    """Список инцидентов с фильтрацией (JSON)."""
    stmt = select(Incident).order_by(Incident.last_seen.desc())

    if critical_only:
        stmt = stmt.where(Incident.priority == "critical")
    elif status:
        if status == "open":
            # Backward compat: ранние записи хранят "normal" вместо "open"
            stmt = stmt.where(Incident.status.in_(["open", "normal"]))
        else:
            stmt = stmt.where(Incident.status == status)

    if stage:
        # Подзапрос: найти incident_id, где есть raw_error с нужным stage
        sub = (
            select(RawError.incident_id)
            .where(RawError.business_context["stage"].astext == stage)
            .distinct()
            .subquery()
        )
        stmt = stmt.where(Incident.id.in_(select(sub.c.incident_id)))

    result = await db.execute(stmt)
    incidents = result.scalars().all()

    return [
        {
            "id": inc.id,
            "title": inc.title,
            "fingerprint": inc.fingerprint,
            "status": inc.status,
            "priority": inc.priority,
            "count": inc.count,
            "first_seen": inc.first_seen.isoformat() if inc.first_seen else None,
            "last_seen": inc.last_seen.isoformat() if inc.last_seen else None,
        }
        for inc in incidents
    ]


@router.get("/incidents/{incident_id}")
async def get_incident_detail(incident_id: int, db: AsyncSession = Depends(get_db)):
    """Детали инцидента с последними raw_errors (JSON)."""
    from sqlalchemy.orm import selectinload

    stmt = (
        select(Incident)
        .options(selectinload(Incident.raw_errors))
        .where(Incident.id == incident_id)
    )
    result = await db.execute(stmt)
    inc = result.scalar_one_or_none()

    if not inc:
        raise HTTPException(status_code=404, detail="Incident not found")

    errors_sorted = sorted(inc.raw_errors, key=lambda e: e.received_at, reverse=True)

    return {
        "id": inc.id,
        "title": inc.title,
        "fingerprint": inc.fingerprint,
        "status": inc.status,
        "priority": inc.priority,
        "count": inc.count,
        "first_seen": inc.first_seen.isoformat() if inc.first_seen else None,
        "last_seen": inc.last_seen.isoformat() if inc.last_seen else None,
        "raw_errors": [
            {
                "id": e.id,
                "error_message": e.error_message,
                "stack_trace": e.stack_trace,
                "business_context": e.business_context,
                "received_at": e.received_at.isoformat() if e.received_at else None,
            }
            for e in errors_sorted[:50]  # Ограничение для производительности
        ],
    }


@router.patch("/incidents/{incident_id}/status")
async def update_incident_status(
    incident_id: int,
    body: dict,
    db: AsyncSession = Depends(get_db),
):
    """Смена статуса инцидента (open / in_progress / resolved)."""
    new_status = body.get("status")
    allowed = {"open", "in_progress", "resolved"}
    if new_status not in allowed:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid status. Allowed: {', '.join(sorted(allowed))}",
        )

    stmt = select(Incident).where(Incident.id == incident_id)
    result = await db.execute(stmt)
    inc = result.scalar_one_or_none()

    if not inc:
        raise HTTPException(status_code=404, detail="Incident not found")

    inc.status = new_status
    await db.commit()
    await db.refresh(inc)

    return {"id": inc.id, "status": inc.status}


@router.get("/stats")
async def get_stats(db: AsyncSession = Depends(get_db)):
    """Агрегированная статистика по инцидентам."""
    now = datetime.now(timezone.utc)
    day_ago = now - timedelta(hours=24)

    # Одним запросом получаем все нужные агрегаты
    stmt = select(
        func.count(Incident.id).label("total"),
        func.sum(case((Incident.priority == "critical", 1), else_=0)).label("critical"),
        func.sum(
            case((Incident.status.in_(["open", "normal"]), 1), else_=0)
        ).label("open"),
        func.sum(case((Incident.status == "resolved", 1), else_=0)).label("resolved"),
        func.sum(case((Incident.status == "in_progress", 1), else_=0)).label(
            "in_progress"
        ),
        func.sum(case((Incident.last_seen >= day_ago, 1), else_=0)).label("last_24h"),
        func.coalesce(func.sum(Incident.count), 0).label("total_errors"),
    )
    result = await db.execute(stmt)
    row = result.one()

    return {
        "total_incidents": row.total or 0,
        "critical": row.critical or 0,
        "open": row.open or 0,
        "resolved": row.resolved or 0,
        "in_progress": row.in_progress or 0,
        "last_24h": row.last_24h or 0,
        "total_errors": row.total_errors or 0,
    }
