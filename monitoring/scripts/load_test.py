"""
Нагрузочный тест системы мониторинга ошибок.

Измеряет поведение API при 100 / 500 / 1000 запросах в минуту.
Собирает: latency (p50, p95, p99), процент ошибок, реальный throughput.

Использование:
    python scripts/load_test.py                     # все три уровня
    python scripts/load_test.py --tiers 100 500     # только 100 и 500 RPM
    python scripts/load_test.py --duration 30       # 30 секунд на каждый уровень
    python scripts/load_test.py --host http://localhost:8000  # другой хост
"""

import asyncio
import time
import random
import statistics
import argparse
import uuid
from dataclasses import dataclass, field

import httpx

# ── Конфигурация ──
DEFAULT_HOST = "http://127.0.0.1:8000"
REPORT_ENDPOINT = "/api/v1/report"
API_KEY = "default-key"

# Шаблоны реалистичных ошибок (аналог emulator.py)
STAGES = ["creation", "validation", "signing", "routing", "archiving"]
DOC_TYPES = ["Договор", "Акт", "Счет", "Накладная", "Приказ"]
ERROR_TYPES = ["logical", "integration", "technical"]
EMPLOYEES = [f"emp-{i:03d}" for i in range(1, 21)]

ERROR_TEMPLATES = [
    "Недопустимый формат данных для документа {doc_type} (ID: {uid})",
    "Отсутствует обязательное поле для валидации {doc_type}",
    "Неверный тип подписи для {doc_type}: ожидается 'qualified_eds', получен 'simple_eds'",
    "Провайдер СМЭВ не ответил (timeout=30s). Документ '{doc_type}' не доставлен.",
    "Ошибка записи в PostgreSQL Archive DB (код: ENOSPC). Документ '{doc_type}' не архивирован.",
    "Сертификат ЭЦП истёк. Подписание {doc_type} невозможно",
    "КриптоПро CSP не отвечает (pid=4821). Подписание {doc_type} прервано",
    "Провайдер Диадок вернул HTTP 502 при отправке {doc_type}",
]

STACKTRACE_TEMPLATE = """Traceback (most recent call last):
  File "document_service.py", line {line1}, in process_document
    result = handler.execute(document)
  File "pipeline.py", line {line2}, in execute
    stage_result = self._run_stage(context)
  File "stages/{stage}.py", line {line3}, in _run_stage
    raise {exc_type}("{message}")
{exc_type}: {message}"""


def make_payload() -> dict:
    """Генерация случайного, но реалистичного payload'а."""
    doc_type = random.choice(DOC_TYPES)
    stage = random.choice(STAGES)
    uid = str(uuid.uuid4())
    template = random.choice(ERROR_TEMPLATES)
    message = template.format(doc_type=doc_type, uid=uid)
    exc_type = random.choice(["ValueError", "ConnectionError", "IOError", "TypeError"])

    stacktrace = STACKTRACE_TEMPLATE.format(
        line1=random.randint(30, 150),
        line2=random.randint(10, 50),
        stage=stage,
        line3=random.randint(70, 220),
        exc_type=exc_type,
        message=message,
    )

    sender, receiver = random.sample(EMPLOYEES, 2)
    return {
        "message": message,
        "stacktrace": stacktrace,
        "context": {
            "stage": stage,
            "doc_type": doc_type,
            "error_type": random.choice(ERROR_TYPES),
        },
        "sender_id": sender,
        "receiver_id": receiver,
    }


@dataclass
class TierResult:
    """Результат нагрузочного тестирования одного уровня."""
    tier_rpm: int
    total_requests: int = 0
    successful: int = 0
    failed: int = 0
    latencies_ms: list = field(default_factory=list)
    errors: list = field(default_factory=list)
    wall_time_s: float = 0.0

    @property
    def error_rate(self) -> float:
        return (self.failed / self.total_requests * 100) if self.total_requests else 0

    @property
    def actual_rps(self) -> float:
        return self.total_requests / self.wall_time_s if self.wall_time_s else 0

    @property
    def actual_rpm(self) -> float:
        return self.actual_rps * 60

    def percentile(self, p: float) -> float:
        if not self.latencies_ms:
            return 0
        sorted_lat = sorted(self.latencies_ms)
        idx = int(len(sorted_lat) * p / 100)
        idx = min(idx, len(sorted_lat) - 1)
        return sorted_lat[idx]

    def summary(self) -> str:
        lines = [
            f"",
            f"{'═' * 60}",
            f"  УРОВЕНЬ НАГРУЗКИ: {self.tier_rpm} запросов / мин",
            f"{'═' * 60}",
            f"  Всего запросов:      {self.total_requests}",
            f"  Успешных (202):      {self.successful}",
            f"  С ошибкой:           {self.failed}  ({self.error_rate:.1f}%)",
            f"  Время теста:         {self.wall_time_s:.1f} сек",
            f"  Реальный throughput: {self.actual_rps:.1f} RPS  ({self.actual_rpm:.0f} RPM)",
            f"  ──────────────────────────────────────",
            f"  Latency (мс):",
            f"    min:  {min(self.latencies_ms):.1f}" if self.latencies_ms else "    min:  N/A",
            f"    p50:  {self.percentile(50):.1f}" if self.latencies_ms else "    p50:  N/A",
            f"    p95:  {self.percentile(95):.1f}" if self.latencies_ms else "    p95:  N/A",
            f"    p99:  {self.percentile(99):.1f}" if self.latencies_ms else "    p99:  N/A",
            f"    max:  {max(self.latencies_ms):.1f}" if self.latencies_ms else "    max:  N/A",
            f"    avg:  {statistics.mean(self.latencies_ms):.1f}" if self.latencies_ms else "    avg:  N/A",
        ]
        if self.errors:
            unique_errors = list(set(self.errors))[:5]
            lines.append(f"  ──────────────────────────────────────")
            lines.append(f"  Примеры ошибок ({len(unique_errors)}):")
            for e in unique_errors:
                lines.append(f"    • {e}")
        lines.append(f"{'═' * 60}")
        return "\n".join(lines)


async def send_single_request(client: httpx.AsyncClient, url: str, result: TierResult, semaphore: asyncio.Semaphore):
    """Отправка одного запроса с замером latency."""
    payload = make_payload()
    async with semaphore:
        start = time.perf_counter()
        try:
            resp = await client.post(
                url,
                json=payload,
                headers={"X-API-Key": API_KEY, "Content-Type": "application/json"},
                timeout=10.0,
            )
            elapsed_ms = (time.perf_counter() - start) * 1000
            result.latencies_ms.append(elapsed_ms)
            result.total_requests += 1

            if resp.status_code == 202:
                result.successful += 1
            else:
                result.failed += 1
                result.errors.append(f"HTTP {resp.status_code}: {resp.text[:100]}")
        except Exception as exc:
            elapsed_ms = (time.perf_counter() - start) * 1000
            result.latencies_ms.append(elapsed_ms)
            result.total_requests += 1
            result.failed += 1
            result.errors.append(f"{type(exc).__name__}: {str(exc)[:80]}")


async def run_tier(host: str, rpm: int, duration_s: int, concurrency: int) -> TierResult:
    """
    Запуск нагрузочного теста для одного уровня RPM.

    Стратегия: равномерно распределяем запросы по времени.
    Для 100 RPM при duration=60s → 100 запросов с интервалом ~600ms.
    """
    result = TierResult(tier_rpm=rpm)
    total_requests = int(rpm * duration_s / 60)
    interval = duration_s / total_requests if total_requests else 1.0

    url = f"{host}{REPORT_ENDPOINT}"
    semaphore = asyncio.Semaphore(concurrency)

    print(f"\n▶ Запуск уровня {rpm} RPM: {total_requests} запросов за {duration_s} сек "
          f"(интервал ≈{interval*1000:.0f}мс, concurrency={concurrency})")

    async with httpx.AsyncClient() as client:
        tasks = []
        wall_start = time.perf_counter()

        for i in range(total_requests):
            task = asyncio.create_task(
                send_single_request(client, url, result, semaphore)
            )
            tasks.append(task)

            # Прогресс
            if (i + 1) % max(1, total_requests // 10) == 0:
                pct = (i + 1) / total_requests * 100
                print(f"  ... отправлено {i + 1}/{total_requests} ({pct:.0f}%)")

            # Равномерный интервал между запросами
            if i < total_requests - 1:
                await asyncio.sleep(interval)

        # Дожидаемся завершения всех запросов
        await asyncio.gather(*tasks, return_exceptions=True)
        result.wall_time_s = time.perf_counter() - wall_start

    return result


async def main():
    parser = argparse.ArgumentParser(description="Нагрузочный тест системы мониторинга")
    parser.add_argument("--host", default=DEFAULT_HOST, help="Базовый URL API (default: %(default)s)")
    parser.add_argument("--tiers", nargs="+", type=int, default=[100, 500, 1000],
                        help="Уровни нагрузки в RPM (default: 100 500 1000)")
    parser.add_argument("--duration", type=int, default=60,
                        help="Длительность каждого уровня в секундах (default: 60)")
    parser.add_argument("--concurrency", type=int, default=50,
                        help="Максимальное число параллельных запросов (default: 50)")
    parser.add_argument("--pause", type=int, default=10,
                        help="Пауза между уровнями в секундах (default: 10)")
    args = parser.parse_args()

    print("╔════════════════════════════════════════════════════════════╗")
    print("║     НАГРУЗОЧНЫЙ ТЕСТ — Система мониторинга ошибок        ║")
    print("╠════════════════════════════════════════════════════════════╣")
    print(f"║  Host:        {args.host:<43}║")
    print(f"║  Уровни RPM:  {str(args.tiers):<43}║")
    print(f"║  Длительность: {args.duration} сек на уровень{' ' * 27}║")
    print(f"║  Concurrency: {args.concurrency:<43}║")
    print("╚════════════════════════════════════════════════════════════╝")

    # Проверка доступности API
    print("\n🔌 Проверка доступности API...", end=" ")
    try:
        async with httpx.AsyncClient() as client:
            resp = await client.get(f"{args.host}/docs", timeout=5.0)
            print(f"OK (HTTP {resp.status_code})")
    except Exception as exc:
        print(f"FAIL ({exc})")
        print("⚠  API недоступен. Убедитесь, что docker-compose запущен.")
        return

    results: list[TierResult] = []

    for i, rpm in enumerate(args.tiers):
        result = await run_tier(args.host, rpm, args.duration, args.concurrency)
        results.append(result)
        print(result.summary())

        # Пауза между уровнями для стабилизации очереди
        if i < len(args.tiers) - 1:
            print(f"\n⏸  Пауза {args.pause} сек (очистка очереди Celery)...")
            await asyncio.sleep(args.pause)

    # Итоговая сводная таблица
    print("\n")
    print("╔════════════════════════════════════════════════════════════════════════╗")
    print("║                      СВОДНАЯ ТАБЛИЦА РЕЗУЛЬТАТОВ                     ║")
    print("╠══════════╦══════════╦══════════╦══════════╦══════════╦════════════════╣")
    print("║  RPM     ║  RPS    ║  p50(ms) ║  p95(ms) ║  p99(ms) ║  Ошибки (%)   ║")
    print("╠══════════╬══════════╬══════════╬══════════╬══════════╬════════════════╣")
    for r in results:
        print(f"║  {r.tier_rpm:<7} ║  {r.actual_rps:<7.1f} ║  {r.percentile(50):<7.1f} ║  "
              f"{r.percentile(95):<7.1f} ║  {r.percentile(99):<7.1f} ║  {r.error_rate:<13.1f} ║")
    print("╚══════════╩══════════╩══════════╩══════════╩══════════╩════════════════╝")

    # Вывод вердикта
    print("\n📋 ЗАКЛЮЧЕНИЕ:")
    for r in results:
        if r.error_rate == 0 and r.percentile(95) < 500:
            verdict = "✅ ОТЛИЧНО — все запросы обработаны, latency в норме"
        elif r.error_rate < 1 and r.percentile(95) < 1000:
            verdict = "✅ ХОРОШО — единичные ошибки, допустимая latency"
        elif r.error_rate < 5 and r.percentile(95) < 2000:
            verdict = "⚠️  ДОПУСТИМО — есть деградация, но система работает"
        elif r.error_rate < 10:
            verdict = "⚠️  ДЕГРАДАЦИЯ — заметный рост ошибок и latency"
        else:
            verdict = "❌ КРИТИЧНО — система не справляется с нагрузкой"
        print(f"  {r.tier_rpm:>5} RPM: {verdict}")


if __name__ == "__main__":
    asyncio.run(main())
