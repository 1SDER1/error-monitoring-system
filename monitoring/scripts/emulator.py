import time
import random
import traceback
import httpx
import uuid
import argparse

API_URL = "http://127.0.0.1:8000/api/v1/report"

# Имитация сотрудников системы документооборота
EMPLOYEES = ["emp-001", "emp-002", "emp-003", "emp-004", "emp-005", "emp-006"]

# ---------------------------------------------------------------------------
# Типы ошибок, демонстрируемых эмулятором:
#   • ТЕХНИЧЕСКАЯ   — БД / хранилище недоступны          (stage: archiving)
#   • ИНТЕГРАЦИОННАЯ — внешний API/провайдер не отвечает (stage: routing)
#   • ЛОГИЧЕСКАЯ    — неверный тип подписи               (stage: signing)
# ---------------------------------------------------------------------------

def send_error_report(message: str, stack_trace: str, context: dict):
    """Отправляет ошибку в Monitoring API."""
    sender, receiver = random.sample(EMPLOYEES, 2)
    payload = {
        "message": message,
        "stacktrace": stack_trace,
        "context": context,
        "sender_id": sender,
        "receiver_id": receiver,
    }
    try:
        response = httpx.post(API_URL, json=payload, headers={"X-API-Key": "default-key"}, timeout=5.0)
        if response.status_code == 202:
            error_type = context.get("error_type", "unknown").upper()
            print(f"  [OK] [{error_type}] Отправлен отчет: {message[:60]}")
        else:
            print(f"  [FAIL] Ошибка отправки: {response.status_code} - {response.text}")
    except httpx.RequestError as exc:
        print(f"  [ERROR] Не удалось подключиться к API: {exc}")


# ──────────────────────────────────────────────────────────────────────────
# ЭТАП 1: Создание документа
# ──────────────────────────────────────────────────────────────────────────
def create_doc(doc_type: str):
    """Имитация создания документа (20 % шанс ошибки)."""
    print(f"  [CREATION] Создание: {doc_type}")
    if random.random() < 0.2:
        try:
            doc_id = uuid.uuid4()
            raise TypeError(
                f"Недопустимый формат данных для документа {doc_type} (ID: {doc_id})"
            )
        except Exception as e:
            send_error_report(
                str(e),
                traceback.format_exc(),
                {"stage": "creation", "doc_type": doc_type, "error_type": "logical"},
            )


# ──────────────────────────────────────────────────────────────────────────
# ЭТАП 2: Валидация документа
# ──────────────────────────────────────────────────────────────────────────
def validate_doc(doc_type: str):
    """Имитация валидации документа (30 % шанс ошибки)."""
    print(f"  [VALIDATION] Валидация: {doc_type}")
    if random.random() < 0.3:
        try:
            data = {"field1": "value"}
            _ = data["missing_required_field_0x83A"]
        except Exception:
            try:
                raise ValueError(
                    f"Отсутствует обязательное поле для валидации {doc_type}"
                )
            except ValueError as ve:
                send_error_report(
                    str(ve),
                    traceback.format_exc(),
                    {"stage": "validation", "doc_type": doc_type, "error_type": "logical"},
                )


# ──────────────────────────────────────────────────────────────────────────
# ЭТАП 3: Подписание документа  →  ЛОГИЧЕСКАЯ ОШИБКА
#         Система ЭЦП отклоняет документ из-за неверного типа подписи.
#         Провайдер ЭЦП доступен, но бизнес-правило нарушено.
# ──────────────────────────────────────────────────────────────────────────
def sign_doc(doc_type: str):
    """Имитация подписания документа — ЛОГИЧЕСКАЯ ошибка (15 % шанс)."""
    print(f"  [SIGNING] Подписание: {doc_type}")
    if random.random() < 0.15:
        try:
            # Документ требует усиленной КЭП, а передана простая ЭЦП
            wrong_sig_type = random.choice(["simple_eds", "basic_eds", "legacy_eds"])
            raise ValueError(
                f"Неверный тип подписи для {doc_type}: "
                f"ожидается 'qualified_eds', получен '{wrong_sig_type}'. "
                f"Бизнес-правило BR-0x{random.randint(0x100, 0xFFF):X} нарушено."
            )
        except Exception as e:
            send_error_report(
                str(e),
                traceback.format_exc(),
                {"stage": "signing", "doc_type": doc_type, "error_type": "logical"},
            )


# ──────────────────────────────────────────────────────────────────────────
# ЭТАП 4: Маршрутизация / Отправка  →  ИНТЕГРАЦИОННАЯ ОШИБКА
#         Внешняя система (ЭДО-провайдер / СМЭВ) не отвечает на запрос.
#         Документ сформирован корректно — ошибка на стороне партнёра.
# ──────────────────────────────────────────────────────────────────────────
def route_doc(doc_type: str):
    """Имитация маршрутизации/отправки документа — ИНТЕГРАЦИОННАЯ ошибка (25 % шанс)."""
    print(f"  [ROUTING] Отправка в ЭДО: {doc_type}")
    if random.random() < 0.25:
        try:
            provider = random.choice(["СМЭВ", "Диадок", "СБИС", "Контур.ЭДО"])
            conn_id = random.randint(100_000, 999_999)
            raise ConnectionError(
                f"Интеграционная ошибка: провайдер {provider} не ответил "
                f"за отведённое время (timeout=30s, conn_id={conn_id}). "
                f"Документ '{doc_type}' не доставлен."
            )
        except Exception as e:
            send_error_report(
                str(e),
                traceback.format_exc(),
                {
                    "stage": "routing",
                    "doc_type": doc_type,
                    "error_type": "integration",
                    "provider": provider,
                },
            )


# ──────────────────────────────────────────────────────────────────────────
# ЭТАП 5: Архивация  →  ТЕХНИЧЕСКАЯ ОШИБКА
#         Запись в долгосрочное хранилище завершилась неудачей.
#         Типичная причина — БД/S3 недоступны, переполнение диска, потеря сети.
# ──────────────────────────────────────────────────────────────────────────
def archive_doc(doc_type: str):
    """Имитация архивации документа — ТЕХНИЧЕСКАЯ ошибка (20 % шанс)."""
    print(f"  [ARCHIVING] Архивация: {doc_type}")
    if random.random() < 0.20:
        try:
            storage_backends = ["PostgreSQL Archive DB", "S3 (MinIO)", "NAS хранилище"]
            backend = random.choice(storage_backends)
            error_code = random.choice(["ENOSPC", "ECONNRESET", "53300", "08006"])
            raise IOError(
                f"Техническая ошибка записи в архив: {backend} вернул код {error_code}. "
                f"Документ '{doc_type}' не сохранён в долгосрочном хранилище."
            )
        except Exception as e:
            send_error_report(
                str(e),
                traceback.format_exc(),
                {
                    "stage": "archiving",
                    "doc_type": doc_type,
                    "error_type": "technical",
                    "storage_backend": backend,
                    "error_code": error_code,
                },
            )


# ──────────────────────────────────────────────────────────────────────────
# Основной цикл эмулятора
# ──────────────────────────────────────────────────────────────────────────
def run_emulator():
    print("Запуск эмулятора документооборота (5 этапов)...")
    print("  Этапы: Создание → Валидация → Подписание → Маршрутизация → Архивация")
    print("  Типы ошибок: ЛОГИЧЕСКАЯ | ИНТЕГРАЦИОННАЯ | ТЕХНИЧЕСКАЯ\n")
    doc_types = ["Договор", "Акт", "Счет", "Накладная", "Приказ"]

    while True:
        doc_type = random.choice(doc_types)
        print(f"[{time.strftime('%X')}] ── Новый документ: {doc_type} ──")

        create_doc(doc_type)
        time.sleep(random.uniform(0.3, 0.8))

        validate_doc(doc_type)
        time.sleep(random.uniform(0.3, 0.8))

        sign_doc(doc_type)
        time.sleep(random.uniform(0.3, 0.8))

        route_doc(doc_type)
        time.sleep(random.uniform(0.3, 0.8))

        archive_doc(doc_type)
        time.sleep(random.uniform(1.0, 2.5))

        print("-" * 50)


# ──────────────────────────────────────────────────────────────────────────
# Режим автопилота (одна ошибка каждые 5 секунд, 100 % срабатывание)
# ──────────────────────────────────────────────────────────────────────────
def generate_random_error():
    """Генерация случайной ошибки одного из пяти этапов."""
    doc_types = ["Договор", "Акт", "Счет", "Накладная", "Приказ"]
    doc_type = random.choice(doc_types)
    stage = random.choice(["creation", "validation", "signing", "routing", "archiving"])
    print(f"[{time.strftime('%X')}] [AUTOPILOT] Этап '{stage}' для '{doc_type}'")

    if stage == "creation":
        try:
            raise TypeError(
                f"[Autopilot] Недопустимый формат данных для документа {doc_type} "
                f"(ID: {uuid.uuid4()})"
            )
        except Exception as e:
            send_error_report(
                str(e),
                traceback.format_exc(),
                {"stage": stage, "doc_type": doc_type, "error_type": "logical"},
            )

    elif stage == "validation":
        try:
            raise ValueError(
                f"[Autopilot] Отсутствует обязательное поле для валидации {doc_type}"
            )
        except Exception as e:
            send_error_report(
                str(e),
                traceback.format_exc(),
                {"stage": stage, "doc_type": doc_type, "error_type": "logical"},
            )

    elif stage == "signing":
        try:
            sig = random.choice(["simple_eds", "basic_eds"])
            raise ValueError(
                f"[Autopilot] Неверный тип подписи для {doc_type}: "
                f"ожидается 'qualified_eds', получен '{sig}'."
            )
        except Exception as e:
            send_error_report(
                str(e),
                traceback.format_exc(),
                {"stage": stage, "doc_type": doc_type, "error_type": "logical"},
            )

    elif stage == "routing":
        try:
            provider = random.choice(["СМЭВ", "Диадок", "СБИС"])
            conn_id = random.randint(100_000, 999_999)
            raise ConnectionError(
                f"[Autopilot] Провайдер {provider} не ответил (conn_id={conn_id}). "
                f"Документ '{doc_type}' не доставлен."
            )
        except Exception as e:
            send_error_report(
                str(e),
                traceback.format_exc(),
                {
                    "stage": stage,
                    "doc_type": doc_type,
                    "error_type": "integration",
                    "provider": provider,
                },
            )

    elif stage == "archiving":
        try:
            backend = random.choice(["PostgreSQL Archive DB", "S3 (MinIO)"])
            error_code = random.choice(["ENOSPC", "08006"])
            raise IOError(
                f"[Autopilot] Ошибка записи в {backend} (код: {error_code}). "
                f"Документ '{doc_type}' не архивирован."
            )
        except Exception as e:
            send_error_report(
                str(e),
                traceback.format_exc(),
                {
                    "stage": stage,
                    "doc_type": doc_type,
                    "error_type": "technical",
                    "storage_backend": backend,
                    "error_code": error_code,
                },
            )


def run_autopilot():
    print("Запуск эмулятора в режиме АВТОПИЛОТА (1 ошибка каждые 5 секунд)...")
    print("Охватываемые этапы: creation | validation | signing | routing | archiving\n")
    while True:
        generate_random_error()
        print("-" * 50)
        time.sleep(5)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Эмулятор системы документооборота")
    parser.add_argument(
        "--autopilot",
        action="store_true",
        help="Режим автогенерации ошибок раз в 5 секунд",
    )
    args = parser.parse_args()

    try:
        if args.autopilot:
            run_autopilot()
        else:
            run_emulator()
    except KeyboardInterrupt:
        print("\nОстановка эмулятора.")
