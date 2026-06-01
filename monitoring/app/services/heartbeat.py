"""
Сервис активного мониторинга (heartbeat) через Redis.

Каждый микросервис СЭД отправляет heartbeat раз в 60 секунд.
Redis хранит ключ `heartbeat:{service_name}` с TTL=120 сек.
Если ключ протух — сервис считается «мёртвым».

Зарегистрированные сервисы хранятся в Redis SET `registered_services`,
чтобы знать, от кого ожидать heartbeat.
"""

import json
import logging
from datetime import datetime, timezone
from typing import List, Dict, Any, Optional

import redis

import os

logger = logging.getLogger(__name__)

REDIS_URL = os.getenv("REDIS_URL", "redis://redis:6379/0")
HEARTBEAT_TTL = int(os.getenv("HEARTBEAT_TTL", "120"))  # секунд
HEARTBEAT_KEY_PREFIX = "heartbeat:"
REGISTERED_SERVICES_KEY = "registered_services"

# Синхронный Redis-клиент (используется и в API через sync-обёртку, и в Celery)
_redis_client: Optional[redis.Redis] = None


def _get_redis() -> redis.Redis:
    """Ленивая инициализация Redis-клиента."""
    global _redis_client
    if _redis_client is None:
        _redis_client = redis.from_url(REDIS_URL, decode_responses=True)
    return _redis_client


def record_heartbeat(service_name: str, metadata: Optional[Dict[str, Any]] = None) -> None:
    """
    Записывает heartbeat от микросервиса.

    1. SET heartbeat:{service_name} = json(timestamp, metadata) с TTL
    2. SADD registered_services {service_name}  — регистрация сервиса
    """
    r = _get_redis()
    now = datetime.now(timezone.utc).isoformat()
    payload = json.dumps({
        "timestamp": now,
        "metadata": metadata or {},
    })

    pipe = r.pipeline()
    pipe.set(f"{HEARTBEAT_KEY_PREFIX}{service_name}", payload, ex=HEARTBEAT_TTL)
    pipe.sadd(REGISTERED_SERVICES_KEY, service_name)
    pipe.execute()

    logger.debug(f"Heartbeat recorded for {service_name}")


def get_missing_services() -> List[str]:
    """
    Возвращает список зарегистрированных сервисов,
    от которых НЕ пришёл heartbeat (ключ протух).
    """
    r = _get_redis()
    registered = r.smembers(REGISTERED_SERVICES_KEY)
    if not registered:
        return []

    missing = []
    for service in registered:
        key = f"{HEARTBEAT_KEY_PREFIX}{service}"
        if not r.exists(key):
            missing.append(service)

    return missing


def get_all_services_status() -> List[Dict[str, Any]]:
    """
    Полный статус всех зарегистрированных сервисов (для дашборда).

    Возвращает список словарей:
    {service_name, status (online/offline), last_heartbeat, metadata}
    """
    r = _get_redis()
    registered = r.smembers(REGISTERED_SERVICES_KEY)
    if not registered:
        return []

    result = []
    for service in sorted(registered):
        key = f"{HEARTBEAT_KEY_PREFIX}{service}"
        raw = r.get(key)

        if raw:
            data = json.loads(raw)
            result.append({
                "service_name": service,
                "status": "online",
                "last_heartbeat": data.get("timestamp"),
                "metadata": data.get("metadata", {}),
            })
        else:
            result.append({
                "service_name": service,
                "status": "offline",
                "last_heartbeat": None,
                "metadata": {},
            })

    return result


def deregister_service(service_name: str) -> bool:
    """
    Удаляет сервис из мониторинга.
    Возвращает True если сервис был зарегистрирован.
    """
    r = _get_redis()
    removed = r.srem(REGISTERED_SERVICES_KEY, service_name)
    r.delete(f"{HEARTBEAT_KEY_PREFIX}{service_name}")
    logger.info(f"Service {service_name} deregistered (was_registered={bool(removed)})")
    return bool(removed)
