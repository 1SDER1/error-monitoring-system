from fastapi import Security, HTTPException, status
from fastapi.security import APIKeyHeader
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from fastapi import Depends

from app.core.db import get_db
from app.models.application import Application

# Схема безопасности: ожидаем заголовок X-API-Key
api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


async def verify_api_key(
    api_key: str = Security(api_key_header),
    db: AsyncSession = Depends(get_db),
) -> Application:
    """
    Зависимость для проверки API-ключа.
    Ищет переданный ключ в таблице applications.
    Возвращает объект Application при успехе, иначе — 403.
    """
    if not api_key:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Отсутствует заголовок X-API-Key",
        )

    result = await db.execute(
        select(Application).where(Application.api_key == api_key)
    )
    app = result.scalar_one_or_none()

    if not app:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Неверный API-ключ",
        )

    return app
