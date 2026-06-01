"""
API-эндпоинты модуля активного мониторинга (heartbeat).

- POST /heartbeat — приём heartbeat от микросервиса
- GET  /services  — список сервисов и их статус (для дашборда)
- DELETE /services/{name} — удалить сервис из мониторинга
"""

from typing import Optional, Dict, Any
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from app.core.security import verify_api_key
from app.models.application import Application
from app.services.heartbeat import (
    record_heartbeat,
    get_all_services_status,
    deregister_service,
)

router = APIRouter()


class HeartbeatRequest(BaseModel):
    """Схема входящего heartbeat от микросервиса."""
    service_name: str = Field(
        ...,
        min_length=1,
        max_length=255,
        description="Уникальное имя микросервиса (например, signing-service)",
    )
    metadata: Optional[Dict[str, Any]] = Field(
        default=None,
        description="Дополнительная информация: версия, uptime, нагрузка и т.д.",
    )


@router.post("/heartbeat", status_code=status.HTTP_200_OK)
async def receive_heartbeat(
    body: HeartbeatRequest,
    app: Application = Depends(verify_api_key),
):
    """
    Принимает heartbeat от микросервиса СЭД.

    Записывает в Redis ключ с TTL=120 сек. Если ключ протухнет
    (heartbeat не пришёл дважды подряд), Celery Beat сгенерирует
    критический инцидент.
    """
    record_heartbeat(body.service_name, body.metadata)
    return {
        "status": "ok",
        "service": body.service_name,
        "message": "Heartbeat принят",
    }


@router.get("/services")
async def list_services():
    """
    Возвращает список всех зарегистрированных сервисов и их статус.
    Используется дашбордом для секции «Здоровье сервисов».
    """
    services = get_all_services_status()
    return services


@router.delete("/services/{service_name}", status_code=status.HTTP_200_OK)
async def remove_service(service_name: str):
    """Удаляет сервис из активного мониторинга."""
    removed = deregister_service(service_name)
    if not removed:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Сервис '{service_name}' не найден в реестре",
        )
    return {"status": "removed", "service": service_name}
