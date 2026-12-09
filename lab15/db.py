"""Общие функции: чтение .env, подключение к MongoDB, индексы."""
import os
from pymongo import MongoClient, ASCENDING

DB_NAME = "lab15_demo"
UNIQUE_INDEX = "uniq_student_course_semester"


def load_env(path=".env"):
    """Простой загрузчик .env без дополнительных библиотек."""
    if not os.path.exists(path):
        return
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip())


load_env()


def get_client(uri_var="MONGO_URI", timeout_ms=3000):
    uri = os.environ.get(uri_var)
    if not uri:
        raise SystemExit(f"Не задана переменная {uri_var}. Создайте .env из .env.example")
    return MongoClient(uri, serverSelectionTimeoutMS=timeout_ms)


def get_collection(client):
    return client[DB_NAME]["enrollments"]


def ensure_indexes(coll):
    """Уникальный составной индекс: один студент — один курс — один семестр."""
    coll.create_index(
        [("studentId", ASCENDING), ("courseId", ASCENDING), ("semester", ASCENDING)],
        unique=True,
        name=UNIQUE_INDEX,
    )
