"""Этап 5. Автоматическая сборка отчёта report.docx (и report.pdf, если возможно).

Порядок: monitor.py -> dashboard.py -> diagnose.py -> make_report.py
"""
import csv
import json
import shutil
import subprocess
import sys
from datetime import date

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import FancyBboxPatch  # noqa: E402
from docx import Document  # noqa: E402
from docx.enum.table import WD_TABLE_ALIGNMENT  # noqa: E402
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK  # noqa: E402
from docx.oxml.ns import qn  # noqa: E402
from docx.shared import Cm, Pt  # noqa: E402

import config  # noqa: E402

FONT = "Times New Roman"
REPORT_DOCX = config.BASE_DIR / "report.docx"
REPORT_PDF = config.BASE_DIR / "report.pdf"
fig_no = 0
tab_no = 0


def load_data():
    missing = [p.name for p in (config.STATS_CSV, config.RUNS_CSV, config.DIAG_JSON)
               if not p.exists()]
    if missing:
        sys.exit("Не найдены файлы: " + ", ".join(missing) +
                 "\nСначала выполните monitor.py, dashboard.py и diagnose.py.")
    with open(config.STATS_CSV, encoding="utf-8") as f:
        stats = list(csv.DictReader(f))
    for s in stats:
        for k in ("requests", "errors"):
            s[k] = int(s[k])
        for k in ("error_rate_pct", "mean_ms", "p50_ms", "p95_ms", "p99_ms", "max_ms",
                  "duration_s", "throughput_rps"):
            s[k] = float(s[k]) if s[k] not in ("", "None") else None
    diag = json.loads(config.DIAG_JSON.read_text(encoding="utf-8"))
    return stats, diag


def fmt(x, nd=3):
    return "—" if x is None else f"{x:.{nd}f}".replace(".", ",")


def change_pct(old, new):
    if not old:
        return None
    return (new - old) / old * 100


# ---------------- docx helpers ----------------

def set_font(run, size=14, bold=False, italic=False, name=FONT):
    run.font.name = name
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.italic = italic
    rpr = run._element.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = rpr.makeelement(qn("w:rFonts"), {})
        rpr.append(rfonts)
    for attr in ("w:ascii", "w:hAnsi", "w:eastAsia", "w:cs"):
        rfonts.set(qn(attr), name)


def para(doc, text="", indent=True, align=WD_ALIGN_PARAGRAPH.JUSTIFY, size=14,
         bold=False, italic=False, space_after=0):
    p = doc.add_paragraph()
    p.alignment = align
    pf = p.paragraph_format
    pf.first_line_indent = Cm(1.25) if indent else Cm(0)
    pf.space_after = Pt(space_after)
    pf.space_before = Pt(0)
    pf.line_spacing = 1.15
    if text:
        set_font(p.add_run(text), size=size, bold=bold, italic=italic)
    return p


def rich(doc, parts, indent=True):
    p = para(doc, indent=indent)
    for text, bold in parts:
        set_font(p.add_run(text), bold=bold)
    return p


def heading(doc, text):
    p = para(doc, text, indent=False, align=WD_ALIGN_PARAGRAPH.LEFT, bold=True)
    p.paragraph_format.space_before = Pt(10)
    p.paragraph_format.space_after = Pt(4)
    p.paragraph_format.keep_with_next = True
    return p


def bullets(doc, items):
    for item in items:
        p = para(doc, indent=False)
        p.paragraph_format.left_indent = Cm(1.25)
        p.paragraph_format.first_line_indent = Cm(-0.5)
        set_font(p.add_run("– " + item))


def table(doc, header, rows, widths=None, size=12):
    t = doc.add_table(rows=1, cols=len(header))
    t.style = "Table Grid"
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    for i, h in enumerate(header):
        cell = t.rows[0].cells[i]
        cell.text = ""
        set_font(cell.paragraphs[0].add_run(h), size=size, bold=True)
        cell.paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER
    for row in rows:
        cells = t.add_row().cells
        for i, v in enumerate(row):
            cells[i].text = ""
            set_font(cells[i].paragraphs[0].add_run(str(v)), size=size)
            cells[i].paragraphs[0].alignment = (WD_ALIGN_PARAGRAPH.LEFT if i == 0
                                                else WD_ALIGN_PARAGRAPH.CENTER)
    if widths:
        for row in t.rows:
            for i, w in enumerate(widths):
                row.cells[i].width = Cm(w)
    para(doc, "", indent=False, space_after=4)
    return t


def table_caption(doc, text):
    global tab_no
    tab_no += 1
    p = para(doc, f"Таблица {tab_no} – {text}", indent=False, align=WD_ALIGN_PARAGRAPH.LEFT)
    p.paragraph_format.keep_with_next = True
    p.paragraph_format.space_before = Pt(6)


def figure(doc, path, caption, width_cm=16):
    global fig_no
    if not path.exists():
        para(doc, f"[нет файла {path.name}]", indent=False)
        return
    fig_no += 1
    p = para(doc, indent=False, align=WD_ALIGN_PARAGRAPH.CENTER)
    p.paragraph_format.keep_with_next = True
    p.add_run().add_picture(str(path), width=Cm(width_cm))
    para(doc, f"Рисунок {fig_no} – {caption}", indent=False,
         align=WD_ALIGN_PARAGRAPH.CENTER, space_after=6)


def code(doc, text):
    for line in text.strip("\n").split("\n"):
        p = para(doc, indent=False, align=WD_ALIGN_PARAGRAPH.LEFT)
        p.paragraph_format.line_spacing = 1.0
        p.paragraph_format.left_indent = Cm(0.5)
        set_font(p.add_run(line if line else " "), size=10, name="Courier New")
    para(doc, "", indent=False, space_after=4)


def page_break(doc):
    doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)


def draw_architecture(path):
    fig, ax = plt.subplots(figsize=(11, 3.6))
    ax.set_xlim(0, 11)
    ax.set_ylim(0, 3.6)
    ax.axis("off")
    boxes = [
        (0.2, 1.8, "MongoDB\nlab14_monitoring\n.schedules"),
        (2.55, 1.8, "monitor.py\nклиентский таймер\nperf_counter()"),
        (4.9, 1.8, "metrics.csv\nruns.csv"),
        (7.25, 1.8, "dashboard.py\nP50/P95/P99,\nerror rate, throughput"),
        (2.55, 0.2, "diagnose.py /\nmongosh: serverStatus,\nexplain()"),
        (4.9, 0.2, "diagnostics.json"),
        (7.25, 0.2, "make_report.py\nreport.docx / .pdf"),
    ]
    for x, y, text in boxes:
        ax.add_patch(FancyBboxPatch((x, y), 2.0, 1.3, boxstyle="round,pad=0.05",
                                    fc="#e8f0fd", ec="#2a6fdb", lw=1.5))
        ax.text(x + 1.0, y + 0.65, text, ha="center", va="center", fontsize=9)
    ax.add_patch(FancyBboxPatch((9.55, 1.8), 1.3, 1.3, boxstyle="round,pad=0.05",
                                fc="#eaf7ee", ec="#3a9d5d", lw=1.5))
    ax.text(10.2, 2.45, "charts/\nдашборд", ha="center", va="center", fontsize=9)
    arrows = [((2.2, 2.45), (2.55, 2.45)), ((4.55, 2.45), (4.9, 2.45)),
              ((6.9, 2.45), (7.25, 2.45)), ((9.25, 2.45), (9.55, 2.45)),
              ((1.2, 1.8), (2.55, 0.85)), ((4.55, 0.85), (4.9, 0.85)),
              ((6.9, 0.85), (7.25, 0.85)), ((8.25, 1.8), (8.25, 1.5))]
    for (x1, y1), (x2, y2) in arrows:
        ax.annotate("", xy=(x2, y2), xytext=(x1, y1),
                    arrowprops=dict(arrowstyle="->", color="#333", lw=1.3))
    fig.tight_layout()
    fig.savefig(path, dpi=160)
    plt.close(fig)


def build(stats, diag):
    per_run = [s for s in stats if s["run"] != "all" and s["phase"] == "no_index"]
    base = next(s for s in stats if s["label"] == "Итого без индекса")
    idx = next((s for s in stats if s["label"] == "Итого с индексом"), None)
    before = diag["explain_before_index"]
    after = diag["explain_after_index"]
    ss = diag["server_status"]

    doc = Document()
    sec = doc.sections[0]
    sec.left_margin, sec.right_margin = Cm(3), Cm(1.5)
    sec.top_margin, sec.bottom_margin = Cm(2), Cm(2)
    normal = doc.styles["Normal"]
    normal.font.name = FONT
    normal.font.size = Pt(14)
    normal.element.rPr.rFonts.set(qn("w:eastAsia"), FONT)

    # ---------- титульный лист ----------
    c = WD_ALIGN_PARAGRAPH.CENTER
    para(doc, "Министерство науки и высшего образования Республики Казахстан",
         indent=False, align=c)
    para(doc, "Алматинский технологический университет", indent=False, align=c, bold=True)
    for _ in range(6):
        para(doc, indent=False)
    para(doc, "ОТЧЁТ", indent=False, align=c, bold=True, size=16)
    para(doc, "по лабораторной работе №14", indent=False, align=c)
    para(doc, "«Создание набора метрик, дашборда/отчёта мониторинга»", indent=False, align=c,
         bold=True)
    para(doc, "Дисциплина: «Проектирование и применение NoSQL-технологий»",
         indent=False, align=c)
    para(doc, "Вариант 2 – «Расписание» (group_id: поиск расписания)", indent=False, align=c)
    for _ in range(5):
        para(doc, indent=False)
    r = WD_ALIGN_PARAGRAPH.RIGHT
    para(doc, f"Выполнила: студентка гр. {config.GROUP}", indent=False, align=r)
    para(doc, config.STUDENT, indent=False, align=r)
    para(doc, "Проверил(а): " + (config.TEACHER or "____________________"),
         indent=False, align=r)
    for _ in range(5):
        para(doc, indent=False)
    para(doc, f"Алматы, {date.today().year}", indent=False, align=c)
    page_break(doc)

    # ---------- 1. цель ----------
    heading(doc, "1. Цель работы и вариант")
    para(doc, "Цель: научиться выбирать эксплуатационные метрики NoSQL-подсистемы, безопасно "
              "собирать измерения на учебном стенде, строить дашборд и формулировать выводы "
              "по наблюдаемости.")
    rich(doc, [("Вариант 2. ", True),
               ("Предметная область – расписание занятий; операция – поиск расписания группы "
                f"по ключу group_id. Коллекция {config.DB_NAME}.{config.COLLECTION}.", False)])
    para(doc, "Результат работы: воспроизводимые Python-скрипты, CSV с измерениями, три графика "
              "и сводный дашборд, таблица SLI, результаты диагностики MongoDB, описание алертов "
              "и runbook.")

    # ---------- 2. теория ----------
    heading(doc, "2. Краткие теоретические сведения")
    para(doc, "Мониторинг – систематический сбор и анализ показателей состояния сервиса. "
              "Метрика – числовая характеристика (время ответа, количество ошибок, память). "
              "Latency – задержка одного запроса; throughput – число успешно завершённых "
              "операций в секунду; error rate – доля ошибочных запросов; P95 – значение "
              "задержки, которое не превышают около 95 % наблюдений. SLI – измеряемый "
              "показатель, SLO – целевой уровень этого показателя. Дашборд – панель графиков "
              "для анализа состояния, алерт – уведомление при выполнении условия.")
    para(doc, "Клиентские метрики (таймер в приложении) показывают задержку с точки зрения "
              "пользователя: в неё входят сеть, драйвер pymongo, сериализация BSON и работа "
              "СУБД. Счётчики serverStatus отражают внутреннее состояние сервера MongoDB "
              "(соединения, количество операций, память) и не показывают, сколько ждал клиент.")

    # ---------- 3. стенд ----------
    heading(doc, "3. Учебный стенд и структура проекта")
    sv = ss.get("version") if ss.get("available") else "см. mongod --version"
    bullets(doc, [
        f"MongoDB Community Server {sv}, локальный экземпляр; отдельная база {config.DB_NAME};",
        "Python 3.10+, библиотеки pymongo, matplotlib, python-docx (requirements.txt);",
        "строка подключения хранится в переменной окружения MONGO_URI (файл .env, "
        "в GitHub попадает только шаблон .env.example);",
        "удаление данных ограничено документами source = \"lab14\".",
    ])
    table_caption(doc, "Структура проекта")
    table(doc, ["Файл", "Назначение"], [
        ["config.py", "общие настройки, загрузка .env, параметры эксперимента, SLO"],
        ["monitor.py", "этап 1: синтетические данные и сбор клиентских метрик"],
        ["dashboard.py", "этап 2: расчёт SLI, графики, дашборд"],
        ["diagnose.py", "этап 3: ping, serverStatus, explain до/после индекса"],
        ["diagnostics.mongosh.js", "те же команды диагностики для mongosh"],
        ["make_report.py", "сборка этого отчёта из результатов"],
        ["metrics.csv, runs.csv", "сырые измерения и длительность запусков"],
        ["stats.csv, diagnostics.json", "рассчитанные SLI и результаты диагностики"],
        ["charts/", "latency.png, histogram.png, results.png, dashboard.png"],
    ], widths=[5, 11.5])

    # ---------- 4. схема ----------
    heading(doc, "4. Архитектура сбора и анализа метрик")
    arch = config.CHARTS_DIR / "architecture.png"
    draw_architecture(arch)
    figure(doc, arch, "Схема сбора метрик: MongoDB → сборщик → CSV → дашборд → отчёт")

    # ---------- 5. методика ----------
    heading(doc, "5. Методика эксперимента")
    n_req = per_run[0]["requests"] if per_run else config.N_REQUESTS
    para(doc, f"Скрипт monitor.py создаёт {diag.get('documents', config.N_RECORDS)} "
              "синтетических документов расписания (одна учебная группа – один документ: "
              "group_id, название группы, семестр и массив из 10–16 занятий с днём, временем, "
              "предметом, типом занятия, аудиторией и обезличенным teacher_id). Персональных "
              "данных нет.")
    para(doc, f"Далее выполняется {len(per_run)} повторных запуска по {n_req} запросов "
              f"find_one({{source: \"lab14\", group_id: X}}) со случайным X без индекса. "
              f"Перед каждым запуском делается прогрев из {config.WARMUP} запросов, которые не "
              "записываются. Затем создаётся индекс {source: 1, group_id: 1} и выполняется ещё "
              "один запуск для сравнения. Для каждого запроса сохраняются номер запуска, время "
              "(UTC), group_id, задержка в миллисекундах (time.perf_counter) и признак успеха. "
              "Неуспехом считается исключение драйвера или отсутствие расписания.")
    para(doc, "Формулы расчёта (dashboard.py):")
    bullets(doc, [
        "Pq – учебная дискретная оценка процентиля: значение отсортированного ряда успешных "
        "задержек с индексом round((n − 1)·q);",
        "error rate = ошибки / все запросы × 100 %;",
        "throughput = успешные запросы / измеренная длительность запуска, оп/с (длительность "
        "измеряется таймером в monitor.py, без прогрева).",
    ])
    para(doc, "Ключевой фрагмент сборщика (одно измерение):")
    code(doc, '''
def one_request(coll, group_id):
    started = time.perf_counter()
    success, error = 1, ""
    try:
        doc = coll.find_one({"source": "lab14", "group_id": group_id})
        if doc is None:
            success, error = 0, "not_found"
    except PyMongoError as exc:
        success, error = 0, type(exc).__name__
    return (time.perf_counter() - started) * 1000, success, error
''')
    para(doc, "Инструкция запуска:")
    code(doc, '''
pip install -r requirements.txt
copy .env.example .env          # Linux/macOS: cp .env.example .env
python monitor.py               # этап 1: metrics.csv, runs.csv
python dashboard.py             # этап 2: stats.csv, charts/*.png
python diagnose.py              # этап 3: diagnostics.json
python make_report.py           # отчёт report.docx / report.pdf
''')

    # ---------- 6. результаты ----------
    heading(doc, "6. Результаты измерений (SLI)")
    table_caption(doc, "SLI по запускам (задержки в мс, throughput в оп/с)")
    rows = []
    for s in stats:
        rows.append([s["label"], s["requests"], s["errors"], fmt(s["error_rate_pct"], 2),
                     fmt(s["mean_ms"]), fmt(s["p50_ms"]), fmt(s["p95_ms"]), fmt(s["p99_ms"]),
                     fmt(s["throughput_rps"], 1)])
    table(doc, ["Запуск", "N", "Ош.", "Err, %", "Ср.", "P50", "P95", "P99", "Оп/с"], rows,
          widths=[4.2, 1.2, 1.1, 1.5, 1.6, 1.6, 1.6, 1.6, 1.9], size=11)

    p95s = [s["p95_ms"] for s in per_run]
    p50s = [s["p50_ms"] for s in per_run]
    thr = [s["throughput_rps"] for s in per_run if s["throughput_rps"]]
    spread95 = (max(p95s) - min(p95s)) / min(p95s) * 100 if p95s and min(p95s) else 0
    spread50 = (max(p50s) - min(p50s)) / min(p50s) * 100 if p50s and min(p50s) else 0
    slowest = max(per_run, key=lambda s: s["p95_ms"])
    para(doc, f"Сравнение повторных запусков без индекса: P50 изменялся в пределах "
              f"{fmt(min(p50s))}–{fmt(max(p50s))} мс (разброс {spread50:.1f} %), P95 – в пределах "
              f"{fmt(min(p95s))}–{fmt(max(p95s))} мс (разброс {spread95:.1f} %); "
              f"throughput – от {fmt(min(thr), 0)} до {fmt(max(thr), 0)} оп/с. "
              f"Наибольший P95 получен в запуске {slowest['run']}. "
              "Медиана стабильнее хвоста распределения: P95 и особенно P99 определяются "
              "несколькими самыми медленными запросами. Различия между запусками объясняются "
              "фоновыми процессами ОС, планировщиком процессора, сборкой мусора Python, "
              "состоянием кэша WiredTiger и файлового кэша, а также тем, что каждый запуск "
              "запрашивает свой случайный набор group_id. При 120–300 измерениях P99 "
              "опирается на 1–3 наблюдения и поэтому нестабилен.")

    figure(doc, config.CHARTS_DIR / "latency.png",
           "Задержка успешных запросов по номеру запроса")
    figure(doc, config.CHARTS_DIR / "histogram.png", "Распределение задержек", width_cm=15)
    figure(doc, config.CHARTS_DIR / "results.png", "Успешные и ошибочные запросы",
           width_cm=13)
    figure(doc, config.CHARTS_DIR / "dashboard.png",
           "Сводный дашборд мониторинга (3 графика и таблица SLI)", width_cm=16.5)

    # ---------- 7. диагностика ----------
    heading(doc, "7. Диагностика MongoDB")
    if ss.get("available"):
        conn, ops, mem = ss["connections"], ss["opcounters"], ss.get("mem_mb", {})
        para(doc, f"Команда ping вернула ok: 1. Данные serverStatus (MongoDB {ss['version']}, "
                  f"uptime {ss['uptime_s']} с):")
        table_caption(doc, "Серверные метрики serverStatus")
        table(doc, ["Показатель", "Значение"], [
            ["connections.current", conn.get("current")],
            ["connections.available", conn.get("available")],
            ["connections.totalCreated", conn.get("totalCreated")],
            ["opcounters.insert", ops.get("insert")],
            ["opcounters.query", ops.get("query")],
            ["opcounters.update", ops.get("update")],
            ["opcounters.delete", ops.get("delete")],
            ["opcounters.command", ops.get("command")],
            ["mem.resident, МБ", mem.get("resident")],
            ["mem.virtual, МБ", mem.get("virtual")],
        ], widths=[8, 6])
        para(doc, "opcounters – накопительные счётчики с момента запуска сервера: они "
                  "показывают сколько операций выполнено, но не сколько длилась каждая. "
                  "Клиентская задержка из metrics.csv, наоборот, отражает время одного запроса "
                  "для приложения, включая сеть и драйвер. Поэтому серверные и клиентские "
                  "метрики дополняют друг друга.")
    else:
        para(doc, "Команда serverStatus недоступна из-за ограничения прав пользователя "
                  f"({ss.get('reason')}). В соответствии с заданием это зафиксировано, анализ "
                  "выполнен по клиентским метрикам.")

    para(doc, f"Запрос find({json.dumps(diag['query'], ensure_ascii=False)}) "
              "анализировался через explain(\"executionStats\") до и после создания индекса "
              "{source: 1, group_id: 1}:")
    table_caption(doc, "Сравнение плана выполнения до и после индекса")
    table(doc, ["Показатель", "До индекса", "После индекса"], [
        ["Стадии плана", " → ".join(reversed(before["stages"])),
         " → ".join(reversed(after["stages"]))],
        ["nReturned", before["nReturned"], after["nReturned"]],
        ["totalDocsExamined", before["totalDocsExamined"], after["totalDocsExamined"]],
        ["totalKeysExamined", before["totalKeysExamined"], after["totalKeysExamined"]],
        ["executionTimeMillis", before["executionTimeMillis"], after["executionTimeMillis"]],
    ], widths=[5.5, 5.5, 5.5])
    para(doc, f"Без индекса MongoDB выполняет полный просмотр коллекции (COLLSCAN): чтобы "
              f"вернуть {before['nReturned']} документ, просмотрено "
              f"{before['totalDocsExamined']} документов. После создания составного индекса "
              f"используется IXSCAN: просмотрено {after['totalKeysExamined']} ключ(а) индекса и "
              f"{after['totalDocsExamined']} документ(а). Explain не является нагрузочным тестом, "
              "а каждый дополнительный индекс увеличивает стоимость записи и потребление памяти, "
              "поэтому индекс создаётся только под реальный частый запрос.")
    if idx:
        d50 = change_pct(base["p50_ms"], idx["p50_ms"])
        d95 = change_pct(base["p95_ms"], idx["p95_ms"])
        para(doc, f"Клиентские метрики подтверждают эффект: P50 изменился с {fmt(base['p50_ms'])} "
                  f"до {fmt(idx['p50_ms'])} мс ({d50:+.1f} %), P95 – с {fmt(base['p95_ms'])} до "
                  f"{fmt(idx['p95_ms'])} мс ({d95:+.1f} %), throughput – с "
                  f"{fmt(base['throughput_rps'], 0)} до {fmt(idx['throughput_rps'], 0)} оп/с.")

    # ---------- 8. SLO и алерты ----------
    heading(doc, "8. SLO, дашборд и алерты")
    para(doc, f"Учебное SLO для сценария «поиск расписания группы»: P95 ≤ "
              f"{config.SLO_P95_MS:.0f} мс и error rate < {config.SLO_ERROR_RATE_PCT:.0f} % "
              "в окне 5 минут. Обоснование: страница расписания – интерактивный сценарий, "
              "пользователь воспринимает ответ до ~200 мс как мгновенный; на обращение к базе "
              f"отводится около четверти этого бюджета ({config.SLO_P95_MS:.0f} мс), остальное – "
              "на сеть, backend и отрисовку. Порог учебный и не является универсальным стандартом.")
    ok95 = base["p95_ms"] <= config.SLO_P95_MS
    okerr = base["error_rate_pct"] < config.SLO_ERROR_RATE_PCT
    para(doc, f"Факт без индекса: P95 = {fmt(base['p95_ms'])} мс – SLO по задержке "
              f"{'выполнено' if ok95 else 'НЕ выполнено'}; error rate = "
              f"{fmt(base['error_rate_pct'], 2)} % – SLO по ошибкам "
              f"{'выполнено' if okerr else 'НЕ выполнено'}.")
    para(doc, "Минимальный дашборд (рисунок 5) содержит: задержки по времени, распределение "
              "задержек, долю успешных/ошибочных запросов и таблицу P50/P95/P99 с error rate "
              "и throughput. При наличии серверной телеметрии на него добавляются "
              "connections.current, mem.resident и скорость роста opcounters.")
    table_caption(doc, "Описание алертов")
    table(doc, ["Алерт", "Условие", "Окно", "Важность"], [
        ["HighLatencyP95", f"P95 задержки поиска расписания > {config.SLO_P95_MS:.0f} мс",
         "5 минут, держится ≥ 5 мин", "warning"],
        ["HighErrorRate", f"ошибки / все запросы > {config.SLO_ERROR_RATE_PCT:.0f} %, "
                          "при ≥ 50 запросах в окне", "5 минут", "critical"],
    ], widths=[4, 6.5, 3.5, 2.5], size=11)
    para(doc, "Однократный всплеск (пауза сборщика мусора, сброс кэша, фоновое резервное "
              "копирование) не означает деградацию сервиса и обычно проходит сам. Если "
              "срабатывать на каждое значение, появится много ложных тревог и дежурный "
              "перестанет на них реагировать. Поэтому указывается окно агрегации (5 минут), "
              "условие должно держаться всё окно, а для error rate задаётся минимальное число "
              "запросов – иначе одна ошибка из десяти запросов даст 10 %.")

    # ---------- 9. runbook ----------
    heading(doc, "9. Runbook")
    table_caption(doc, "Краткий runbook (симптом → проверка → действие → контроль)")
    table(doc, ["Симптом", "Проверка", "Действие", "Контроль"], [
        ["HighLatencyP95: P95 выше порога 5 мин",
         "explain(\"executionStats\") запроса: COLLSCAN? totalDocsExamined ≫ nReturned? "
         "db.currentOp(), connections, mem.resident",
         "создать/восстановить индекс {source:1, group_id:1}; завершить тяжёлые операции; "
         "проверить нагрузку на диск/CPU",
         "P95 на дашборде ниже порога 2 окна подряд; в explain – IXSCAN"],
        ["HighErrorRate: ошибки > 1 % за 5 мин",
         "db.runCommand({ping:1}); логи mongod; тип исключения в metrics.csv "
         "(ServerSelectionTimeoutError, not_found)",
         "перезапустить службу MongoDB, проверить MONGO_URI и права пользователя, "
         "восстановить данные",
         "error rate < 1 %, ping ok, ошибки в CSV отсутствуют"],
    ], widths=[3.3, 5, 4.7, 3.5], size=11)

    # ---------- 10. ограничения ----------
    heading(doc, "10. Ограничения эксперимента")
    bullets(doc, [
        "запросы последовательные из одного потока – это не нагрузочный тест (benchmark – "
        "лабораторная №12);",
        "клиент и сервер на одной машине – сетевая задержка практически отсутствует;",
        "коллекция небольшая и целиком помещается в кэш WiredTiger, поэтому разница "
        "COLLSCAN/IXSCAN во времени меньше, чем была бы на больших данных;",
        "P99 при малом числе измерений нестабилен; среднее значение скрывает хвост "
        "распределения, поэтому используются процентили;",
        "ошибок на стенде не возникает, поэтому error rate проверяет корректность сборщика, "
        "а не устойчивость сервиса.",
    ])

    # ---------- 11. выводы ----------
    heading(doc, "11. Выводы")
    conclusions = [
        f"Собраны клиентские метрики поиска расписания по group_id: {len(per_run)} запуска "
        f"по {n_req} запросов без индекса и контрольный запуск с индексом; данные сохранены в "
        "metrics.csv, сборщик воспроизводим (фиксированный seed, параметры в config.py).",
        f"Без индекса: P50 = {fmt(base['p50_ms'])} мс, P95 = {fmt(base['p95_ms'])} мс, "
        f"P99 = {fmt(base['p99_ms'])} мс, error rate = {fmt(base['error_rate_pct'], 2)} %, "
        f"throughput = {fmt(base['throughput_rps'], 0)} оп/с. Учебное SLO "
        f"{'выполняется' if ok95 and okerr else 'не выполняется'}.",
        f"Повторные запуски различаются (разброс P95 {spread95:.1f} %), поэтому измерения "
        "нужно повторять и сравнивать по процентилям, а не по одному запуску или среднему.",
        f"Explain показал переход с COLLSCAN ({before['totalDocsExamined']} просмотренных "
        f"документов) на IXSCAN ({after['totalKeysExamined']} ключ, "
        f"{after['totalDocsExamined']} документ) после индекса {{source: 1, group_id: 1}}"
        + (f"; P95 изменился на {change_pct(base['p95_ms'], idx['p95_ms']):+.1f} %." if idx
           else "."),
        "Сформулированы два алерта с окном 5 минут и runbook, что позволяет реагировать на "
        "устойчивую деградацию, а не на единичные всплески.",
    ]
    for i, text in enumerate(conclusions, 1):
        para(doc, f"{i}. {text}")
    para(doc, "Рекомендации: держать индекс под основной запрос, вывести метрики в Prometheus "
              "(экспортёр MongoDB) и Grafana, измерять задержку на стороне backend по "
              "реальному трафику, добавить панели connections и памяти.")
    para(doc, "Ссылка на GitHub: " + (config.GITHUB_URL or "____________________________"))

    # ---------- 12. контрольные вопросы ----------
    heading(doc, "12. Ответы на контрольные вопросы")
    qa = [
        ("Чем latency отличается от throughput?",
         "Latency – время выполнения одного запроса (мс), throughput – сколько запросов "
         "система завершает за единицу времени (оп/с). Высокий throughput не гарантирует "
         "низкую задержку каждого запроса."),
        ("Почему нельзя оценивать сервис только по среднему времени?",
         "Среднее сглаживает редкие, но очень медленные запросы: при малом среднем часть "
         "пользователей может ждать в разы дольше. Хвост распределения видно по P95/P99."),
        ("Что показывает P95?",
         "Задержку, которую не превышают около 95 % запросов; 5 % запросов медленнее."),
        ("Чем отличаются клиентские метрики от serverStatus?",
         "Клиентские измеряют время с точки зрения приложения (сеть, драйвер, СУБД), "
         "serverStatus – внутренние накопительные счётчики сервера: соединения, операции, "
         "память."),
        ("Для чего нужны totalDocsExamined и IXSCAN?",
         "totalDocsExamined показывает, сколько документов прочитано для ответа; если оно "
         "намного больше nReturned, запрос неэффективен. IXSCAN означает поиск по индексу "
         "вместо полного сканирования COLLSCAN."),
        ("Почему benchmark необходимо повторять?",
         "Результат одного запуска зависит от кэшей, фоновых процессов и случайности; "
         "повторы показывают разброс и делают вывод надёжным."),
        ("Что включает минимальный дашборд?",
         "Задержки по времени, распределение задержек, долю ошибок и таблицу P50/P95/P99; "
         "при наличии – соединения, память, операции чтения/записи."),
        ("Как сформулировать алерт без лишних ложных срабатываний?",
         "Привязать его к SLO, задать окно агрегации и длительность (условие держится 5 "
         "минут), минимальное число запросов в окне и разделить уровни warning/critical."),
    ]
    for i, (q, a) in enumerate(qa, 1):
        rich(doc, [(f"{i}. {q} ", True), (a, False)])

    # ---------- источники ----------
    heading(doc, "Список источников")
    for i, s in enumerate([
        "Силлабус «Проектирование и применение NoSQL-технологий», 2026–2027, лабораторная №14.",
        "MongoDB: Monitoring – https://www.mongodb.com/docs/manual/administration/monitoring/",
        "MongoDB: Explain Results – https://www.mongodb.com/docs/manual/reference/explain-results/",
        "PyMongo Documentation – https://pymongo.readthedocs.io/",
        "Prometheus: Overview – https://prometheus.io/docs/introduction/overview/",
        "Grafana: Dashboards – https://grafana.com/docs/grafana/latest/dashboards/",
    ], 1):
        para(doc, f"{i}. {s}", indent=False, align=WD_ALIGN_PARAGRAPH.LEFT)

    doc.save(REPORT_DOCX)
    print(f"Создан {REPORT_DOCX.name}")


def to_pdf():
    try:
        from docx2pdf import convert  # Windows/macOS с установленным Word
        convert(str(REPORT_DOCX), str(REPORT_PDF))
        print(f"Создан {REPORT_PDF.name} (через Word)")
        return
    except Exception:
        pass
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if soffice:
        subprocess.run([soffice, "--headless", "--convert-to", "pdf", "--outdir",
                        str(config.BASE_DIR), str(REPORT_DOCX)], check=False,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if REPORT_PDF.exists():
            print(f"Создан {REPORT_PDF.name} (через LibreOffice)")
            return
    print("PDF не создан автоматически: откройте report.docx в Word и выберите "
          "«Файл → Сохранить как → PDF» (имя report.pdf).")


if __name__ == "__main__":
    st, dg = load_data()
    config.CHARTS_DIR.mkdir(exist_ok=True)
    build(st, dg)
    if "--no-pdf" not in sys.argv:
        to_pdf()