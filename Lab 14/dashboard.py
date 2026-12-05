"""Этап 2. Расчёт SLI и построение дашборда по metrics.csv / runs.csv."""
import csv
import statistics
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

import config  # noqa: E402

COLORS = ["#2a6fdb", "#e07b39", "#3a9d5d", "#9b59b6", "#c0392b"]


def pct(values_sorted, q):
    """Учебная дискретная оценка процентиля (как в методичке)."""
    if not values_sorted:
        return None
    n = len(values_sorted)
    return values_sorted[min(n - 1, max(0, int((n - 1) * q + 0.5)))]


def load():
    if not config.METRICS_CSV.exists():
        sys.exit("Нет metrics.csv — сначала запустите: python monitor.py")
    with open(config.METRICS_CSV, encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    runs = {}
    if config.RUNS_CSV.exists():
        with open(config.RUNS_CSV, encoding="utf-8") as f:
            runs = {int(r["run"]): r for r in csv.DictReader(f)}
    return rows, runs


def calc(rows, duration_s=None):
    lat = sorted(float(r["latency_ms"]) for r in rows if r["success"] == "1")
    errors = sum(r["success"] != "1" for r in rows)
    total = len(rows)
    return {
        "requests": total,
        "errors": errors,
        "error_rate_pct": round(errors / total * 100, 3) if total else 0,
        "mean_ms": round(statistics.mean(lat), 3) if lat else None,
        "p50_ms": pct(lat, .50),
        "p95_ms": pct(lat, .95),
        "p99_ms": pct(lat, .99),
        "max_ms": lat[-1] if lat else None,
        "duration_s": round(duration_s, 4) if duration_s else None,
        "throughput_rps": round((total - errors) / duration_s, 2) if duration_s else None,
    }


def compute(rows, runs):
    stats = []
    for run_id in sorted({int(r["run"]) for r in rows}):
        part = [r for r in rows if int(r["run"]) == run_id]
        dur = float(runs[run_id]["duration_s"]) if run_id in runs else None
        s = {"label": f"Запуск {run_id}", "run": run_id, "phase": part[0]["phase"]}
        s.update(calc(part, dur))
        stats.append(s)
    for phase, label in (("no_index", "Итого без индекса"), ("with_index", "Итого с индексом")):
        part = [r for r in rows if r["phase"] == phase]
        if not part:
            continue
        dur = sum(float(runs[i]["duration_s"]) for i in runs if runs[i]["phase"] == phase) or None
        s = {"label": label, "run": "all", "phase": phase}
        s.update(calc(part, dur))
        stats.append(s)
    return stats


def save_stats(stats):
    fields = ["label", "run", "phase", "requests", "errors", "error_rate_pct", "mean_ms",
              "p50_ms", "p95_ms", "p99_ms", "max_ms", "duration_s", "throughput_rps"]
    with open(config.STATS_CSV, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(stats)


def print_table(stats):
    head = f"{'':20}{'N':>5}{'ош.':>5}{'err,%':>7}{'P50':>8}{'P95':>8}{'P99':>8}{'оп/с':>9}"
    print(head + "\n" + "-" * len(head))
    for s in stats:
        print(f"{s['label']:20}{s['requests']:>5}{s['errors']:>5}{s['error_rate_pct']:>7}"
              f"{s['p50_ms']:>8.3f}{s['p95_ms']:>8.3f}{s['p99_ms']:>8.3f}"
              f"{(s['throughput_rps'] or 0):>9.1f}")
    print("Задержки в мс. SLO: P95 <= %.0f мс, error rate < %.0f %%"
          % (config.SLO_P95_MS, config.SLO_ERROR_RATE_PCT))


def phase_name(phase):
    return "с индексом" if phase == "with_index" else "без индекса"


def draw_latency(ax, rows):
    for k, run_id in enumerate(sorted({int(r["run"]) for r in rows})):
        part = [r for r in rows if int(r["run"]) == run_id and r["success"] == "1"]
        x = [int(r["request_no"]) for r in part]
        y = [float(r["latency_ms"]) for r in part]
        ax.plot(x, y, lw=1, color=COLORS[k % len(COLORS)],
                label=f"запуск {run_id} ({phase_name(part[0]['phase'])})" if part else None)
    base = sorted(float(r["latency_ms"]) for r in rows
                  if r["success"] == "1" and r["phase"] == "no_index")
    if base:
        p95 = pct(base, .95)
        ax.axhline(p95, ls="--", color="grey", lw=1, label=f"P95 без индекса = {p95:.2f} мс")
    ax.set_xlabel("Номер запроса")
    ax.set_ylabel("Latency, мс")
    ax.set_title("Задержка успешных запросов (поиск по group_id)")
    ax.grid(alpha=.3)
    ax.legend(fontsize=8)


def draw_hist(ax, rows):
    for k, phase in enumerate(("no_index", "with_index")):
        lat = [float(r["latency_ms"]) for r in rows if r["success"] == "1" and r["phase"] == phase]
        if lat:
            ax.hist(lat, bins=30, alpha=.6, color=COLORS[k], label=phase_name(phase))
    ax.set_xlabel("Latency, мс")
    ax.set_ylabel("Число запросов")
    ax.set_title("Распределение задержек")
    ax.grid(alpha=.3)
    ax.legend(fontsize=8)


def draw_results(ax, stats):
    per_run = [s for s in stats if s["run"] != "all"]
    labels = [f"Запуск {s['run']}" for s in per_run]
    ok = [s["requests"] - s["errors"] for s in per_run]
    err = [s["errors"] for s in per_run]
    x = range(len(per_run))
    ax.bar([i - .2 for i in x], ok, width=.4, color=COLORS[2], label="Успех")
    ax.bar([i + .2 for i in x], err, width=.4, color=COLORS[4], label="Ошибка")
    for i, s in enumerate(per_run):
        ax.text(i, ok[i] * 1.02, f"err {s['error_rate_pct']}%", ha="center", fontsize=8)
    ax.set_xticks(list(x))
    ax.set_xticklabels(labels)
    ax.set_ylabel("Запросы")
    ax.set_ylim(0, max(ok) * 1.15)
    ax.set_title("Успешные и ошибочные запросы")
    ax.legend(fontsize=8)


def draw_table(ax, stats):
    ax.axis("off")
    cols = ["", "P50", "P95", "P99", "err, %", "оп/с"]
    cells = [[s["label"], f"{s['p50_ms']:.3f}", f"{s['p95_ms']:.3f}", f"{s['p99_ms']:.3f}",
              f"{s['error_rate_pct']}", f"{(s['throughput_rps'] or 0):.0f}"] for s in stats]
    t = ax.table(cellText=cells, colLabels=cols, loc="center", cellLoc="center",
                 colWidths=[.28, .14, .14, .14, .14, .14])
    t.auto_set_font_size(False)
    t.set_fontsize(9)
    t.scale(1, 1.4)
    ax.set_title(f"SLI (задержки в мс). SLO: P95 ≤ {config.SLO_P95_MS:.0f} мс, "
                 f"error rate < {config.SLO_ERROR_RATE_PCT:.0f} %", fontsize=10)


def save(fig, name):
    fig.tight_layout()
    fig.savefig(config.CHARTS_DIR / name, dpi=160)
    plt.close(fig)


def main():
    rows, runs = load()
    stats = compute(rows, runs)
    save_stats(stats)
    print_table(stats)

    config.CHARTS_DIR.mkdir(exist_ok=True)
    fig, ax = plt.subplots(figsize=(9, 4.2)); draw_latency(ax, rows); save(fig, "latency.png")
    fig, ax = plt.subplots(figsize=(8, 4.2)); draw_hist(ax, rows); save(fig, "histogram.png")
    fig, ax = plt.subplots(figsize=(7, 4.2)); draw_results(ax, stats); save(fig, "results.png")

    fig, axs = plt.subplots(2, 2, figsize=(15, 9))
    fig.suptitle("Дашборд мониторинга: lab14_monitoring.schedules (вариант 2, group_id)",
                 fontsize=14, fontweight="bold")
    draw_latency(axs[0][0], rows)
    draw_hist(axs[0][1], rows)
    draw_results(axs[1][0], stats)
    draw_table(axs[1][1], stats)
    save(fig, "dashboard.png")
    print("Графики сохранены в charts/, сводка — в stats.csv")


if __name__ == "__main__":
    main()