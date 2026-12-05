"""Общие настройки лабораторной №14, вариант 2 «Расписание» (ключ group_id)."""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent


def load_env(path: Path = BASE_DIR / ".env") -> None:
    """Простейшая загрузка .env без сторонних библиотек."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


load_env()

# --- Подключение (секреты только в .env / переменных окружения) ---
MONGO_URI = os.getenv("MONGO_URI", "mongodb://localhost:27017")
DB_NAME = "lab14_monitoring"          # отдельная учебная база
COLLECTION = "schedules"              # вариант 2: расписание
SOURCE = "lab14"                      # метка учебных документов
KEY_FIELD = "group_id"                # ключ поиска по варианту
INDEX_NAME = "source_1_group_id_1"

# --- Параметры эксперимента ---
N_RECORDS = int(os.getenv("LAB14_RECORDS", 500))    # 300–1000 синтетических записей
N_REQUESTS = int(os.getenv("LAB14_REQUESTS", 200))  # 120–300 измерений на запуск
N_RUNS = int(os.getenv("LAB14_RUNS", 3))            # три повторных запуска
WARMUP = int(os.getenv("LAB14_WARMUP", 20))         # прогрев, в CSV не пишется
SEED = 14

# --- Учебное SLO ---
SLO_P95_MS = float(os.getenv("LAB14_SLO_P95_MS", 50))
SLO_ERROR_RATE_PCT = float(os.getenv("LAB14_SLO_ERROR_PCT", 1))

# --- Файлы ---
METRICS_CSV = BASE_DIR / "metrics.csv"
RUNS_CSV = BASE_DIR / "runs.csv"
STATS_CSV = BASE_DIR / "stats.csv"
DIAG_JSON = BASE_DIR / "diagnostics.json"
CHARTS_DIR = BASE_DIR / "charts"

# --- Данные для титульного листа отчёта ---
STUDENT = os.getenv("LAB14_STUDENT", "Абдукимова Мехруза")
GROUP = os.getenv("LAB14_GROUP", "ИС 24-21")
TEACHER = os.getenv("LAB14_TEACHER", "")
GITHUB_URL = os.getenv("GITHUB_URL", "")