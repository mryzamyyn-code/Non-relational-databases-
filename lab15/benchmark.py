"""Проверка производительности (раздел 6).
Частый запрос — сценарий 2: find({courseId, semester}).
Режим «До»: только обязательный уникальный индекс (запрос идёт полным сканированием).
Режим «После»: добавлен индекс {courseId: 1, semester: 1}.
3 повтора по 200 операций в каждом режиме, прогрев 30 запросов.
"""
import csv
import os
from math import ceil
from time import perf_counter
from pymongo.errors import PyMongoError
from db import get_client, get_collection, ensure_indexes

OPT_INDEX = "course_semester_idx"
OPS, REPEATS, WARMUP = 200, 3, 30


def query(coll, i):
    return list(coll.find({"courseId": 501 + i % 60, "semester": 1 + i % 8}, {"_id": 0}))


def pct(lat, q):
    return lat[ceil(q * len(lat)) - 1] if lat else None


def run_once(coll):
    lat, errors = [], 0
    start = perf_counter()
    for i in range(OPS):
        t = perf_counter()
        try:
            query(coll, i)
            lat.append((perf_counter() - t) * 1000)
        except PyMongoError:
            errors += 1
    elapsed = perf_counter() - start
    lat.sort()
    return {"p50": pct(lat, 0.5), "p95": pct(lat, 0.95), "p99": pct(lat, 0.99),
            "ops": len(lat) / elapsed, "errors": errors}


def docs_examined(coll):
    s = coll.find({"courseId": 510, "semester": 3}).explain().get("executionStats", {})
    return s.get("totalDocsExamined"), s.get("nReturned")


def run_mode(coll, mode):
    for i in range(WARMUP):
        query(coll, i)
    examined, returned = docs_examined(coll)
    print(f"\n{mode}: explain -> просмотрено {examined} документов, возвращено {returned}")
    rows = []
    for r in range(1, REPEATS + 1):
        m = run_once(coll)
        rows.append([mode, r, round(m["p50"], 3), round(m["p95"], 3), round(m["p99"], 3),
                     round(m["ops"], 1), m["errors"], examined])
        print(f"  повтор {r}: P50={m['p50']:.3f} P95={m['p95']:.3f} P99={m['p99']:.3f} мс, "
              f"{m['ops']:.1f} оп/с, ошибок {m['errors']}")
    return rows


def main():
    client = get_client()
    client.admin.command("ping")
    coll = get_collection(client)
    n = coll.count_documents({})
    if n < 1000:
        raise SystemExit(f"Записей {n} < 1000. Сначала запустите: python load_data.py")
    print(f"Записей: {n}")
    ensure_indexes(coll)  # уникальный индекс НЕ удаляем

    if OPT_INDEX in coll.index_information():
        coll.drop_index(OPT_INDEX)
    rows = run_mode(coll, "До")

    coll.create_index([("courseId", 1), ("semester", 1)], name=OPT_INDEX)
    rows += run_mode(coll, "После")
    client.close()

    os.makedirs("results", exist_ok=True)
    with open("results/benchmark_raw.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["Режим", "Повтор", "P50_ms", "P95_ms", "P99_ms", "ops_per_s", "errors",
                    "docs_examined"])
        w.writerows(rows)
    print("\nСырые измерения: results/benchmark_raw.csv")

    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        labels = [f"{r[0]}-{r[1]}" for r in rows]
        colors = ["#d9534f" if r[0] == "До" else "#5cb85c" for r in rows]
        plt.figure(figsize=(7, 4))
        plt.bar(labels, [r[3] for r in rows], color=colors)
        plt.ylabel("P95, мс")
        plt.title("P95 запроса find({courseId, semester}): до и после индекса")
        plt.tight_layout()
        plt.savefig("results/p95_chart.png", dpi=150)
        print("График: results/p95_chart.png")
    except ImportError:
        print("matplotlib не установлен — график пропущен")


if __name__ == "__main__":
    main()
