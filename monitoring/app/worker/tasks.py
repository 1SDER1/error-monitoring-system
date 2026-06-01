import logging
from datetime import datetime, timezone
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker, Session
from sqlalchemy.dialects.postgresql import insert as pg_insert
from app.worker.celery_app import celery_app
from app.models.incident import Incident
from app.models.raw_error import RawError
from app.services.fingerprint import calculate_fingerprint
from app.services.notifications import send_critical_alert
import os

logger = logging.getLogger(__name__)

# Синхронный движок для Celery Worker (psycopg2, без asyncpg).
# Это исправляет баг: asyncio.run() внутри синхронного Celery-воркера
# конфликтовал с пулом соединений asyncpg, привязанным к event loop API-сервера.
_SYNC_DATABASE_URL = os.getenv(
    "SYNC_DATABASE_URL",
    os.getenv(
        "DATABASE_URL",
        "postgresql+psycopg2://postgres:postgres@db:5432/error_monitoring"
    ).replace("postgresql+asyncpg", "postgresql+psycopg2")
)

sync_engine = create_engine(_SYNC_DATABASE_URL, pool_pre_ping=True, pool_size=5, max_overflow=10)
SyncSessionLocal = sessionmaker(bind=sync_engine, expire_on_commit=False)


def _process_error_sync(report_data: dict) -> str:
    """
    Обрабатывает входящий отчёт об ошибке синхронно.
    Использует синхронный SQLAlchemy (psycopg2) — без asyncio.run(),
    что корректно работает в контексте Celery worker.
    """
    message = report_data.get("message", "Unknown error")
    stacktrace = report_data.get("stacktrace", "")
    context = report_data.get("context", {})
    app_id = report_data.get("application_id", 1)

    fingerprint = calculate_fingerprint(stacktrace)
    logger.info(f"Processing error with fingerprint: {fingerprint}")

    # Загрузка бизнес-правил приоритезации из БД.
    # Если правила не настроены — используются захардкоженные критические этапы.
    DEFAULT_CRITICAL_STAGES = {"signing", "routing", "archiving"}

    with SyncSessionLocal() as session:  # type: Session
        from app.models.business_rule import BusinessRule
        rules = session.query(BusinessRule).filter(
            BusinessRule.application_id == app_id
        ).all()

    if rules:
        # Собираем маппинг этап → приоритет из настроенных правил
        stage_priority_map = {}
        for rule in rules:
            conds = rule.conditions or {}
            if "stage" in conds and "priority" in conds:
                stage_priority_map[conds["stage"]] = conds["priority"]

        current_stage = context.get("stage", "")
        priority = stage_priority_map.get(current_stage, "open")
    else:
        priority = "critical" if context.get("stage") in DEFAULT_CRITICAL_STAGES else "open"

    context["priority"] = priority
    utc_now = datetime.now(timezone.utc)

    with SyncSessionLocal() as session:  
        # Атомарный UPSERT: создаём инцидент или обновляем существующий
        # Исправляет гонку при параллельной обработке
        stmt = pg_insert(Incident).values(
            application_id=app_id,
            title=message[:500],
            fingerprint=fingerprint,
            status="open",
            priority=priority,
            count=1,
            first_seen=utc_now,
            last_seen=utc_now,
        ).on_conflict_do_update(
            constraint="uq_incident_fingerprint_app",
            set_={
                "count": Incident.count + 1,
                "last_seen": utc_now,
                # Повышаем приоритет до critical, если ещё не был (статус не трогаем)
                "priority": text(
                    "CASE WHEN incidents.priority != 'critical' AND :new_priority = 'critical' "
                    "THEN 'critical' ELSE incidents.priority END"
                ).bindparams(new_priority=priority),
            },
            index_where=None,
        ).returning(Incident.id)

        result = session.execute(stmt)
        incident_id = result.scalar_one()
        session.flush()

        raw_error = RawError(
            incident_id=incident_id,
            error_message=message,
            stack_trace=stacktrace,
            business_context=context,
            received_at=utc_now,
        )
        session.add(raw_error)
        session.commit()

    # Уведомление во все каналы (Telegram + VK) при критической ошибке
    if priority == "critical":
        send_critical_alert(
            message=message,
            stage=context.get("stage", ""),
            doc_type=context.get("doc_type", ""),
            error_type=context.get("error_type", ""),
        )

    return fingerprint


@celery_app.task(name="process_error_report", bind=True, max_retries=3, default_retry_delay=5)
def process_error_report(self, report_data: dict):
    """
    Синхронная Celery-задача для обработки входящего отчёта об ошибке.
    При ошибке выполняет до 3 повторных попыток с задержкой 5 секунд.
    """
    try:
        return _process_error_sync(report_data)
    except Exception as exc:
        logger.error(f"Error processing report: {exc}", exc_info=True)
        raise self.retry(exc=exc)


@celery_app.task(name="check_heartbeats", bind=True, max_retries=2, default_retry_delay=10)
def check_heartbeats(self):
    """
    Периодическая задача Celery Beat: проверяет heartbeat от микросервисов.

    1. Получает из Redis список «мёртвых» сервисов (TTL-ключ протух)
    2. Для каждого: создаёт критический инцидент (с дедупликацией по fingerprint)
    3. Отправляет Telegram-уведомление
    4. Для восстановившихся: автоматически закрывает инцидент

    Fingerprint для heartbeat-инцидентов: sha256("heartbeat_failure:{service_name}")
    """
    from app.services.heartbeat import get_missing_services, get_all_services_status
    from app.services.notifications import send_heartbeat_alert
    from app.models.service_status import ServiceStatus
    import hashlib

    try:
        all_statuses = get_all_services_status()
        missing = get_missing_services()

        if not all_statuses:
            logger.debug("Нет зарегистрированных сервисов для проверки heartbeat")
            return "no_services"

        utc_now = datetime.now(timezone.utc)

        with SyncSessionLocal() as session:
            # --- Обработка упавших сервисов ---
            for service_name in missing:
                fp = hashlib.sha256(f"heartbeat_failure:{service_name}".encode()).hexdigest()

                # Проверяем, есть ли уже открытый инцидент с таким fingerprint
                existing = session.query(Incident).filter(
                    Incident.fingerprint == fp,
                    Incident.application_id == 1,
                    Incident.status.in_(["open", "in_progress"]),
                ).first()

                if existing:
                    # Инцидент уже есть — только обновляем last_seen
                    existing.last_seen = utc_now
                    existing.count += 1
                    logger.info(f"Heartbeat incident updated for {service_name} (id={existing.id})")
                else:
                    # Создаём новый критический инцидент
                    incident = Incident(
                        application_id=1,
                        title=f"Сервис {service_name} не отвечает (heartbeat timeout)",
                        fingerprint=fp,
                        status="open",
                        priority="critical",
                        count=1,
                        first_seen=utc_now,
                        last_seen=utc_now,
                    )
                    session.add(incident)
                    logger.warning(f"Heartbeat incident CREATED for {service_name}")

                    # Telegram-уведомление о падении
                    send_heartbeat_alert(service_name, "down")

                # Обновляем статус сервиса в таблице service_statuses
                svc = session.query(ServiceStatus).filter(
                    ServiceStatus.service_name == service_name
                ).first()
                if svc:
                    svc.status = "offline"
                    svc.last_heartbeat = utc_now
                else:
                    svc = ServiceStatus(
                        service_name=service_name,
                        status="offline",
                        last_heartbeat=utc_now,
                    )
                    session.add(svc)

            # --- Обработка восстановившихся сервисов ---
            online_services = [s["service_name"] for s in all_statuses if s["status"] == "online"]
            for service_name in online_services:
                fp = hashlib.sha256(f"heartbeat_failure:{service_name}".encode()).hexdigest()

                # Ищем открытый heartbeat-инцидент для этого сервиса
                open_incident = session.query(Incident).filter(
                    Incident.fingerprint == fp,
                    Incident.application_id == 1,
                    Incident.status.in_(["open", "in_progress"]),
                ).first()

                if open_incident:
                    # Сервис восстановился — автоматически закрываем инцидент
                    open_incident.status = "resolved"
                    open_incident.last_seen = utc_now
                    logger.info(f"Heartbeat incident RESOLVED for {service_name} (id={open_incident.id})")

                    # Telegram-уведомление о восстановлении
                    send_heartbeat_alert(service_name, "recovered")

                # Обновляем статус сервиса в таблице service_statuses
                last_hb_str = next(
                    (s["last_heartbeat"] for s in all_statuses if s["service_name"] == service_name),
                    None,
                )
                last_hb = (
                    datetime.fromisoformat(last_hb_str) if last_hb_str else utc_now
                )

                svc = session.query(ServiceStatus).filter(
                    ServiceStatus.service_name == service_name
                ).first()
                if svc:
                    svc.status = "online"
                    svc.last_heartbeat = last_hb
                else:
                    svc = ServiceStatus(
                        service_name=service_name,
                        status="online",
                        last_heartbeat=last_hb,
                    )
                    session.add(svc)

            session.commit()

        total_missing = len(missing)
        total_online = len(online_services)
        logger.info(f"Heartbeat check complete: {total_online} online, {total_missing} offline")
        return f"online={total_online}, offline={total_missing}"

    except Exception as exc:
        logger.error(f"Error in check_heartbeats: {exc}", exc_info=True)
        raise self.retry(exc=exc)

