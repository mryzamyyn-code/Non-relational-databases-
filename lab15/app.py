"""NoSQL-подсистема «Регистрация на дисциплины» (MongoDB).

Команды:
  python app.py demo     — версии, объём данных, 3 сценария доступа, CRUD, ошибка E11000
  python app.py wait     — ждёт восстановления БД и измеряет время простоя
"""
import sys
import time
from datetime import datetime
import pymongo
from pymongo.errors import DuplicateKeyError, PyMongoError, ServerSelectionTimeoutError
from db import get_client, get_collection, ensure_indexes

DEMO = {"studentId": 9001, "courseId": 501, "semester": 5}  # тестовый ключ вне синтетических данных


# ---------- CRUD ----------
def enroll(coll, studentId, courseId, semester):
    """CREATE: регистрация. Повтор ключа -> DuplicateKeyError (E11000)."""
    doc = {"studentId": studentId, "courseId": courseId, "semester": semester,
           "status": "active", "createdAt": datetime.utcnow()}
    return coll.insert_one(doc).inserted_id


def set_status(coll, studentId, courseId, semester, status):
    """UPDATE: изменение статуса."""
    res = coll.update_one({"studentId": studentId, "courseId": courseId, "semester": semester},
                          {"$set": {"status": status}})
    return res.modified_count


def unenroll(coll, studentId, courseId, semester):
    """DELETE: удаление одной записи."""
    res = coll.delete_one({"studentId": studentId, "courseId": courseId, "semester": semester})
    return res.deleted_count


# ---------- Сценарии доступа (READ) ----------
def student_enrollments(coll, student_id):
    """Сценарий 1: все дисциплины студента (использует уникальный индекс по префиксу studentId)."""
    return list(coll.find({"studentId": student_id}, {"_id": 0}).sort("semester", 1))


def course_list(coll, course_id, semester):
    """Сценарий 2: список студентов курса в семестре."""
    return list(coll.find({"courseId": course_id, "semester": semester, "status": "active"},
                          {"_id": 0, "studentId": 1}))


def active_by_course(coll, semester, top=5):
    """Сценарий 3: агрегация — самые загруженные курсы семестра."""
    pipeline = [
        {"$match": {"semester": semester, "status": "active"}},
        {"$group": {"_id": "$courseId", "students": {"$sum": 1}}},
        {"$sort": {"students": -1}},
        {"$limit": top},
    ]
    return list(coll.aggregate(pipeline))


def safe_student_enrollments(coll, student_id):
    """Обёртка с контролируемой ошибкой при недоступности БД."""
    try:
        return True, student_enrollments(coll, student_id)
    except ServerSelectionTimeoutError:
        return False, "Сервис временно недоступен: нет связи с MongoDB. Повторите позже."
    except PyMongoError as e:
        return False, f"Ошибка базы данных: {type(e).__name__}"


# ---------- Команды ----------
def demo():
    client = get_client()
    coll = get_collection(client)
    info = client.server_info()
    print("=== Версии и объём данных ===")
    print(f"MongoDB: {info['version']}, pymongo: {pymongo.version}, Python: {sys.version.split()[0]}")
    print(f"Записей в enrollments: {coll.count_documents({})}")
    ensure_indexes(coll)
    print("Индексы:", list(coll.index_information().keys()))

    unenroll(coll, **DEMO)  # очистка после прошлых запусков

    print("\n=== CREATE ===")
    print("Вставлено, _id =", enroll(coll, **DEMO))

    print("\n=== Повтор ключа ===")
    try:
        enroll(coll, **DEMO)
        print("ОШИБКА: дубль вставился!")
    except DuplicateKeyError as e:
        print(f"Ожидаемая ошибка E11000 (код {e.code}): повторная регистрация запрещена")

    print("\n=== READ (сценарий 1: дисциплины студента 9001) ===")
    print(student_enrollments(coll, DEMO["studentId"]))

    print("\n=== UPDATE ===")
    print("Изменено записей:", set_status(coll, **DEMO, status="cancelled"))
    print(student_enrollments(coll, DEMO["studentId"]))

    print("\n=== Сценарий 2: студенты курса 510, семестр 3 ===")
    students = course_list(coll, 510, 3)
    print(f"Найдено: {len(students)} ->", [s["studentId"] for s in students][:10])

    print("\n=== Сценарий 3: топ-5 курсов семестра 3 (агрегация) ===")
    for row in active_by_course(coll, 3):
        print(f"курс {row['_id']}: {row['students']} студентов")

    print("\n=== DELETE ===")
    print("Удалено записей:", unenroll(coll, **DEMO))
    print("После удаления:", student_enrollments(coll, DEMO["studentId"]))

    print("\n=== explain() для сценария 1 ===")
    stats = coll.find({"studentId": 1001}).explain().get("executionStats", {})
    print(f"Найдено: {stats.get('nReturned')}, просмотрено документов: "
          f"{stats.get('totalDocsExamined')}, ключей индекса: {stats.get('totalKeysExamined')}, "
          f"время: {stats.get('executionTimeMillis')} мс")
    client.close()


def wait_for_recovery():
    """Сценарий отказа: остановите mongod, затем запустите снова — скрипт измерит простой."""
    client = get_client(timeout_ms=1000)
    coll = get_collection(client)
    print("Слежу за БД (Ctrl+C — выход). Остановите и снова запустите mongod...")
    down_since = None
    try:
        while True:
            ok, result = safe_student_enrollments(coll, 1001)
            now = time.time()
            if not ok and down_since is None:
                down_since = now
                print(time.strftime("%H:%M:%S"), "БД НЕДОСТУПНА ->", result)
            elif ok and down_since is not None:
                print(time.strftime("%H:%M:%S"),
                      f"БД восстановлена. Время простоя: {now - down_since:.1f} с")
                down_since = None
            time.sleep(0.5)
    except KeyboardInterrupt:
        print("\nВыход.")
    finally:
        client.close()


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "demo"
    try:
        if cmd == "demo":
            demo()
        elif cmd == "wait":
            wait_for_recovery()
        else:
            print(__doc__)
    except ServerSelectionTimeoutError:
        print("Контролируемая ошибка: MongoDB недоступна. Проверьте, что mongod запущен.")
        sys.exit(1)