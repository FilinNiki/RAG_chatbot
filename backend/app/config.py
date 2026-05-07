from pydantic_settings import BaseSettings
from typing import Optional


class Settings(BaseSettings):
    # LM Studio Configuration
    lm_studio_base_url: str = "http://127.0.0.1:1234/v1"
    lm_studio_api_key: str = "lm-studio"

    # Embedding Configuration
    # embedding_provider: "lmstudio" (через LM Studio API) или "local" (sentence-transformers)
    embedding_provider: str = "local"
    embedding_model: str = "BAAI/bge-m3"        # для local: HuggingFace model id
    lmstudio_embedding_model: str = "nomic-embed-text"  # используется только при provider=lmstudio
    embedding_dimension: int = 1024
    local_model_dir: str = "D:/lmstudio/models"  # куда скачивать модель

    # ChromaDB Configuration
    chroma_persist_directory: str = "./data/chroma_db"

    # Document Processing
    chunk_size: int = 800
    chunk_overlap: int = 150
    top_k_results: int = 5

    # File Upload
    upload_dir: str = "./uploads"
    max_file_size: int = 50000000

    # Server Configuration
    host: str = "0.0.0.0"
    port: int = 8001

    # Authentication
    secret_key: str = "your-secret-key-change-in-production-123456789"
    admin_username: str = "admin"
    admin_password: str = "admin123"

    class Config:
        env_file = ".env"
        case_sensitive = False


settings = Settings()
