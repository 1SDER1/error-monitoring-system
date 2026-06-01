from typing import Optional
from fastapi import APIRouter, Request, Depends
from fastapi.templating import Jinja2Templates
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from app.core.db import get_db
from app.models.incident import Incident
from app.models.raw_error import RawError
from sqlalchemy.orm import selectinload

router = APIRouter()
templates = Jinja2Templates(directory="templates")

@router.get("/dashboard")
async def get_dashboard(request: Request, stage: Optional[str] = None, critical_only: bool = False, db: AsyncSession = Depends(get_db)):
    stmt = select(Incident).order_by(Incident.last_seen.desc())
    
    if critical_only:
        stmt = stmt.where(Incident.priority == "critical")
        
    if stage:
        stmt = stmt.join(Incident.raw_errors).where(RawError.business_context['stage'].astext == stage).distinct()
        
    result = await db.execute(stmt)
    incidents = result.scalars().all()

    return templates.TemplateResponse(
        "dashboard.html", 
        {"request": request, "incidents": incidents, "stage": stage, "critical_only": critical_only}
    )

@router.get("/incident/{incident_id}")
async def get_incident(request: Request, incident_id: int, db: AsyncSession = Depends(get_db)):
    stmt = select(Incident).options(selectinload(Incident.raw_errors)).where(Incident.id == incident_id)
    result = await db.execute(stmt)
    incident = result.scalar_one_or_none()
    
    return templates.TemplateResponse(
        "incident.html", 
        {"request": request, "incident": incident}
    )

@router.get("/rules/manage")
async def get_rules_page(request: Request):
    return templates.TemplateResponse(
        "rules.html",
        {"request": request}
    )
