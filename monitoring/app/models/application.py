from sqlalchemy import String, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column, relationship
from typing import List, TYPE_CHECKING
from .base import Base, TimestampMixin

if TYPE_CHECKING:
    from .user import User
    from .business_rule import BusinessRule
    from .incident import Incident

class Application(Base, TimestampMixin):
    """
    Реестр приложений, подключенных к системе мониторинга ошибок.
    """
    __tablename__ = "applications"

    id: Mapped[int] = mapped_column(primary_key=True, index=True, comment="Уникальный идентификатор")
    name: Mapped[str] = mapped_column(String(255), nullable=False, comment="Название приложения")
    api_key: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False, comment="API ключ для отправки событий")
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, comment="ID владельца")

    owner: Mapped["User"] = relationship("User", back_populates="applications")
    business_rules: Mapped[List["BusinessRule"]] = relationship("BusinessRule", back_populates="application", cascade="all, delete-orphan")
    incidents: Mapped[List["Incident"]] = relationship("Incident", back_populates="application", cascade="all, delete-orphan")
