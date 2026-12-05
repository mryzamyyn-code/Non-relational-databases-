"""Запуск всей лабораторной одной командой: python run_all.py"""
import subprocess
import sys

STEPS = ["monitor.py", "dashboard.py", "diagnose.py", "make_report.py"]

for step in STEPS:
    print(f"\n===== {step} =====")
    if subprocess.run([sys.executable, step]).returncode != 0:
        sys.exit(f"Шаг {step} завершился с ошибкой — исправьте её и запустите снова.")
print("\nГотово. Проверьте metrics.csv, charts/, report.docx / report.pdf")