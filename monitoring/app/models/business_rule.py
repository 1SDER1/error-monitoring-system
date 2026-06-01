from sqlalchemy import String, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.dialects.postgresql import JSONB
from typing import TYPE_CHECKING, Any, Dict
from .base import Base, TimestampMixin

if TYPE_CHECKING:
    from .application import Application

class BusinessRule(Base, TimestampMixin):
    """
    Бизнес-правило для фильтрации или маршрутизации входящих ошибок.
    """
    __tablename__ = "business_rules"

    id: Mapped[int] = mapped_column(primary_key=True, index=True, comment="Уникальный идентификатор")
    application_id: Mapped[int] = mapped_column(ForeignKey("applications.id", ondelete="CASCADE"), nullable=False, comment="Привязка к приложению")
    rule_name: Mapped[str] = mapped_column(String(255), nullable=False, comment="Намименование бизнес-правила")
    conditions: Mapped[Dict[str, Any]] = mapped_column(JSONB, nullable=False, comment="Правила обработки (условия) в формате JSONB")

    application: Mapped["Application"] = relationship("Application", back_populates="business_rules")
