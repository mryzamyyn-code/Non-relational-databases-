# Лабораторная работа №14 — набор метрик и дашборд мониторинга MongoDB

**Дисциплина:** Проектирование и применение NoSQL-технологий
**Студент:** Абдукимова Мехруза, группа ИС 24-21
**Вариант 2:** «Расписание» — поиск расписания группы по `group_id`

## Схема
MongoDB (lab14_monitoring.schedules) → monitor.py → metrics.csv → dashboard.py → charts/ → make_report.py → report.pdf

## Запуск
    pip install -r requirements.txt
    copy .env.example .env
    python run_all.py

Или по шагам: `monitor.py` → `dashboard.py` → `diagnose.py` → `make_report.py`.
Диагностика в mongosh: `mongosh "mongodb://localhost:27017" diagnostics.mongosh.js`

## Метрики
* latency — время одного find_one (time.perf_counter), мс
* P50/P95/P99 — дискретная оценка процентиля
* error rate = ошибки / все запросы × 100 %
* throughput = успешные запросы / длительность запуска, оп/с

## SLO и алерты
SLO: P95 ≤ 50 мс и error rate < 1 % в окне 5 минут.
* HighLatencyP95 — P95 > 50 мс в течение 5 минут
* HighErrorRate — ошибки > 1 % за 5 минут (при ≥ 50 запросах)

## Безопасность
Отдельная база lab14_monitoring, удаляются только документы source: "lab14",
данные синтетические, MONGO_URI хранится в .env (не публикуется).