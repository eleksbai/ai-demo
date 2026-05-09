import shutil
from pathlib import Path
from uuid import uuid4

from fastapi import Depends, FastAPI, File, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from backend.config import Settings, get_settings
from backend.document_store import DocumentStore
from backend.loaders import SUPPORTED_EXTENSIONS
from backend.rag import RagService
from backend.schemas import ChatRequest, ChatResponse, DocumentInfo
from backend.session import get_or_create_session_id


app = FastAPI(title="AI Customer Service")


def get_document_store(settings: Settings = Depends(get_settings)) -> DocumentStore:
    return DocumentStore(settings.document_index_path)


def get_rag_service(settings: Settings = Depends(get_settings)) -> RagService:
    if not hasattr(app.state, "rag_service"):
        app.state.rag_service = RagService(settings)
    return app.state.rag_service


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
) -> DocumentInfo:
    get_or_create_session_id(request, response)
    filename = Path(file.filename or "").name
    extension = Path(filename).suffix.lower()
    if extension not in SUPPORTED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail="Only PDF, TXT, MD, and DOCX files are supported.",
        )

    document_id = uuid4().hex
    saved_path = await rag.save_upload(document_id, file)
    try:
        chunk_count = rag.index_file(document_id, saved_path, filename)
    except Exception:
        shutil.rmtree(saved_path.parent, ignore_errors=True)
        raise

    return store.add(filename, chunk_count, document_id=document_id)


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
    return {"deleted": True}


@app.post("/api/chat", response_model=ChatResponse)
def chat(
    payload: ChatRequest,
    request: Request,
    response: Response,
    rag: RagService = Depends(get_rag_service),
) -> ChatResponse:
    get_or_create_session_id(request, response)
    answer, sources = rag.answer(
        message=payload.message,
        show_sources=payload.show_sources,
    )
    return ChatResponse(answer=answer, sources=sources)


FRONTEND_DIR = Path(__file__).resolve().parent.parent / "frontend"
app.mount("/static", StaticFiles(directory=FRONTEND_DIR), name="static")


@app.get("/")
def index() -> FileResponse:
    return FileResponse(FRONTEND_DIR / "index.html")
