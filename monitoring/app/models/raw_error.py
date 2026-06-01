from datetime import datetime
from sqlalchemy import ForeignKey, Text, DateTime
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.dialects.postgresql import JSONB
from typing import TYPE_CHECKING, Any, Dict
from .base import Base

if TYPE_CHECKING:
    from .incident import Incident

class RawError(Base):
    """
    Модель сырой ошибки (конкретного события сбоя).
    Хранит исходную информацию об ошибке, привязанную к инциденту.
    """
    __tablename__ = "raw_errors"

    id: Mapped[int] = mapped_column(primary_key=True, index=True, comment="Уникальный идентификатор ошибки")
    incident_id: Mapped[int] = mapped_column(ForeignKey("incidents.id", ondelete="CASCADE"), nullable=False, comment="Связанный инцидент")
    error_message: Mapped[str] = mapped_column(Text, nullable=False, comment="Текст сообщения об ошибке")
    stack_trace: Mapped[str] = mapped_column(Text, nullable=True, comment="Трассировка стека (опционально)")
    business_context: Mapped[Dict[str, Any]] = mapped_column(JSONB, nullable=True, comment="Бизнес-контекст состояния приложения")
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=datetime.utcnow, comment="Точное время получения (события)")

    incident: Mapped["Incident"] = relationship("Incident", back_populates="raw_errors")
