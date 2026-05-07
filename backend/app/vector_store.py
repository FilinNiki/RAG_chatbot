import chromadb
from typing import List, Dict, Any, Optional
from openai import OpenAI
from app.config import settings
import uuid
import os


class VectorStore:
    def __init__(self):
        os.makedirs(settings.chroma_persist_directory, exist_ok=True)

        self.chroma_client = chromadb.PersistentClient(
            path=settings.chroma_persist_directory
        )

        try:
            self.collection = self.chroma_client.get_collection(name="documents")
            print(f"Loaded existing collection with {self.collection.count()} chunks")
        except:
            self.collection = self.chroma_client.create_collection(
                name="documents",
                metadata={"hnsw:space": "cosine"}
            )
            print("Created new document collection")

        # Инициализация модели эмбеддингов
        if settings.embedding_provider == "local":
            from sentence_transformers import SentenceTransformer
            print(f"Loading local embedding model: {settings.embedding_model}")
            print(f"Model directory: {settings.local_model_dir}")
            self._local_model = SentenceTransformer(
                settings.embedding_model,
                cache_folder=settings.local_model_dir,
            )
            print("Local embedding model loaded.")
            self.openai_client = None
        else:
            self._local_model = None
            self.openai_client = OpenAI(
                base_url=settings.lm_studio_base_url,
                api_key=settings.lm_studio_api_key
            )

    def get_embedding(self, text: str) -> List[float]:
        """Получает эмбеддинг: локальная модель или LM Studio API."""
        if self._local_model is not None:
            return self._local_model.encode(text, normalize_embeddings=True).tolist()

        try:
            response = self.openai_client.embeddings.create(
                input=text,
                model=settings.lmstudio_embedding_model
            )
            return response.data[0].embedding
        except Exception as e:
            error_msg = str(e)
            if "Connection" in error_msg or "refused" in error_msg:
                raise Exception(f"Cannot connect to LM Studio at {settings.lm_studio_base_url}. Make sure LM Studio is running and the server is started.")
            elif "model" in error_msg.lower():
                raise Exception(f"Embedding model '{settings.lmstudio_embedding_model}' not found. Make sure the embedding model is loaded in LM Studio.")
            else:
                raise Exception(f"Error generating embedding: {error_msg}")

    def add_documents(self, chunks: List[Dict[str, Any]], document_id: str) -> None:
        """Добавляет документы в векторное хранилище"""
        texts = []
        embeddings = []
        metadatas = []
        ids = []

        total_chunks = len(chunks)
        print(f"Processing {total_chunks} chunks...")

        for i, chunk in enumerate(chunks, 1):
            # Генерируем эмбеддинг для каждого чанка
            try:
                embedding = self.get_embedding(chunk["text"])

                # Логируем прогресс для больших документов
                if total_chunks > 10 and i % 10 == 0:
                    print(f"Progress: {i}/{total_chunks} chunks processed ({i*100//total_chunks}%)")

                texts.append(chunk["text"])
                embeddings.append(embedding)

                # Добавляем document_id к метаданным
                metadata = chunk["metadata"].copy()
                metadata["document_id"] = document_id
                metadatas.append(metadata)

                # Генерируем уникальный ID для чанка
                chunk_id = f"{document_id}_{chunk['metadata']['chunk_id']}"
                ids.append(chunk_id)

            except Exception as e:
                print(f"Error processing chunk {i}/{total_chunks}: {str(e)}")
                raise

        # Добавляем в ChromaDB батчами для больших документов
        print(f"Saving {total_chunks} chunks to ChromaDB...")
        batch_size = 100  # Сохраняем по 100 чанков за раз

        for i in range(0, len(texts), batch_size):
            batch_end = min(i + batch_size, len(texts))
            batch_num = i // batch_size + 1
            total_batches = (len(texts) - 1) // batch_size + 1
            print(f"Saving batch {batch_num}/{total_batches} (chunks {i+1}-{batch_end})...")

            self.collection.add(
                embeddings=embeddings[i:batch_end],
                documents=texts[i:batch_end],
                metadatas=metadatas[i:batch_end],
                ids=ids[i:batch_end]
            )

        print(f"Successfully saved {total_chunks} chunks!")

    def search(self, query: str, top_k: int = None) -> List[Dict[str, Any]]:
        """Ищет релевантные документы по запросу"""
        if top_k is None:
            top_k = settings.top_k_results

        # Получаем эмбеддинг запроса
        query_embedding = self.get_embedding(query)

        # Поиск в ChromaDB
        results = self.collection.query(
            query_embeddings=[query_embedding],
            n_results=top_k,
            include=["documents", "metadatas", "distances"]
        )

        # Форматируем результаты
        formatted_results = []
        if results["documents"] and results["documents"][0]:
            for i in range(len(results["documents"][0])):
                formatted_results.append({
                    "text": results["documents"][0][i],
                    "metadata": results["metadatas"][0][i],
                    "score": 1 - results["distances"][0][i]  # Конвертируем distance в similarity score
                })

        return formatted_results

    def get_all_documents(self) -> List[str]:
        """Возвращает список всех уникальных документов"""
        results = self.collection.get(include=["metadatas"])

        documents = set()
        if results["metadatas"]:
            for metadata in results["metadatas"]:
                if "filename" in metadata:
                    documents.add(metadata["filename"])

        return list(documents)

    def delete_document(self, document_id: str) -> None:
        """Удаляет документ из хранилища"""
        # Получаем все ID чанков для данного документа
        results = self.collection.get(
            where={"document_id": document_id},
            include=["metadatas"]
        )

        if results["ids"]:
            self.collection.delete(ids=results["ids"])

    def clear_all(self) -> None:
        """Очищает все документы из хранилища"""
        self.chroma_client.delete_collection(name="documents")
        self.collection = self.chroma_client.create_collection(
            name="documents",
            metadata={"hnsw:space": "cosine"}
        )
