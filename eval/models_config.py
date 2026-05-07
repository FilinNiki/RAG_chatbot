"""
Конфигурация моделей для сравнительного тестирования.

Для сравнения локальных моделей через LM Studio:
  - укажи точный идентификатор модели (как показано в LM Studio)
  - запусти скрипт → сохранит результат в results/
  - смени модель в LM Studio → запусти снова с новым --model-id
  - compare_results.py объединит все сохранённые результаты

Примеры запуска с конкретной моделью:
  venv/Scripts/python ../eval/run_eval.py --model-id google/gemma-4-e4b
  venv/Scripts/python ../eval/run_eval.py --model-id qwen/qwen3-8b@q4_k_m
"""

MODELS = [
    {
        "name": "LM Studio",
        "base_url": "http://127.0.0.1:1234/v1",
        "api_key": "lm-studio",
        # Укажи точный идентификатор модели из LM Studio
        # (или передай через --model-id при запуске)
        "model": "google/gemma-4-e4b",
        "temperature": 0.9,
    },
]

# Модель-судья для RAGAS (оценивает качество ответов).
JUDGE_MODEL = {
    "base_url": "http://127.0.0.1:1234/v1",
    "api_key": "lm-studio",
    "model": "openai/gpt-oss-20b",
}
