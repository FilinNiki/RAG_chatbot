"""
Сравнение результатов из нескольких сохранённых запусков eval.

Используй когда хочешь сравнить локальные модели из LM Studio
(каждую нужно запускать отдельно, результаты сохраняются в results/).

Запуск:
    cd d:/chatbot/backend
    venv/Scripts/python ../eval/compare_results.py

    # Только последние N файлов:
    venv/Scripts/python ../eval/compare_results.py --last 3

    # Конкретные файлы:
    venv/Scripts/python ../eval/compare_results.py --files results/eval_A.json results/eval_B.json
"""

import json
import argparse
from pathlib import Path


RESULTS_DIR = Path(__file__).parent / "results"


def load_results(paths):
    all_models = []
    for path in paths:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        for model in data["models"]:
            all_models.append({
                "model_name": model["model_name"],
                "timestamp": data["timestamp"],
                "summary": model["summary"],
                "per_question": model.get("per_question", []),
            })
    return all_models


def print_table(all_models):
    if not all_models:
        print("Нет данных.")
        return

    metric_keys = sorted(set(k for r in all_models for k in r["summary"].keys()))
    col_w = max(35, max(len(r["model_name"]) + len(r["timestamp"]) + 3 for r in all_models) + 2)

    header = f"{'Модель (время запуска)':<{col_w}}" + "".join(f"{k:>20}" for k in metric_keys)
    print("\n" + "=" * len(header))
    print("  СРАВНЕНИЕ МОДЕЛЕЙ МЕЖДУ ЗАПУСКАМИ")
    print("=" * len(header))
    print(header)
    print("-" * len(header))

    for r in all_models:
        label = f"{r['model_name']} [{r['timestamp']}]"
        row = f"{label:<{col_w}}"
        for k in metric_keys:
            val = r["summary"].get(k)
            row += f"{str(val) if val is not None else 'N/A':>20}"
        print(row)

    print("=" * len(header))

    # Показываем победителя по каждой метрике
    print("\nЛучший результат по метрике:")
    for k in metric_keys:
        best = max(
            (r for r in all_models if r["summary"].get(k) is not None),
            key=lambda r: r["summary"][k],
            default=None,
        )
        if best:
            label = f"{best['model_name']} [{best['timestamp']}]"
            print(f"  {k:<25} → {label}  ({best['summary'][k]})")


def print_per_question(all_models):
    if not all_models or not all_models[0].get("per_question"):
        return
    questions = [q["question"] for q in all_models[0]["per_question"]]
    print("\n--- Детали по вопросам ---")
    for i, q in enumerate(questions):
        print(f"\nВопрос {i+1}: {q}")
        for model in all_models:
            pq = model["per_question"]
            if i < len(pq):
                scores = pq[i].get("scores", {})
                score_str = "  ".join(f"{k}={v:.3f}" for k, v in scores.items() if v is not None)
                ans_preview = pq[i].get("answer", "")[:80].replace("\n", " ")
                print(f"  [{model['model_name']}] {score_str}")
                print(f"    → {ans_preview}...")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--last", type=int, default=None, help="Сравнить последние N запусков")
    parser.add_argument("--files", nargs="+", help="Конкретные JSON-файлы с результатами")
    parser.add_argument("--details", action="store_true", help="Показать ответы по каждому вопросу")
    args = parser.parse_args()

    if args.files:
        paths = [Path(f) for f in args.files]
    else:
        all_files = sorted(RESULTS_DIR.glob("eval_*.json"))
        if not all_files:
            print(f"Нет файлов результатов в {RESULTS_DIR}")
            return
        paths = all_files[-args.last:] if args.last else all_files

    print(f"Загружаю файлы: {[p.name for p in paths]}")
    all_models = load_results(paths)
    print_table(all_models)

    if args.details:
        print_per_question(all_models)


if __name__ == "__main__":
    main()
