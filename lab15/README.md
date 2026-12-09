# Лабораторная №15 — NoSQL-подсистема «Регистрация на дисциплины» (MongoDB)

Вариант 3: учебные курсы, регистрация, уникальность пары «студент — курс» в семестре.

## Модель данных
Коллекция `lab15_demo.enrollments`:
```json
{"studentId": 1001, "courseId": 501, "semester": 5, "status": "active", "createdAt": "2025-..."}
```
Индексы:
- `uniq_student_course_semester` — `{studentId, courseId, semester}`, unique (запрет повторной регистрации);
- `course_semester_idx` — `{courseId, semester}` (оптимизация, создаётся в `benchmark.py`).

## Сценарии доступа
1. Все дисциплины студента — `find({studentId})`.
2. Список студентов курса в семестре — `find({courseId, semester, status: "active"})`.
3. Самые загруженные курсы семестра — агрегация `$match → $group → $sort → $limit`.

## Файлы
| Файл | Назначение |
|---|---|
| `db.py` | подключение, чтение `.env`, уникальный индекс |
| `setup_users.py` | создание пользователей: `lab_admin` (root), `lab_app` (readWrite), `lab_reader` (read) |
| `load_data.py` | 4800 синтетических записей (студенты 1001–1100, курсы 501–560, семестры 1–8) |
| `app.py` | CRUD, 3 сценария, E11000, explain, сценарий отказа |
| `tests.py` | 6 функциональных тестов → `results/test_results.csv` |
| `benchmark.py` | 3×200 операций до/после индекса → `results/benchmark_raw.csv`, `results/p95_chart.png` |

## Запуск (macOS)
```bash
# 1. Установка MongoDB (один раз)
brew tap mongodb/brew
brew install mongodb-community mongosh

# 2. Терминал 1: запуск сервера с проверкой прав (не закрывать)
mkdir -p data/db
mongod --dbpath data/db --auth --bind_ip 127.0.0.1

# 3. Терминал 2: окружение Python
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env

# 4. Пользователи, данные, демонстрация, тесты, замер
python setup_users.py
python load_data.py
python app.py demo
python tests.py
python benchmark.py
```

## Сценарий отказа
1. В терминале 2: `python app.py wait`.
2. В терминале 1 остановить сервер `Ctrl+C` — приложение выводит контролируемую ошибку.
3. Снова запустить `mongod --dbpath data/db --auth --bind_ip 127.0.0.1` — выводится время простоя.

Репликация не используется (один узел): при отказе данные недоступны до перезапуска; план восстановления — перезапуск `mongod`, резервная копия `mongodump`/`mongorestore`.

## Ограничения
- Уникальный индекс не контролирует вместимость курса — нужна атомарная операция или транзакция.
- Бенчмарк последовательный (один клиент), а не конкурентная нагрузка.
- Пароли в `.env.example` — заглушки; реальный `.env` в репозиторий не загружается.
