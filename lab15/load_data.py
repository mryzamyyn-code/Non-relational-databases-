"""Загрузка синтетических данных: студенты 1001–1100, курсы 501–560, семестры 1–8."""
import random
from datetime import datetime, timedelta
from db import get_client, get_collection, ensure_indexes

random.seed(42)  # одинаковые данные при каждом запуске — воспроизводимость

client = get_client()
client.admin.command("ping")
coll = get_collection(client)

coll.delete_many({})
ensure_indexes(coll)

statuses = ["active"] * 7 + ["cancelled", "completed", "completed"]
start_date = datetime(2024, 9, 1)
docs = []
for student_id in range(1001, 1101):
    for semester in range(1, 9):
        for course_id in random.sample(range(501, 561), 6):
            docs.append({
                "studentId": student_id,
                "courseId": course_id,
                "semester": semester,
                "status": random.choice(statuses),
                "createdAt": start_date + timedelta(days=random.randint(0, 700)),
            })

coll.insert_many(docs)
print(f"Загружено записей: {coll.count_documents({})}")
print("Индексы:", list(coll.index_information().keys()))
client.close()
