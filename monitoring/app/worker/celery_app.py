import os
from celery import Celery

# We can rely on settings from .env via pydantic_settings, 
# but celery needs broker URL. Let's assume Redis is on localhost:6379 
# or from environment REDIS_URL/CELERY_BROKER_URL.
# In docker-compose typical is redis://redis:6379/0
broker_url = os.getenv("CELERY_BROKER_URL", "redis://redis:6379/0")
backend_url = os.getenv("CELERY_RESULT_BACKEND", "redis://redis:6379/0")

celery_app = Celery(
    "monitoring_worker",
    broker=broker_url,
    backend=backend_url,
    include=["app.worker.tasks"]
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
    # Расписание Celery Beat: периодическая проверка heartbeat
    beat_schedule={
        "check-heartbeats-every-60s": {
            "task": "check_heartbeats",
            "schedule": 60.0,  # каждые 60 секунд
        },
    },
)
