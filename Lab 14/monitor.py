"""Этап 1. Сбор клиентских метрик MongoDB.

Вариант 2 «Расписание»: поиск расписания группы по group_id.
  1. Создаёт N_RECORDS синтетических документов расписания (source=lab14).
  2. Делает N_RUNS запусков по N_REQUESTS чтений БЕЗ индекса (с прогревом).
  3. Создаёт индекс {source: 1, group_id: 1} и делает ещё один запуск.
  4. Пишет измерения в metrics.csv, сводку запусков — в runs.csv.
"""
import argparse
import csv
import random
import sys
import time
from datetime import datetime, timezone

from pymongo import ASCENDING, MongoClient
from pymongo.errors import PyMongoError

import config

DAYS = ["Понедельник", "Вторник", "Среда", "Четверг", "Пятница", "Суббота"]
SLOTS = ["08:00", "09:50", "11:40", "13:50", "15:40", "17:30"]
SUBJECTS = [
    "Проектирование NoSQL-технологий", "Компьютерные сети", "Java-программирование",
    "Информационная безопасность", "Теория принятия решений", "Базы данных",
    "Web-разработка", "Математическая статистика", "Английский язык",
    "Операционные системы",
]
LESSON_TYPES = ["лекция", "практика", "лабораторная"]
PROGRAMS = ["ИС", "ВТ", "ПИ", "АУ", "ТП"]


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def make_schedule(group_id: int, rnd: random.Random) -> dict:
    """Синтетический документ: недельное расписание одной учебной группы."""
    program = PROGRAMS[group_id % len(PROGRAMS)]
    year = 22 + group_id % 4
    lessons = []
    for _ in range(rnd.randint(10, 16)):
        lessons.append({
            "day": rnd.choice(DAYS),
            "time": rnd.choice(SLOTS),
            "subject": rnd.choice(SUBJECTS),
            "type": rnd.choice(LESSON_TYPES),
            "room": f"{rnd.randint(1, 5)}{rnd.randint(1, 4)}{rnd.randint(0, 9):02d}",
            "teacher_id": rnd.randint(1, 80),
        })
    return {
        "source": config.SOURCE,
        "group_id": group_id,
        "group_name": f"{program} {year}-{group_id % 30 + 1:02d}",
        "semester": "2026-2027 / 1",
        "lessons": lessons,
        "updated_at": datetime.now(timezone.utc),
    }


def drop_lab_index(coll) -> None:
    if config.INDEX_NAME in coll.index_information():
        coll.drop_index(config.INDEX_NAME)


def prepare_data(coll, n_records: int) -> None:
    rnd = random.Random(config.SEED)
    drop_lab_index(coll)
    coll.delete_many({"source": config.SOURCE})
    coll.insert_many([make_schedule(i, rnd) for i in range(n_records)])
    print(f"Создано документов: {coll.count_documents({'source': config.SOURCE})}")


def one_request(coll, group_id: int):
    """Один поиск расписания; возвращает (latency_ms, success, error)."""
    started = time.perf_counter()
    success, error = 1, ""
    try:
        doc = coll.find_one({"source": config.SOURCE, config.KEY_FIELD: group_id})
        if doc is None:
            success, error = 0, "not_found"
    except PyMongoError as exc:
        success, error = 0, type(exc).__name__
    return (time.perf_counter() - started) * 1000, success, error


def run_series(coll, run_no, phase, n_requests, n_records, writer) -> dict:
    rnd = random.Random(config.SEED * 100 + run_no)
    for _ in range(config.WARMUP):
        one_request(coll, rnd.randrange(n_records))

    started_at = now_iso()
    t0 = time.perf_counter()
    errors = 0
    for i in range(1, n_requests + 1):
        group_id = rnd.randrange(n_records)
        latency, success, error = one_request(coll, group_id)
        errors += 1 - success
        writer.writerow([run_no, phase, i, now_iso(), group_id,
                         round(latency, 3), success, error])
    duration = time.perf_counter() - t0
    info = {
        "run": run_no, "phase": phase, "requests": n_requests, "errors": errors,
        "started_at": started_at, "finished_at": now_iso(),
        "duration_s": round(duration, 4),
        "throughput_rps": round((n_requests - errors) / duration, 2) if duration else 0,
    }
    print(f"  запуск {run_no} [{phase}]: {n_requests} запросов, ошибок {errors}, "
          f"{info['duration_s']} с, {info['throughput_rps']} оп/с")
    return info


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--records", type=int, default=config.N_RECORDS)
    parser.add_argument("--requests", type=int, default=config.N_REQUESTS)
    parser.add_argument("--runs", type=int, default=config.N_RUNS)
    parser.add_argument("--no-index-run", action="store_true")
    args = parser.parse_args()

    client = MongoClient(config.MONGO_URI, serverSelectionTimeoutMS=3000)
    try:
        client.admin.command("ping")
    except PyMongoError as exc:
        print(f"Нет подключения к MongoDB ({config.MONGO_URI}): {exc}", file=sys.stderr)
        print("Проверьте, что служба MongoDB запущена и MONGO_URI задан верно.",
              file=sys.stderr)
        return 1

    coll = client[config.DB_NAME][config.COLLECTION]
    prepare_data(coll, args.records)

    runs = []
    with open(config.METRICS_CSV, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["run", "phase", "request_no", "timestamp", "group_id",
                         "latency_ms", "success", "error"])
        print("Сбор метрик без индекса:")
        for run_no in range(1, args.runs + 1):
            runs.append(run_series(coll, run_no, "no_index", args.requests,
                                   args.records, writer))
        if not args.no_index_run:
            coll.create_index([("source", ASCENDING), (config.KEY_FIELD, ASCENDING)],
                              name=config.INDEX_NAME)
            print("Создан индекс {source: 1, group_id: 1}. Сбор метрик с индексом:")
            runs.append(run_series(coll, args.runs + 1, "with_index", args.requests,
                                   args.records, writer))

    with open(config.RUNS_CSV, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(runs[0].keys()))
        writer.writeheader()
        writer.writerows(runs)

    client.close()
    print(f"Готово: {config.METRICS_CSV.name}, {config.RUNS_CSV.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())