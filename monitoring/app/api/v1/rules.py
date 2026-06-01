"""
JSON API для управления бизнес-правилами приоритезации.
Позволяет администратору настраивать, какие этапы документооборота
считаются критическими и с каким весом.
"""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from app.core.db import get_db
from app.models.business_rule import BusinessRule

router = APIRouter()


@router.get("/rules")
async def list_rules(db: AsyncSession = Depends(get_db)):
    """Список всех бизнес-правил."""
    result = await db.execute(
        select(BusinessRule).order_by(BusinessRule.id)
    )
    rules = result.scalars().all()
    return [
        {
            "id": r.id,
            "rule_name": r.rule_name,
            "application_id": r.application_id,
            "conditions": r.conditions,
        }
        for r in rules
    ]


@router.post("/rules", status_code=201)
async def create_rule(body: dict, db: AsyncSession = Depends(get_db)):
    """Создание нового бизнес-правила."""
    rule_name = body.get("rule_name", "").strip()
    stage = body.get("stage", "").strip()
    priority = body.get("priority", "critical").strip()

    if not rule_name or not stage:
        raise HTTPException(status_code=400, detail="rule_name и stage обязательны")

    rule = BusinessRule(
        application_id=body.get("application_id", 1),
        rule_name=rule_name,
        conditions={"stage": stage, "priority": priority},
    )
    db.add(rule)
    await db.commit()
    await db.refresh(rule)

    return {
        "id": rule.id,
        "rule_name": rule.rule_name,
        "conditions": rule.conditions,
    }


@router.delete("/rules/{rule_id}")
async def delete_rule(rule_id: int, db: AsyncSession = Depends(get_db)):
    """Удаление бизнес-правила."""
    result = await db.execute(
        select(BusinessRule).where(BusinessRule.id == rule_id)
    )
    rule = result.scalar_one_or_none()
    if not rule:
        raise HTTPException(status_code=404, detail="Правило не найдено")

    await db.delete(rule)
    await db.commit()
    return {"status": "deleted", "id": rule_id}
