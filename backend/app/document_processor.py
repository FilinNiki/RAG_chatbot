import os
from typing import List, Dict, Any
from pathlib import Path
import PyPDF2
import pdfplumber
from docx import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter
from app.config import settings


class DocumentProcessor:
    def __init__(self):
        self.text_splitter = RecursiveCharacterTextSplitter(
            chunk_size=settings.chunk_size,
            chunk_overlap=settings.chunk_overlap,
            length_function=len,
            separators=["\n\n", "\n", ". ", " ", ""]
        )

    def extract_text_from_pdf(self, file_path: str) -> tuple[str, List[Dict[str, Any]]]:
        """Извлекает текст из PDF с метаданными о страницах"""
        text_parts = []
        metadata = []

        try:
            with pdfplumber.open(file_path) as pdf:
                for page_num, page in enumerate(pdf.pages, start=1):
                    page_text = page.extract_text()
                    if page_text:
                        start_pos = len("".join(text_parts))
                        text_parts.append(page_text)
                        metadata.append({
                            "page": page_num,
                            "start_position": start_pos,
                            "end_position": start_pos + len(page_text)
                        })
        except Exception as e:
            raise Exception(f"Error extracting PDF text: {str(e)}")

        full_text = "\n".join(text_parts)
        return full_text, metadata

    def extract_text_from_docx(self, file_path: str) -> tuple[str, List[Dict[str, Any]]]:
        """Извлекает текст из DOCX с метаданными о параграфах"""
        text_parts = []
        metadata = []

        try:
            doc = Document(file_path)
            for para_num, paragraph in enumerate(doc.paragraphs, start=1):
                para_text = paragraph.text
                if para_text.strip():
                    start_pos = len("".join(text_parts))
                    text_parts.append(para_text)
                    metadata.append({
                        "paragraph": para_num,
                        "start_position": start_pos,
                        "end_position": start_pos + len(para_text)
                    })
        except Exception as e:
            raise Exception(f"Error extracting DOCX text: {str(e)}")

        full_text = "\n".join(text_parts)
        return full_text, metadata

    def process_document(self, file_path: str, filename: str) -> List[Dict[str, Any]]:
        """Обрабатывает документ и возвращает чанки с метаданными"""
        file_ext = Path(file_path).suffix.lower()

        if file_ext == ".pdf":
            full_text, page_metadata = self.extract_text_from_pdf(file_path)
        elif file_ext == ".docx":
            full_text, page_metadata = self.extract_text_from_docx(file_path)
        else:
            raise ValueError(f"Unsupported file format: {file_ext}")

        # Разбиваем текст на чанки
        chunks = self.text_splitter.split_text(full_text)

        # Добавляем метаданные к каждому чанку
        processed_chunks = []
        current_position = 0

        for i, chunk in enumerate(chunks):
            chunk_start = full_text.find(chunk, current_position)
            chunk_end = chunk_start + len(chunk)

            # Находим страницу/параграф для этого чанка
            page_info = None
            for meta in page_metadata:
                if chunk_start >= meta["start_position"] and chunk_start < meta["end_position"]:
                    page_info = meta.get("page") or meta.get("paragraph")
                    break

            processed_chunks.append({
                "text": chunk,
                "metadata": {
                    "filename": filename,
                    "chunk_id": i,
                    "page": page_info if page_info is not None else 0,
                    "start_position": chunk_start if chunk_start >= 0 else 0,
                    "end_position": chunk_end if chunk_end >= 0 else 0,
                    "chunk_size": len(chunk)
                }
            })

            current_position = chunk_start + 1

        return processed_chunks

    def get_supported_extensions(self) -> List[str]:
        """Возвращает список поддерживаемых расширений"""
        return [".pdf", ".docx"]
