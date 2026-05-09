import os
import shutil
from pathlib import Path

from fastapi import HTTPException, UploadFile
from langchain_chroma import Chroma
from langchain_community.chat_models.tongyi import ChatTongyi
from langchain_community.embeddings import DashScopeEmbeddings
from langchain_core.documents import Document
from langchain_core.messages import HumanMessage, SystemMessage
from langchain_text_splitters import RecursiveCharacterTextSplitter

from backend.config import Settings
from backend.loaders import load_file
from backend.schemas import SourceSnippet


class RagService:
    def __init__(self, settings: Settings):
        self.settings = settings
        self._vectorstore: Chroma | None = None

    def _require_api_key(self) -> None:
        if not self.settings.dashscope_api_key:
            raise HTTPException(
                status_code=500,
                detail="Missing DASHSCOPE_API_KEY. Configure it in the .env file.",
            )
        os.environ["DASHSCOPE_API_KEY"] = self.settings.dashscope_api_key

    def _embeddings(self) -> DashScopeEmbeddings:
        self._require_api_key()
        return DashScopeEmbeddings(model=self.settings.dashscope_embedding_model)

    def _chat_model(self) -> ChatTongyi:
        self._require_api_key()
        return ChatTongyi(model=self.settings.qwen_chat_model, temperature=0)

    def _db(self) -> Chroma:
        if self._vectorstore is None:
            self._vectorstore = Chroma(
                collection_name="product_manuals",
                embedding_function=self._embeddings(),
                persist_directory=str(self.settings.chroma_dir),
            )
        return self._vectorstore

    async def save_upload(self, document_id: str, upload: UploadFile) -> Path:
        safe_filename = Path(upload.filename or "manual").name
        target_dir = self.settings.upload_dir / document_id
        target_dir.mkdir(parents=True, exist_ok=True)
        target_path = target_dir / safe_filename

        with target_path.open("wb") as handle:
            while chunk := await upload.read(1024 * 1024):
                handle.write(chunk)
        return target_path

    def index_file(self, document_id: str, path: Path, filename: str) -> int:
        raw_documents = load_file(path, filename)
        if not any(document.page_content.strip() for document in raw_documents):
            raise HTTPException(
                status_code=400,
                detail="The manual does not contain readable text.",
            )

        splitter = RecursiveCharacterTextSplitter(chunk_size=900, chunk_overlap=150)
        chunks = splitter.split_documents(raw_documents)
        for index, chunk in enumerate(chunks):
            chunk.metadata.update(
                {
                    "document_id": document_id,
                    "filename": filename,
                    "chunk_index": index,
                }
            )

        ids = [f"{document_id}:{index}" for index in range(len(chunks))]
        self._db().add_documents(chunks, ids=ids)
        return len(chunks)

    def delete_document(self, document_id: str) -> None:
        result = self._db().get(where={"document_id": document_id})
        ids = result.get("ids", [])
        if ids:
            self._db().delete(ids=ids)
        upload_dir = self.settings.upload_dir / document_id
        if upload_dir.exists():
            shutil.rmtree(upload_dir)

    def answer(
        self,
        message: str,
        show_sources: bool,
    ) -> tuple[str, list[SourceSnippet] | None]:
        question = message.strip()
        if not question:
            raise HTTPException(status_code=400, detail="Question cannot be empty.")

        documents = self._db().similarity_search(question, k=5)
        documents = [document for document in documents if document.page_content.strip()]
        if not documents:
            return "说明书中未找到相关信息。", [] if show_sources else None

        context = self._format_context(documents)
        prompt = (
            "请只根据以下产品说明书片段回答用户问题。"
            "如果片段中没有答案，必须回答“说明书中未找到相关信息。”\n\n"
            f"说明书片段：\n{context}\n\n"
            f"用户问题：{question}"
        )
        response = self._chat_model().invoke(
            [
                SystemMessage(content="你是严谨的产品 AI 客服，只能依据说明书回答。"),
                HumanMessage(content=prompt),
            ]
        )
        answer = str(response.content).strip() or "说明书中未找到相关信息。"
        sources = self._sources(documents) if show_sources else None
        return answer, sources

    def _format_context(self, documents: list[Document]) -> str:
        parts = []
        for index, document in enumerate(documents, start=1):
            metadata = document.metadata
            page = metadata.get("page")
            location = f"第 {page} 页" if page else f"片段 {metadata.get('chunk_index')}"
            parts.append(f"[{index}] {metadata.get('filename')} {location}\n{document.page_content}")
        return "\n\n".join(parts)

    def _sources(self, documents: list[Document]) -> list[SourceSnippet]:
        snippets = []
        for document in documents:
            text = " ".join(document.page_content.split())
            snippets.append(
                SourceSnippet(
                    filename=str(document.metadata.get("filename", "")),
                    page=document.metadata.get("page"),
                    chunk_index=document.metadata.get("chunk_index"),
                    text=text[:500],
                )
            )
        return snippets
