from fastapi import FastAPI, UploadFile, File, HTTPException, Depends, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from typing import List, Optional
from sqlalchemy.orm import Session
from datetime import timedelta
import os
import uuid
import shutil
from pathlib import Path

from app.config import settings
from app.document_processor import DocumentProcessor
from app.vector_store import VectorStore
from app.rag_pipeline import RAGPipeline
from app.database import (
    init_db, get_db, Admin, User, Chat, Message, EmbeddingSettings
)
from app.auth import (
    get_current_admin, get_current_user, get_optional_admin,
    authenticate_admin, authenticate_user, create_admin, create_user,
    create_access_token, get_password_hash, ACCESS_TOKEN_EXPIRE_MINUTES
)


# Создаем необходимые директории
os.makedirs(settings.upload_dir, exist_ok=True)
os.makedirs(settings.chroma_persist_directory, exist_ok=True)

# Инициализация приложения
app = FastAPI(title="RAG Document System", version="2.0.0")

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Инициализация компонентов
document_processor = DocumentProcessor()
vector_store = VectorStore()
rag_pipeline = RAGPipeline(vector_store)


# ==================== Pydantic Models ====================

class LoginRequest(BaseModel):
    username: str
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


class RegisterResponse(BaseModel):
    message: str
    username: str


class QueryRequest(BaseModel):
    question: str
    chat_id: Optional[int] = None  # Если не указан - создается новый чат


class QueryResponse(BaseModel):
    answer: str
    sources: List[dict]
    query: str
    chat_id: int


class ChatInfo(BaseModel):
    id: int
    title: str
    created_at: str
    message_count: int


class MessageInfo(BaseModel):
    id: int
    role: str
    content: str
    sources: Optional[List[dict]]
    created_at: str


class EmbeddingSettingsRequest(BaseModel):
    chunk_size: Optional[int] = None
    chunk_overlap: Optional[int] = None
    top_k_results: Optional[int] = None


# ==================== Startup Event ====================

@app.on_event("startup")
async def startup_event():
    """Инициализация при запуске"""
    init_db()

    # Создаем админа по умолчанию если не существует
    from app.database import SessionLocal
    db = SessionLocal()
    try:
        admin = db.query(Admin).filter(Admin.username == settings.admin_username).first()
        if not admin:
            create_admin(db, settings.admin_username, settings.admin_password)
            print(f"Created default admin: {settings.admin_username}")
        else:
            print(f"Admin '{settings.admin_username}' already exists")

        # Создаем настройки эмбеддинга по умолчанию
        emb_settings = db.query(EmbeddingSettings).first()
        if not emb_settings:
            emb_settings = EmbeddingSettings(
                chunk_size=settings.chunk_size,
                chunk_overlap=settings.chunk_overlap,
                top_k_results=settings.top_k_results
            )
            db.add(emb_settings)
            db.commit()
            print("Created default embedding settings")
    finally:
        db.close()


# ==================== Public Endpoints ====================

@app.get("/")
async def root():
    """Корневой эндпоинт"""
    return {
        "message": "RAG Document System API",
        "version": "2.0.0",
        "endpoints": {
            "auth": {
                "admin_login": "POST /admin/login",
                "user_register": "POST /user/register",
                "user_login": "POST /user/login"
            },
            "user": {
                "query": "POST /query (requires auth)",
                "chats": "GET /chats (requires auth)",
                "chat_messages": "GET /chats/{chat_id} (requires auth)",
                "delete_chat": "DELETE /chats/{chat_id} (requires auth)"
            },
            "admin": {
                "upload": "POST /admin/upload (requires admin auth)",
                "documents": "GET /admin/documents (requires admin auth)",
                "delete_document": "DELETE /admin/documents/{id} (requires admin auth)",
                "settings": "GET/PUT /admin/settings (requires admin auth)"
            }
        }
    }


@app.get("/health")
async def health_check():
    """Проверка здоровья сервиса"""
    lm_studio_status = "unknown"
    try:
        models = vector_store.openai_client.models.list()
        lm_studio_status = "connected"
    except Exception as e:
        lm_studio_status = f"error: {str(e)}"

    return {
        "status": "healthy",
        "lm_studio_url": settings.lm_studio_base_url,
        "lm_studio_status": lm_studio_status,
        "vector_store": "active",
        "embedding_model": settings.embedding_model
    }


# ==================== Authentication ====================

@app.post("/admin/login", response_model=TokenResponse)
async def admin_login(request: LoginRequest, db: Session = Depends(get_db)):
    """Авторизация администратора"""
    admin = authenticate_admin(db, request.username, request.password)
    if not admin:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect username or password"
        )

    access_token = create_access_token(
        data={"sub": admin.username},
        user_type="admin",
        expires_delta=timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    )

    return TokenResponse(access_token=access_token)


@app.post("/user/register", response_model=TokenResponse)
async def user_register(request: LoginRequest, db: Session = Depends(get_db)):
    """Регистрация нового пользователя"""
    try:
        user = create_user(db, request.username, request.password)
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e)
        )

    access_token = create_access_token(
        data={"sub": user.username},
        user_type="user",
        expires_delta=timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    )

    return TokenResponse(access_token=access_token)


@app.post("/user/login", response_model=TokenResponse)
async def user_login(request: LoginRequest, db: Session = Depends(get_db)):
    """Авторизация пользователя"""
    user = authenticate_user(db, request.username, request.password)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect username or password"
        )

    access_token = create_access_token(
        data={"sub": user.username},
        user_type="user",
        expires_delta=timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    )

    return TokenResponse(access_token=access_token)


# ==================== User Endpoints (require session) ====================

@app.post("/query", response_model=QueryResponse)
async def query_documents(
    request: QueryRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Отправка вопроса (для авторизованных пользователей)"""
    if not request.question or not request.question.strip():
        raise HTTPException(status_code=400, detail="Question cannot be empty")

    try:
        # Получаем или создаем чат
        if request.chat_id:
            chat = db.query(Chat).filter(
                Chat.id == request.chat_id,
                Chat.user_id == user.id
            ).first()
            if not chat:
                raise HTTPException(status_code=404, detail="Chat not found")
        else:
            # Создаем новый чат
            chat = Chat(
                user_id=user.id,
                title=request.question[:50] + "..." if len(request.question) > 50 else request.question
            )
            db.add(chat)
            db.commit()
            db.refresh(chat)

        # Сохраняем сообщение пользователя
        user_message = Message(
            chat_id=chat.id,
            role="user",
            content=request.question
        )
        db.add(user_message)
        db.commit()

        # Получаем текущие настройки эмбеддинга
        emb_settings = db.query(EmbeddingSettings).first()
        top_k = emb_settings.top_k_results if emb_settings else settings.top_k_results

        # Генерируем ответ через RAG pipeline
        result = rag_pipeline.generate_response(request.question, top_k=top_k)

        # Сохраняем ответ ассистента
        assistant_message = Message(
            chat_id=chat.id,
            role="assistant",
            content=result["answer"],
            sources=result["sources"]
        )
        db.add(assistant_message)
        db.commit()

        return QueryResponse(
            answer=result["answer"],
            sources=result["sources"],
            query=result["query"],
            chat_id=chat.id
        )

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error processing query: {str(e)}")


@app.get("/chats", response_model=List[ChatInfo])
async def get_user_chats(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Получить список чатов пользователя"""
    chats = db.query(Chat).filter(Chat.user_id == user.id).order_by(Chat.updated_at.desc()).all()

    return [
        ChatInfo(
            id=chat.id,
            title=chat.title,
            created_at=chat.created_at.isoformat(),
            message_count=len(chat.messages)
        )
        for chat in chats
    ]


@app.get("/chats/{chat_id}", response_model=List[MessageInfo])
async def get_chat_messages(
    chat_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Получить сообщения чата"""
    chat = db.query(Chat).filter(
        Chat.id == chat_id,
        Chat.user_id == user.id
    ).first()

    if not chat:
        raise HTTPException(status_code=404, detail="Chat not found")

    return [
        MessageInfo(
            id=msg.id,
            role=msg.role,
            content=msg.content,
            sources=msg.sources,
            created_at=msg.created_at.isoformat()
        )
        for msg in chat.messages
    ]


@app.delete("/chats/{chat_id}")
async def delete_chat(
    chat_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Удалить чат"""
    chat = db.query(Chat).filter(
        Chat.id == chat_id,
        Chat.user_id == user.id
    ).first()

    if not chat:
        raise HTTPException(status_code=404, detail="Chat not found")

    db.delete(chat)
    db.commit()

    return {"message": "Chat deleted successfully", "chat_id": chat_id}


# ==================== Admin Endpoints ====================

@app.post("/admin/upload")
async def upload_document(
    file: UploadFile = File(...),
    admin: Admin = Depends(get_current_admin),
    db: Session = Depends(get_db)
):
    """Загрузка документа (только админ)"""
    file_ext = Path(file.filename).suffix.lower()
    if file_ext not in document_processor.get_supported_extensions():
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file format. Supported: {document_processor.get_supported_extensions()}"
        )

    file.file.seek(0, 2)
    file_size = file.file.tell()
    file.file.seek(0)

    if file_size > settings.max_file_size:
        raise HTTPException(
            status_code=400,
            detail=f"File size exceeds maximum allowed size of {settings.max_file_size} bytes"
        )

    file_path = None
    try:
        document_id = str(uuid.uuid4())
        file_path = os.path.join(settings.upload_dir, f"{document_id}_{file.filename}")

        with open(file_path, "wb") as buffer:
            shutil.copyfileobj(file.file, buffer)

        # Получаем текущие настройки эмбеддинга
        emb_settings = db.query(EmbeddingSettings).first()
        if emb_settings:
            document_processor.text_splitter._chunk_size = emb_settings.chunk_size
            document_processor.text_splitter._chunk_overlap = emb_settings.chunk_overlap

        chunks = document_processor.process_document(file_path, file.filename)
        vector_store.add_documents(chunks, document_id)

        return JSONResponse(
            status_code=200,
            content={
                "message": "Document uploaded and processed successfully",
                "document_id": document_id,
                "filename": file.filename,
                "chunks_count": len(chunks),
                "uploaded_by": admin.username
            }
        )

    except Exception as e:
        if file_path and os.path.exists(file_path):
            os.remove(file_path)
        raise HTTPException(status_code=500, detail=f"Error processing document: {str(e)}")


@app.get("/admin/documents")
async def get_documents(admin: Admin = Depends(get_current_admin)):
    """Получить список документов (только админ)"""
    try:
        documents = rag_pipeline.get_available_documents()
        return {
            "documents": documents,
            "count": len(documents)
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error retrieving documents: {str(e)}")


@app.delete("/admin/documents/{document_id}")
async def delete_document(
    document_id: str,
    admin: Admin = Depends(get_current_admin)
):
    """Удалить документ (только админ)"""
    try:
        vector_store.delete_document(document_id)

        for filename in os.listdir(settings.upload_dir):
            if filename.startswith(document_id):
                os.remove(os.path.join(settings.upload_dir, filename))

        return {
            "message": "Document deleted successfully",
            "document_id": document_id,
            "deleted_by": admin.username
        }

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error deleting document: {str(e)}")


@app.get("/admin/settings")
async def get_embedding_settings(
    admin: Admin = Depends(get_current_admin),
    db: Session = Depends(get_db)
):
    """Получить текущие настройки эмбеддинга (только админ)"""
    emb_settings = db.query(EmbeddingSettings).first()

    if not emb_settings:
        return {
            "chunk_size": settings.chunk_size,
            "chunk_overlap": settings.chunk_overlap,
            "top_k_results": settings.top_k_results
        }

    return {
        "chunk_size": emb_settings.chunk_size,
        "chunk_overlap": emb_settings.chunk_overlap,
        "top_k_results": emb_settings.top_k_results,
        "updated_at": emb_settings.updated_at.isoformat() if emb_settings.updated_at else None,
        "updated_by": emb_settings.updated_by
    }


@app.put("/admin/settings")
async def update_embedding_settings(
    request: EmbeddingSettingsRequest,
    admin: Admin = Depends(get_current_admin),
    db: Session = Depends(get_db)
):
    """Обновить настройки эмбеддинга (только админ)"""
    emb_settings = db.query(EmbeddingSettings).first()

    if not emb_settings:
        emb_settings = EmbeddingSettings()
        db.add(emb_settings)

    if request.chunk_size is not None:
        if request.chunk_size < 100 or request.chunk_size > 2000:
            raise HTTPException(status_code=400, detail="chunk_size must be between 100 and 2000")
        emb_settings.chunk_size = request.chunk_size

    if request.chunk_overlap is not None:
        if request.chunk_overlap < 0 or request.chunk_overlap > 500:
            raise HTTPException(status_code=400, detail="chunk_overlap must be between 0 and 500")
        emb_settings.chunk_overlap = request.chunk_overlap

    if request.top_k_results is not None:
        if request.top_k_results < 1 or request.top_k_results > 20:
            raise HTTPException(status_code=400, detail="top_k_results must be between 1 and 20")
        emb_settings.top_k_results = request.top_k_results

    emb_settings.updated_by = admin.username
    db.commit()
    db.refresh(emb_settings)

    return {
        "message": "Settings updated successfully",
        "chunk_size": emb_settings.chunk_size,
        "chunk_overlap": emb_settings.chunk_overlap,
        "top_k_results": emb_settings.top_k_results,
        "updated_by": admin.username
    }


# ==================== Legacy Endpoints (для обратной совместимости) ====================

@app.get("/documents")
async def get_documents_legacy():
    """Получить список документов (публичный, для обратной совместимости)"""
    try:
        documents = rag_pipeline.get_available_documents()
        return {
            "documents": documents,
            "count": len(documents)
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error retrieving documents: {str(e)}")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host=settings.host, port=settings.port)
