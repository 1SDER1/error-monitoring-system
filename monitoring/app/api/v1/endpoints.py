from fastapi import APIRouter, status, Depends
from app.schemas.report import ErrorReportSchema
from app.worker.tasks import process_error_report
from app.core.security import verify_api_key
from app.models.application import Application

router = APIRouter()

@router.post("/report", status_code=status.HTTP_202_ACCEPTED)
async def report_error(
    report: ErrorReportSchema,
    app: Application = Depends(verify_api_key),
):
    data = report.model_dump()
    data["application_id"] = app.id
    # Сохраняем sender_id / receiver_id в бизнес-контексте (JSONB)
    if report.sender_id:
        data["context"]["sender_id"] = report.sender_id
    if report.receiver_id:
        data["context"]["receiver_id"] = report.receiver_id
    process_error_report.delay(data)

    return {"status": "accepted", "message": "Очередь обработки пополнена"}
