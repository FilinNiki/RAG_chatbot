"""
Скрипт для запуска RAG Document System Backend
"""
import uvicorn
from app.config import settings

if __name__ == "__main__":
    print("=" * 60)
    print("RAG Document System - Backend Server")
    print("=" * 60)
    print(f"Server URL: http://{settings.host}:{settings.port}")
    print(f"LM Studio URL: {settings.lm_studio_base_url}")
    print(f"API Docs: http://{settings.host}:{settings.port}/docs")
    print("=" * 60)
    print("\nНажмите Ctrl+C для остановки сервера\n")

    uvicorn.run(
        "app.main:app",
        host=settings.host,
        port=settings.port,
        reload=True,
        timeout_keep_alive=300,  # 5 минут для больших файлов
        limit_concurrency=10
    )
