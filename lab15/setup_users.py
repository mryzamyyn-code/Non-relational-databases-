"""Создаёт пользователей MongoDB: администратора, приложение (readWrite) и читателя (read).
Запускать один раз после первого старта mongod с флагом --auth."""
import os
from pymongo import MongoClient
from pymongo.errors import OperationFailure
from db import DB_NAME  # noqa: импорт также загружает .env

HOST = os.environ.get("MONGO_HOST", "localhost:27017")
ADMIN_USER = os.environ["MONGO_ADMIN_USER"]
ADMIN_PASS = os.environ["MONGO_ADMIN_PASS"]

# 1. Администратор (localhost exception: пока пользователей нет, можно создать первого)
client = MongoClient(f"mongodb://{HOST}/", serverSelectionTimeoutMS=3000)
try:
    client.admin.command("createUser", ADMIN_USER, pwd=ADMIN_PASS,
                         roles=[{"role": "root", "db": "admin"}])
    print(f"Создан администратор {ADMIN_USER}")
except OperationFailure as e:
    print(f"Администратор уже существует (код {e.code}) — продолжаю")
client.close()

# 2. Пользователи приложения
client = MongoClient(f"mongodb://{HOST}/", username=ADMIN_USER, password=ADMIN_PASS,
                     authSource="admin", serverSelectionTimeoutMS=3000)
db = client[DB_NAME]
users = [
    ("lab_app", os.environ["MONGO_APP_PASS"], "readWrite"),
    ("lab_reader", os.environ["MONGO_RO_PASS"], "read"),
]
for name, pwd, role in users:
    roles = [{"role": role, "db": DB_NAME}]
    try:
        db.command("createUser", name, pwd=pwd, roles=roles)
        print(f"Создан пользователь {name} с ролью {role}")
    except OperationFailure as e:
        if "already exists" in str(e):
            db.command("updateUser", name, pwd=pwd, roles=roles)
            print(f"Пользователь {name} уже был — пароль и роль обновлены")
        else:
            raise
client.close()
print("Готово.")
