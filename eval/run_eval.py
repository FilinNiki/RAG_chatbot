"""
Сравнительная оценка RAG-моделей с помощью RAGAS.

Запуск:
    cd d:/chatbot/backend
    venv/Scripts/python ../eval/run_eval.py

    # Только определённые модели (по индексу из models_config.MODELS):
    venv/Scripts/python ../eval/run_eval.py --models 0

    # Другой файл с вопросами:
    venv/Scripts/python ../eval/run_eval.py --questions ../eval/my_questions.json

    # Включить LLM-метрики (требуют поддержки JSON от модели-судьи):
    venv/Scripts/python ../eval/run_eval.py --llm-metrics
"""

import sys
import json
import os
import time
import warnings
import argparse
from pathlib import Path
from typing import Any, List, Dict, Optional
from datetime import datetime

warnings.filterwarnings("ignore", category=DeprecationWarning)

# Рабочая директория backend (нужна для относительных путей ChromaDB)
BACKEND_DIR = Path(__file__).parent.parent / "backend"
os.chdir(BACKEND_DIR)
sys.path.insert(0, str(BACKEND_DIR))
sys.path.insert(0, str(Path(__file__).parent))

from openai import OpenAI
from app.vector_store import VectorStore
from app.config import settings

import asyncio
import numpy as np
from dataclasses import dataclass, field
from ragas import evaluate, EvaluationDataset, SingleTurnSample
from ragas.metrics import _answer_similarity, _faithfulness, _context_recall
from ragas.metrics._bleu_score import BleuScore
from ragas.metrics._chrf_score import ChrfScore
from ragas.llms import LangchainLLMWrapper
from ragas.embeddings.base import BaseRagasEmbeddings
from langchain_openai import ChatOpenAI


@dataclass
class LMStudioEmbeddings(BaseRagasEmbeddings):
    """Embedding через прямой OpenAI-клиент — совместим с LM Studio."""
    base_url: str = "http://127.0.0.1:1234/v1"
    api_key: str = "lm-studio"
    model: str = "nomic-embed-text"
    _client: Any = field(default=None, init=False, repr=False)

    def __post_init__(self):
        super().__init__()
        self._client = OpenAI(base_url=self.base_url, api_key=self.api_key)

    def _embed(self, texts: List[str]) -> List[List[float]]:
        resp = self._client.embeddings.create(model=self.model, input=texts)
        return [d.embedding for d in resp.data]

    def embed_documents(self, texts: List[str]) -> List[List[float]]:
        return self._embed(texts)

    def embed_query(self, text: str) -> List[float]:
        return self._embed([text])[0]

    async def aembed_documents(self, texts: List[str]) -> List[List[float]]:
        return await asyncio.to_thread(self.embed_documents, texts)

    async def aembed_query(self, text: str) -> List[float]:
        return await asyncio.to_thread(self.embed_query, text)

from models_config import MODELS, JUDGE_MODEL


# ==================== RAG-генерация ====================

def run_rag_for_model(
    model_cfg: Dict[str, Any],
    questions: List[str],
    vector_store: VectorStore,
) -> List[Dict[str, Any]]:
    client = OpenAI(base_url=model_cfg["base_url"], api_key=model_cfg["api_key"])
    temperature = model_cfg.get("temperature", 0.9)
    model_id = model_cfg["model"]
    results = []

    for i, question in enumerate(questions, 1):
        print(f"  [{i}/{len(questions)}] {question[:70]}...")

        chunks = vector_store.search(question, top_k=settings.top_k_results)
        contexts = [c["text"] for c in chunks]

        if not contexts:
            results.append({"question": question, "answer": "Нет релевантных фрагментов.", "contexts": []})
            continue

        context_text = "\n\n".join([
            f"Фрагмент {j+1} ('{c['metadata']['filename']}'):\n{c['text']}"
            for j, c in enumerate(chunks)
        ])
        prompt = (
            "Ты — помощник по технической документации. "
            "Используй контекст для ответа на вопрос.\n\n"
            f"КОНТЕКСТ:\n{context_text}\n\n"
            f"ВОПРОС: {question}\n\nОТВЕТ:"
        )

        try:
            resp = client.chat.completions.create(
                model=model_id,
                messages=[
                    {"role": "system", "content": "Ты ассистент по технической документации."},
                    {"role": "user", "content": prompt},
                ],
                temperature=temperature,
                max_tokens=10000,
            )
            answer = resp.choices[0].message.content.strip()
        except Exception as e:
            answer = f"[Ошибка: {e}]"

        results.append({"question": question, "answer": answer, "contexts": contexts})
        time.sleep(0.2)

    return results


# ==================== RAGAS оценка ====================

def build_dataset(
    rag_results: List[Dict[str, Any]],
    references: List[Optional[str]],
) -> EvaluationDataset:
    samples = [
        SingleTurnSample(
            user_input=r["question"],
            response=r["answer"],
            retrieved_contexts=r["contexts"] if r["contexts"] else [""],
            reference=ref,
        )
        for r, ref in zip(rag_results, references)
    ]
    return EvaluationDataset(samples=samples)


def select_metrics(has_reference: bool, no_llm_metrics: bool, judge_llm, judge_emb):
    """
    Строит список метрик.
    По умолчанию включает все: embedding/алгоритмические + LLM-метрики (судья).
    Флаг --no-llm-metrics отключает LLM-метрики (если судья не справляется с JSON).
    """
    metrics = []
    use_llm = not no_llm_metrics

    # Надёжные метрики — работают всегда (эмбеддинги + алгоритм)
    if has_reference:
        _answer_similarity.embeddings = judge_emb
        metrics += [_answer_similarity, BleuScore(), ChrfScore()]

    # LLM-метрики через судью
    if use_llm:
        _faithfulness.llm = judge_llm
        metrics.append(_faithfulness)
        if has_reference:
            _context_recall.llm = judge_llm
            metrics.append(_context_recall)

    if not metrics:
        print("  [!] Нет метрик для подсчёта.")

    return metrics


def run_ragas(
    rag_results, references, no_llm_metrics, judge_llm, judge_emb
) -> tuple[Dict[str, float], List[Dict]]:
    has_reference = any(r is not None for r in references)
    dataset = build_dataset(rag_results, references)
    metrics = select_metrics(has_reference, no_llm_metrics, judge_llm, judge_emb)

    if not metrics:
        return {}, [{}] * len(rag_results)

    result = evaluate(dataset=dataset, metrics=metrics, raise_exceptions=False)
    scores = result.scores

    summary = {}
    if scores:
        all_keys = {k for s in scores for k in s}
        for key in all_keys:
            vals = [s[key] for s in scores if key in s and s[key] is not None and str(s[key]) != "nan"]
            try:
                summary[key] = round(sum(float(v) for v in vals) / len(vals), 4) if vals else None
            except Exception:
                summary[key] = None

    return summary, list(scores)


# ==================== Вывод ====================

def print_table(all_results: List[Dict[str, Any]]) -> None:
    if not all_results:
        return

    metric_keys = sorted({k for r in all_results for k in r["summary"]})
    col_w = max(30, max(len(r["model_name"]) for r in all_results) + 2)

    header = f"{'Модель':<{col_w}}" + "".join(f"{k:>22}" for k in metric_keys)
    sep = "=" * len(header)
    print(f"\n{sep}\n  СРАВНЕНИЕ МОДЕЛЕЙ\n{sep}")
    print(header)
    print("-" * len(header))

    for r in all_results:
        row = f"{r['model_name']:<{col_w}}"
        for k in metric_keys:
            val = r["summary"].get(k)
            cell = f"{val:.4f}" if isinstance(val, float) else ("N/A" if val is None else str(val))
            row += f"{cell:>22}"
        print(row)

    print(sep)
    print("\nМетрики:")
    print("  answer_similarity — семантическое сходство с эталоном (0–1)")
    print("  bleu_score        — BLEU относительно эталона (0–1)")
    print("  chrf_score        — CHRF относительно эталона (0–100, нормируется RAGAS)")
    if any("faithfulness" in r["summary"] for r in all_results):
        print("  faithfulness      — ответ не выходит за рамки контекста (0–1)")
    if any("context_recall" in r["summary"] for r in all_results):
        print("  context_recall    — контекст покрывает эталонный ответ (0–1)")

    if len(all_results) > 1 and metric_keys:
        print("\nЛучший результат по метрике:")
        for k in metric_keys:
            best = max(
                (r for r in all_results if isinstance(r["summary"].get(k), float)),
                key=lambda r: r["summary"][k],
                default=None,
            )
            if best:
                print(f"  {k:<25} → {best['model_name']}  ({best['summary'][k]})")


def save_results(all_results: List[Dict[str, Any]], out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    path = out_dir / f"eval_{ts}.json"
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"timestamp": ts, "models": [
            {"model_name": r["model_name"], "summary": r["summary"], "per_question": r["per_question"]}
            for r in all_results
        ]}, f, ensure_ascii=False, indent=2)
    print(f"\nРезультаты сохранены: {path}")


# ==================== main ====================

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--models", help="Индексы через запятую, например 0,1")
    parser.add_argument(
        "--model-id",
        help="Идентификатор модели LM Studio (например: google/gemma-4-e4b). "
             "Переопределяет поле 'model' в первом элементе MODELS.",
    )
    parser.add_argument(
        "--questions",
        default=str(Path(__file__).parent / "test_dataset.json"),
    )
    parser.add_argument(
        "--no-llm-metrics",
        action="store_true",
        help="Отключить LLM-метрики (faithfulness, context_recall). "
             "Используй если судья не справляется с JSON-выводом.",
    )
    args = parser.parse_args()

    selected = [MODELS[int(i)] for i in args.models.split(",")] if args.models else MODELS

    # Переопределяем model ID если передан через CLI
    if args.model_id:
        selected = [dict(m) for m in selected]  # копируем чтобы не менять оригинал
        for m in selected:
            m["model"] = args.model_id
            m["name"] = f"{m['name']} [{args.model_id}]"

    with open(args.questions, encoding="utf-8") as f:
        dataset = json.load(f)
    questions = [d["question"] for d in dataset]
    references = [d.get("reference") for d in dataset]
    has_ref = any(r is not None for r in references)

    print(f"Вопросов: {len(questions)} (эталонные ответы: {'да' if has_ref else 'нет'})")
    print(f"Моделей: {len(selected)}")
    if args.no_llm_metrics:
        print("LLM-метрики: отключены (--no-llm-metrics)")
    print()

    print("Инициализация векторного хранилища...")
    try:
        vector_store = VectorStore()
        count = vector_store.collection.count()
        if count == 0:
            print("СТОП: векторное хранилище пусто. Загрузите документы через admin-панель.")
            sys.exit(1)
        print(f"Фрагментов в базе: {count}\n")
    except Exception as e:
        print(f"Ошибка VectorStore: {e}")
        sys.exit(1)

    # Инициализация судьи (нужен даже для embedding-метрик)
    print("Инициализация модели-судьи...")
    try:
        judge_chat = ChatOpenAI(
            base_url=JUDGE_MODEL["base_url"],
            api_key=JUDGE_MODEL["api_key"],
            model=JUDGE_MODEL["model"],
            temperature=0,
        )
        judge_llm = LangchainLLMWrapper(judge_chat)

        # Выбираем эмбеддинги в зависимости от настроек проекта
        if settings.embedding_provider == "local":
            from sentence_transformers import SentenceTransformer
            from ragas.embeddings.base import BaseRagasEmbeddings
            import asyncio

            _st_model = SentenceTransformer(settings.embedding_model)

            class _LocalEmbeddings(BaseRagasEmbeddings):
                def embed_documents(self, texts):
                    return _st_model.encode(texts, normalize_embeddings=True).tolist()
                def embed_query(self, text):
                    return _st_model.encode(text, normalize_embeddings=True).tolist()
                async def aembed_documents(self, texts):
                    return await asyncio.to_thread(self.embed_documents, texts)
                async def aembed_query(self, text):
                    return await asyncio.to_thread(self.embed_query, text)

            judge_embed = _LocalEmbeddings()
        else:
            judge_embed = LMStudioEmbeddings(
                base_url=JUDGE_MODEL["base_url"],
                api_key=JUDGE_MODEL["api_key"],
                model=settings.lmstudio_embedding_model,
            )

        print("Готово.\n")
    except Exception as e:
        print(f"Ошибка судьи: {e}")
        sys.exit(1)

    all_results = []

    for model_cfg in selected:
        print(f"{'='*60}")
        print(f"Модель: {model_cfg['name']}")
        print(f"{'='*60}")

        print("Генерация ответов...")
        try:
            rag_results = run_rag_for_model(model_cfg, questions, vector_store)
        except Exception as e:
            print(f"  Ошибка: {e}")
            continue

        print("Подсчёт метрик RAGAS...")
        try:
            summary, per_scores = run_ragas(
                rag_results, references, args.no_llm_metrics, judge_llm, judge_embed
            )
        except Exception as e:
            print(f"  Ошибка RAGAS: {e}")
            continue

        per_question = [
            {
                "question": r["question"],
                "answer": r["answer"],
                "contexts_count": len(r["contexts"]),
                "scores": s,
            }
            for r, s in zip(rag_results, per_scores)
        ]

        all_results.append({
            "model_name": model_cfg["name"],
            "summary": summary,
            "per_question": per_question,
        })

        non_null = {k: v for k, v in summary.items() if v is not None}
        print(f"  Итог: {non_null}\n")

    if all_results:
        print_table(all_results)
        save_results(all_results, Path(__file__).parent / "results")


if __name__ == "__main__":
    main()
