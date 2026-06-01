from pydantic import BaseModel, Field
from typing import Dict, Any, Optional

class ErrorReportSchema(BaseModel):
    message: str = Field(..., description="Текст сообщения об ошибке")
    stacktrace: str = Field(..., description="Трассировка стека")
    context: Dict[str, Any] = Field(default_factory=dict, description="Бизнес-контекст (например, {stage: 'signing'})")
    sender_id: Optional[str] = Field(default=None, description="ID отправителя документа в момент сбоя")
    receiver_id: Optional[str] = Field(default=None, description="ID получателя документа в момент сбоя")
