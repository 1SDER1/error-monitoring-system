from datetime import datetime
from sqlalchemy import String, DateTime, Integer, JSON
from sqlalchemy.orm import Mapped, mapped_column
from .base import Base, TimestampMixin


class ServiceStatus(Base, TimestampMixin):
    """
    История статусов микросервисов СЭД.

    Хранит последний известный статус каждого сервиса для отображения
    на дашборде и аналитики. Проверка heartbeat выполняется через Redis
    (TTL-ключи), а эта таблица — только для персистентной истории.
    """
    __tablename__ = "service_statuses"

    id: Mapped[int] = mapped_column(primary_key=True, index=True, comment="Уникальный идентификатор")
    service_name: Mapped[str] = mapped_column(
        String(255), unique=True, nullable=False, index=True,
        comment="Имя микросервиса (например, signing-service)"
    )
    status: Mapped[str] = mapped_column(
        String(50), default="unknown",
        comment="Текущий статус: online, offline, unknown"
    )
    last_heartbeat: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=True,
        comment="Время последнего полученного heartbeat"
    )
    meta_info: Mapped[dict] = mapped_column(
        JSON, default=dict, nullable=True,
        comment="Дополнительные данные от сервиса (версия, uptime и т.д.)"
    )
