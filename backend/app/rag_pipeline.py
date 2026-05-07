from typing import List, Dict, Any
from openai import OpenAI
from app.config import settings
from app.vector_store import VectorStore


class RAGPipeline:
    def __init__(self, vector_store: VectorStore):
        self.vector_store = vector_store
        self.openai_client = OpenAI(
            base_url=settings.lm_studio_base_url,
            api_key=settings.lm_studio_api_key
        )

    def create_prompt(self, query: str, context_chunks: List[Dict[str, Any]]) -> str:
        """Создает промпт с контекстом для LLM"""
        context_text = "\n\n".join([
            f"Фрагмент {i+1} (из документа '{chunk['metadata']['filename']}', страница {chunk['metadata'].get('page', 'N/A')}):\n{chunk['text']}"
            for i, chunk in enumerate(context_chunks)
        ])

        prompt = f"""Ты — помощник по технической документации. Используй предоставленные фрагменты документов для ответа на вопрос пользователя.

КОНТЕКСТ ИЗ ДОКУМЕНТАЦИИ:
{context_text}

ВОПРОС ПОЛЬЗОВАТЕЛЯ:
{query}

ИНСТРУКЦИИ:
1. Отвечай на основе предоставленного контекста
2. Если информации недостаточно, так и скажи
3. Отвечай четко и по существу
4. Используй русский язык
5. Если возможно, укажи, из какого документа взята информация

ОТВЕТ:"""

        return prompt

    def generate_response(self, query: str, top_k: int = None) -> Dict[str, Any]:
        """Генерирует ответ на вопрос пользователя используя RAG"""
        # Шаг 1: Поиск релевантных фрагментов
        if top_k is None:
            top_k = settings.top_k_results
        relevant_chunks = self.vector_store.search(query, top_k=top_k)

        if not relevant_chunks:
            return {
                "answer": "Извините, я не нашел релевантной информации в загруженных документах для ответа на ваш вопрос.",
                "sources": [],
                "context_used": []
            }

        # Шаг 2: Создание промпта с контекстом
        prompt = self.create_prompt(query, relevant_chunks)

        # Шаг 3: Генерация ответа через LLM
        try:
            response = self.openai_client.chat.completions.create(
                model="local-model",  # LM Studio использует любую загруженную модель
                messages=[
                    {"role": "system", "content": "Ты — полезный ассистент для работы с технической документацией."},
                    {"role": "user", "content": prompt}
                ],
                temperature=0.1,
                max_tokens=10000
            )

            answer = response.choices[0].message.content

        except Exception as e:
            return {
                "answer": f"Ошибка при генерации ответа: {str(e)}",
                "sources": [],
                "context_used": []
            }

        # Шаг 4: Подготовка информации об источниках
        sources = []
        context_used = []

        for chunk in relevant_chunks:
            source_info = {
                "filename": chunk["metadata"]["filename"],
                "page": chunk["metadata"].get("page"),
                "score": chunk["score"],
                "text": chunk["text"],
                "start_position": chunk["metadata"].get("start_position"),
                "end_position": chunk["metadata"].get("end_position")
            }
            sources.append(source_info)
            context_used.append(chunk["text"])

        return {
            "answer": answer,
            "sources": sources,
            "context_used": context_used,
            "query": query
        }

    def get_available_documents(self) -> List[str]:
        """Возвращает список доступных документов"""
        return self.vector_store.get_all_documents()
