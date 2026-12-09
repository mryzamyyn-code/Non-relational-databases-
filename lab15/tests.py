"""Протокол функционального тестирования (раздел 5). Результат: results/test_results.csv"""
import csv
import os
from pymongo import MongoClient
from pymongo.errors import DuplicateKeyError, OperationFailure
from db import get_client, get_collection, ensure_indexes
import app

K = app.DEMO
results = []


def record(name, expected, actual, passed):
    status = "PASS" if passed else "FAIL"
    results.append((name, expected, actual, status))
    print(f"[{status}] {name}: ожидалось «{expected}», факт «{actual}»")


client = get_client()
coll = get_collection(client)
ensure_indexes(coll)
app.unenroll(coll, **K)

# 1. Создание
app.enroll(coll, **K)
found = coll.count_documents(K)
record("Создание записи", "Запись создана", f"найдено {found}", found == 1)

# 2. Повтор ключа
try:
    app.enroll(coll, **K)
    record("Повтор ключа", "E11000", "дубль вставлен", False)
except DuplicateKeyError as e:
    record("Повтор ключа", "E11000", f"DuplicateKeyError, код {e.code}", e.code == 11000)

# 3. Чтение и изменение
rows = app.student_enrollments(coll, K["studentId"])
app.set_status(coll, **K, status="cancelled")
doc = coll.find_one(K)
ok = len(rows) == 1 and rows[0]["courseId"] == 501 and doc["status"] == "cancelled"
record("Чтение и изменение", "Верные данные и статус",
       f"прочитано {len(rows)}, статус {doc['status']}", ok)

# 4. Удаление
deleted = app.unenroll(coll, **K)
left = coll.count_documents(K)
record("Удаление", "Запись отсутствует", f"удалено {deleted}, осталось {left}",
       deleted == 1 and left == 0)

# 5. Запрещённая запись (пользователь только для чтения)
ro_client = get_client("MONGO_RO_URI")
ro_coll = get_collection(ro_client)
try:
    ro_coll.insert_one({**K, "status": "hack"})
    app.unenroll(coll, **K)
    record("Запрещённая запись", "Отказ в доступе",
           "запись прошла! mongod запущен без --auth?", False)
except OperationFailure as e:
    record("Запрещённая запись", "Отказ в доступе", f"OperationFailure, код {e.code}", e.code == 13)
ro_client.close()

# 6. Недоступность БД (неверный порт — имитация, рабочую БД не трогаем)
bad_client = MongoClient("mongodb://localhost:27999/", serverSelectionTimeoutMS=1000)
ok, msg = app.safe_student_enrollments(get_collection(bad_client), 1001)
record("Недоступность БД", "Контролируемая ошибка", msg, not ok)
bad_client.close()
client.close()

os.makedirs("results", exist_ok=True)
with open("results/test_results.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f)
    w.writerow(["Тест", "Ожидаемый результат", "Факт", "Статус"])
    w.writerows(results)
passed = sum(r[3] == "PASS" for r in results)
print(f"\nИтого: {passed}/{len(results)} PASS. Сохранено в results/test_results.csv")
