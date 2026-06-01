from sqlalchemy import String, Boolean
from sqlalchemy.orm import Mapped, mapped_column, relationship
from typing import List, TYPE_CHECKING
from .base import Base, TimestampMixin

if TYPE_CHECKING:
    from .application import Application

class User(Base, TimestampMixin):
    """
    Модель пользователя системы (владельца приложений и проектов).
    """
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True, index=True, comment="Уникальный идентификатор")
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False, comment="Электронная почта")
    hashed_password: Mapped[str] = mapped_column(String(255), nullable=False, comment="Хешированный пароль")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, comment="Флаг активности учетной записи")

    applications: Mapped[List["Application"]] = relationship("Application", back_populates="owner", cascade="all, delete-orphan")
