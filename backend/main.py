import shutil
import time
from pathlib import Path
from uuid import uuid4

from fastapi import Depends, FastAPI, File, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from backend.config import Settings, get_settings
from backend.document_store import DocumentStore
from backend.loaders import SUPPORTED_EXTENSIONS, source_type_for_extension
from backend.logging_config import setup_logging
from backend.rag import RagService
from backend.schemas import ChatRequest, ChatResponse, DocumentInfo
from backend.session import get_or_create_session_id


app = FastAPI(title="AI Customer Service")
logger = setup_logging(get_settings())


@app.middleware("http")
async def log_requests(request: Request, call_next):
    start = time.perf_counter()
    try:
        response = await call_next(request)
    except Exception:
        duration_ms = (time.perf_counter() - start) * 1000
        logger.exception(
            "request_error method=%s path=%s duration_ms=%.2f",
            request.method,
            request.url.path,
            duration_ms,
        )
        raise

    duration_ms = (time.perf_counter() - start) * 1000
    logger.info(
        "request method=%s path=%s status=%s duration_ms=%.2f",
        request.method,
        request.url.path,
        response.status_code,
        duration_ms,
    )
    return response


def get_document_store(settings: Settings = Depends(get_settings)) -> DocumentStore:
    return DocumentStore(settings.document_index_path)


def get_rag_service(settings: Settings = Depends(get_settings)) -> RagService:
    if not hasattr(app.state, "rag_service"):
        app.state.rag_service = RagService(settings)
    return app.state.rag_service


def _upload_limit_bytes(settings: Settings, source_type: str) -> int:
    limit_mb = settings.max_image_file_mb if source_type == "image" else settings.max_manual_file_mb
    return limit_mb * 1024 * 1024


@app.get("/api/session")
def read_session(request: Request, response: Response) -> dict[str, str]:
    session_id = get_or_create_session_id(request, response)
    return {"session_id": session_id}


@app.get("/api/documents", response_model=list[DocumentInfo])
def list_documents(
    request: Request,
    response: Response,
    store: DocumentStore = Depends(get_document_store),
) -> list[DocumentInfo]:
    get_or_create_session_id(request, response)
    return store.list()


@app.post("/api/documents", response_model=DocumentInfo)
async def upload_document(
    request: Request,
    response: Response,
    file: UploadFile = File(...),
    store: DocumentStore = Depends(get_document_store),
    rag: RagService = Depends(get_rag_service),
    settings: Settings = Depends(get_settings),
) -> DocumentInfo:
    get_or_create_session_id(request, response)
    filename = Path(file.filename or "").name
    logger.info("document_upload_started filename=%s", filename)
    extension = Path(filename).suffix.lower()
    if extension not in SUPPORTED_EXTENSIONS:
        if extension == ".doc":
            detail = "不支持的文件格式：.doc，请另存为 .docx 后上传。"
        else:
            detail = (
                "不支持的文件格式。支持 Markdown、TXT、PDF、DOCX、PNG、JPG、JPEG、WEBP。"
            )
        logger.info("document_upload_rejected filename=%s reason=%s", filename, detail)
        raise HTTPException(
            status_code=400,
            detail=detail,
        )

    document_id = uuid4().hex
    source_type = source_type_for_extension(extension)
    saved_path = await rag.save_upload(
        document_id,
        file,
        max_bytes=_upload_limit_bytes(settings, source_type),
    )
    try:
        index_result = rag.index_file(document_id, saved_path, filename)
    except Exception:
        shutil.rmtree(saved_path.parent, ignore_errors=True)
        raise

    if isinstance(index_result, int):
        chunk_count = index_result
        file_size = saved_path.stat().st_size
        indexed_source_type = source_type
    else:
        chunk_count = index_result.chunk_count
        file_size = index_result.file_size
        indexed_source_type = index_result.source_type

    document = store.add(
        filename,
        chunk_count,
        document_id=document_id,
        file_size=file_size,
        content_type=file.content_type,
        source_type=indexed_source_type,
    )
    logger.info(
        "document_upload_finished document_id=%s filename=%s chunks=%s",
        document.document_id,
        document.filename,
        document.chunk_count,
    )
    return document


@app.get("/api/documents/{document_id}/download")
def download_document(
    document_id: str,
    request: Request,
    response: Response,
    store: DocumentStore = Depends(get_document_store),
    settings: Settings = Depends(get_settings),
) -> FileResponse:
    get_or_create_session_id(request, response)
    document = store.get(document_id)
    if not document:
        raise HTTPException(status_code=404, detail="Document not found.")

    path = settings.upload_dir / document_id / Path(document.filename).name
    if not path.exists():
        raise HTTPException(status_code=404, detail="Original document file not found.")

    logger.info("document_downloaded document_id=%s filename=%s", document_id, document.filename)
    return FileResponse(path, filename=document.filename)


@app.delete("/api/documents/{document_id}")
def delete_document(
    document_id: str,
    request: Request,
    response: Response,
    store: DocumentStore = Depends(get_document_store),
    rag: RagService = Depends(get_rag_service),
) -> dict[str, bool]:
    get_or_create_session_id(request, response)
    if not store.get(document_id):
        raise HTTPException(status_code=404, detail="Document not found.")

    rag.delete_document(document_id)
    store.remove(document_id)
    logger.info("document_deleted document_id=%s", document_id)
    return {"deleted": True}


@app.post("/api/chat", response_model=ChatResponse)
def chat(
    payload: ChatRequest,
    request: Request,
    response: Response,
    rag: RagService = Depends(get_rag_service),
) -> ChatResponse:
    get_or_create_session_id(request, response)
    logger.info(
        "chat_started message_length=%s show_sources=%s",
        len(payload.message),
        payload.show_sources,
    )
    answer, sources = rag.answer(
        message=payload.message,
        show_sources=payload.show_sources,
        history=payload.history,
    )
    logger.info(
        "chat_finished answer_length=%s source_count=%s",
        len(answer),
        len(sources or []),
    )
    return ChatResponse(answer=answer, sources=sources)


FRONTEND_DIR = Path(__file__).resolve().parent.parent / "frontend"
app.mount("/static", StaticFiles(directory=FRONTEND_DIR), name="static")


@app.get("/")
def index() -> FileResponse:
    return FileResponse(FRONTEND_DIR / "index.html")
