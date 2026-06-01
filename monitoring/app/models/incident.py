from datetime import datetime
from sqlalchemy import String, ForeignKey, Integer, DateTime, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship
from typing import List, TYPE_CHECKING
from .base import Base, TimestampMixin

if TYPE_CHECKING:
    from .application import Application
    from .raw_error import RawError

class Incident(Base, TimestampMixin):
    """
    Модель инцидента.
    Группирует схожие сырые ошибки на основе их fingerprint-хеша.
    Уникальность гарантируется составным индексом (fingerprint, application_id).
    """
    __tablename__ = "incidents"
    __table_args__ = (
        UniqueConstraint("fingerprint", "application_id", name="uq_incident_fingerprint_app"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, index=True, comment="Уникальный идентификатор")
    application_id: Mapped[int] = mapped_column(ForeignKey("applications.id", ondelete="CASCADE"), nullable=False, comment="Привязка к приложению")
    title: Mapped[str] = mapped_column(String(512), nullable=False, comment="Заголовок инцидента")
    fingerprint: Mapped[str] = mapped_column(String(64), nullable=False, comment="SHA-256 хеш для группировки ошибок")
    status: Mapped[str] = mapped_column(String(50), default="open", comment="Текущий статус (open, resolved и т.д.)")
    priority: Mapped[str] = mapped_column(String(50), default="normal", comment="Приоритет инцидента (normal, critical)")
    count: Mapped[int] = mapped_column(Integer, default=1, comment="Количество связанных записей (ошибок)")
    first_seen: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, comment="Время первой фиксации ошибки")
    last_seen: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, comment="Время последнего поступления ошибки")

    application: Mapped["Application"] = relationship("Application", back_populates="incidents")
    raw_errors: Mapped[List["RawError"]] = relationship("RawError", back_populates="incident", cascade="all, delete-orphan")
