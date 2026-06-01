import logging
import os
import httpx

logger = logging.getLogger(__name__)

# ───────────────────────────── Telegram ─────────────────────────────
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "")

# ───────────────────────────── ВКонтакте ────────────────────────────
VK_BOT_TOKEN = os.getenv("VK_BOT_TOKEN", "")
VK_PEER_ID = os.getenv("VK_PEER_ID", "")  # ID беседы / пользователя

# Общие метки этапов (используются и Telegram, и VK)
STAGE_LABELS = {
    "signing": "🖋️ Подписание",
    "routing": "🔀 Маршрутизация",
    "archiving": "📦 Архивация",
    "creation": "📄 Создание",
    "validation": "✅ Валидация",
}


# ═══════════════════════════════════════════════════════════════════
#  Telegram — отправка уведомлений
# ═══════════════════════════════════════════════════════════════════

def send_telegram_alert(message: str, stage: str, doc_type: str = "", error_type: str = ""):
    """
    Отправляет уведомление о критической ошибке в Telegram.
    Если TELEGRAM_BOT_TOKEN или TELEGRAM_CHAT_ID не заданы — ничего не делает.
    """
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
        logger.warning("Telegram не настроен: TELEGRAM_BOT_TOKEN или TELEGRAM_CHAT_ID не заданы")
        return

    text = (
        f"🔴 <b>Критическая ошибка</b>\n\n"
        f"<b>Этап:</b> {STAGE_LABELS.get(stage, stage)}\n"
        f"<b>Тип документа:</b> {doc_type or '—'}\n"
        f"<b>Тип ошибки:</b> {error_type or '—'}\n\n"
        f"<b>Сообщение:</b>\n<code>{message[:500]}</code>\n\n"
        f'📊 <a href="http://localhost:8000/api/v1/dashboard">Открыть дашборд</a>'
    )

    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"

    try:
        response = httpx.post(url, json={
            "chat_id": TELEGRAM_CHAT_ID,
            "text": text,
            "parse_mode": "HTML",
            "disable_web_page_preview": True,
        }, timeout=5.0)

        if response.status_code == 200:
            logger.info("Telegram-уведомление отправлено")
        else:
            logger.error(f"Telegram ответил {response.status_code}: {response.text}")
    except Exception as e:
        logger.error(f"Ошибка отправки в Telegram: {e}")


def send_telegram_heartbeat_alert(service_name: str, alert_type: str = "down"):
    """
    Отправляет уведомление о статусе heartbeat в Telegram.

    alert_type:
        - 'down'      — сервис не отвечает (heartbeat не пришёл)
        - 'recovered' — сервис восстановился
    """
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
        logger.warning("Telegram не настроен: TELEGRAM_BOT_TOKEN или TELEGRAM_CHAT_ID не заданы")
        return

    if alert_type == "down":
        text = (
            f"🔴 <b>Сервис не отвечает</b>\n\n"
            f"<b>Сервис:</b> {service_name}\n"
            f"<b>Статус:</b> Heartbeat не получен\n\n"
            f"⚠️ Возможно, контейнер упал или завис.\n"
            f"Проверьте состояние сервиса.\n\n"
            f'📊 <a href="http://localhost:8000/api/v1/dashboard">Открыть дашборд</a>'
        )
    else:
        text = (
            f"🟢 <b>Сервис восстановлен</b>\n\n"
            f"<b>Сервис:</b> {service_name}\n"
            f"<b>Статус:</b> Heartbeat получен\n\n"
            f"✅ Сервис снова в сети.\n\n"
            f'📊 <a href="http://localhost:8000/api/v1/dashboard">Открыть дашборд</a>'
        )

    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"

    try:
        response = httpx.post(url, json={
            "chat_id": TELEGRAM_CHAT_ID,
            "text": text,
            "parse_mode": "HTML",
            "disable_web_page_preview": True,
        }, timeout=5.0)

        if response.status_code == 200:
            logger.info(f"Heartbeat Telegram-уведомление отправлено ({alert_type}: {service_name})")
        else:
            logger.error(f"Telegram ответил {response.status_code}: {response.text}")
    except Exception as e:
        logger.error(f"Ошибка отправки heartbeat-уведомления в Telegram: {e}")


# ═══════════════════════════════════════════════════════════════════
#  ВКонтакте — отправка уведомлений через VK Bot API
# ═══════════════════════════════════════════════════════════════════

def _vk_send_message(text: str):
    """
    Низкоуровневая отправка сообщения через VK Bot API (messages.send).
    Используется токен сообщества. peer_id = ID беседы или пользователя.
    """
    import random

    url = "https://api.vk.com/method/messages.send"
    params = {
        "peer_id": VK_PEER_ID,
        "message": text,
        "random_id": random.randint(1, 2_147_483_647),
        "access_token": VK_BOT_TOKEN,
        "v": "5.199",
    }

    try:
        response = httpx.post(url, data=params, timeout=5.0)
        data = response.json()

        if "error" in data:
            logger.error(f"VK API ошибка: {data['error'].get('error_msg', data['error'])}")
        else:
            logger.info("VK-уведомление отправлено")
    except Exception as e:
        logger.error(f"Ошибка отправки в VK: {e}")


def send_vk_alert(message: str, stage: str, doc_type: str = "", error_type: str = ""):
    """
    Отправляет уведомление о критической ошибке в ВКонтакте.
    Если VK_BOT_TOKEN или VK_PEER_ID не заданы — ничего не делает.
    """
    if not VK_BOT_TOKEN or not VK_PEER_ID:
        logger.warning("VK не настроен: VK_BOT_TOKEN или VK_PEER_ID не заданы")
        return

    text = (
        f"🔴 Критическая ошибка\n\n"
        f"Этап: {STAGE_LABELS.get(stage, stage)}\n"
        f"Тип документа: {doc_type or '—'}\n"
        f"Тип ошибки: {error_type or '—'}\n\n"
        f"Сообщение:\n{message[:500]}\n\n"
        f"📊 Дашборд: http://localhost:8000/api/v1/dashboard"
    )

    _vk_send_message(text)


def send_vk_heartbeat_alert(service_name: str, alert_type: str = "down"):
    """
    Отправляет уведомление о статусе heartbeat в ВКонтакте.

    alert_type:
        - 'down'      — сервис не отвечает
        - 'recovered' — сервис восстановился
    """
    if not VK_BOT_TOKEN or not VK_PEER_ID:
        logger.warning("VK не настроен: VK_BOT_TOKEN или VK_PEER_ID не заданы")
        return

    if alert_type == "down":
        text = (
            f"🔴 Сервис не отвечает\n\n"
            f"Сервис: {service_name}\n"
            f"Статус: Heartbeat не получен\n\n"
            f"⚠️ Возможно, контейнер упал или завис.\n"
            f"Проверьте состояние сервиса.\n\n"
            f"📊 Дашборд: http://localhost:8000/api/v1/dashboard"
        )
    else:
        text = (
            f"🟢 Сервис восстановлен\n\n"
            f"Сервис: {service_name}\n"
            f"Статус: Heartbeat получен\n\n"
            f"✅ Сервис снова в сети.\n\n"
            f"📊 Дашборд: http://localhost:8000/api/v1/dashboard"
        )

    _vk_send_message(text)


# ═══════════════════════════════════════════════════════════════════
#  Унифицированные диспетчеры — рассылка сразу во все каналы
# ═══════════════════════════════════════════════════════════════════

def send_critical_alert(message: str, stage: str, doc_type: str = "", error_type: str = ""):
    """
    Рассылает уведомление о критической ошибке во ВСЕ настроенные каналы:
      1. Дашборд (браузерные toast-уведомления — обрабатываются на фронтенде)
      2. Telegram
      3. ВКонтакте
    """
    send_telegram_alert(message, stage, doc_type, error_type)
    send_vk_alert(message, stage, doc_type, error_type)


def send_heartbeat_alert(service_name: str, alert_type: str = "down"):
    """
    Рассылает уведомление о heartbeat во ВСЕ настроенные каналы:
      1. Дашборд (браузерные toast-уведомления — обрабатываются на фронтенде)
      2. Telegram
      3. ВКонтакте
    """
    send_telegram_heartbeat_alert(service_name, alert_type)
    send_vk_heartbeat_alert(service_name, alert_type)
