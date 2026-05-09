from dataclasses import dataclass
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
from backend.loaders import load_file, source_type_for_extension
from backend.manual_validation import validate_file_size, validate_manual_documents
from backend.schemas import ChatHistoryMessage, SourceSnippet


@dataclass(frozen=True)
class IndexResult:
    chunk_count: int
    file_size: int
    source_type: str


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

    async def save_upload(self, document_id: str, upload: UploadFile, max_bytes: int) -> Path:
        safe_filename = Path(upload.filename or "manual").name
        target_dir = self.settings.upload_dir / document_id
        target_dir.mkdir(parents=True, exist_ok=True)
        target_path = target_dir / safe_filename

        total_size = 0
        with target_path.open("wb") as handle:
            while chunk := await upload.read(1024 * 1024):
                total_size += len(chunk)
                if total_size > max_bytes:
                    shutil.rmtree(target_dir, ignore_errors=True)
                    limit_mb = max_bytes // (1024 * 1024)
                    raise HTTPException(
                        status_code=400,
                        detail=f"文件超过 {limit_mb}MB 上限。",
                    )
                handle.write(chunk)
        return target_path

    def index_file(self, document_id: str, path: Path, filename: str) -> IndexResult:
        source_type = source_type_for_extension(path.suffix.lower())
        file_size = path.stat().st_size
        validate_file_size(file_size, source_type, self.settings)

        raw_documents = load_file(path, filename, self.settings)
        if not any(document.page_content.strip() for document in raw_documents):
            raise HTTPException(
                status_code=400,
                detail="说明书可读文本过少，无法建立索引。",
            )
        validate_manual_documents(raw_documents, self.settings)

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
        self.delete_vectors(document_id)
        self._db().add_documents(chunks, ids=ids)
        return IndexResult(
            chunk_count=len(chunks),
            file_size=file_size,
            source_type=source_type,
        )

    def delete_vectors(self, document_id: str) -> None:
        result = self._db().get(where={"document_id": document_id})
        ids = result.get("ids", [])
        if ids:
            self._db().delete(ids=ids)

    def delete_document(self, document_id: str) -> None:
        self.delete_vectors(document_id)
        upload_dir = self.settings.upload_dir / document_id
        if upload_dir.exists():
            shutil.rmtree(upload_dir)

    def answer(
        self,
        message: str,
        show_sources: bool,
        history: list[ChatHistoryMessage] | None = None,
    ) -> tuple[str, list[SourceSnippet] | None]:
        question = message.strip()
        if not question:
            raise HTTPException(status_code=400, detail="Question cannot be empty.")

        conversation_context = self._format_history(history or [])
        retrieval_query = self._retrieval_query(question, history or [])
        documents = self._db().similarity_search(retrieval_query, k=5)
        documents = [document for document in documents if document.page_content.strip()]
        if not documents:
            return "未找到相关产品信息。", [] if show_sources else None

        context = self._format_context(documents)
        prompt = (
            "请只根据以下产品资料片段回答用户问题。必须遵守：\n"
            "1. 先确定用户咨询的是哪个具体产品，回答开头必须自然、热情地包含该产品名称或型号；"
            "不要固定使用“产品：<产品名称或型号>”这种死板格式。\n"
            "2. 具体参数、数值、维护方法、故障处理必须和该具体产品绑定，不能把不同产品的参数混合回答。\n"
            "3. 如果无法确定具体产品，必须礼貌地请用户明确产品名称或型号，不要猜测。\n"
            "4. 如果资料片段中没有该产品或没有对应参数，必须回答“未找到相关产品信息。”\n"
            "5. 如果用户没有问具体细节，则相关内容用简单的一句话介绍，不长篇大论”\n"
            "6. 最近对话只用于理解代词、省略和上下文，不得把对话内容当成产品事实。\n\n"
            f"产品资料片段：\n{context}\n\n"
            f"最近对话：\n{conversation_context}\n\n"
            f"用户问题：{question}"
        )
        response = self._chat_model().invoke(
            [
                SystemMessage(
                    content=(
                        "你是严谨的产品 AI 客服。回答前必须先锁定具体产品，"
                        "所有参数都必须来自同一具体产品的资料。表达要自然、热情，"
                        "但开头必须包含产品名称或型号，避免客户混乱。"
                        "语言上要简洁，干练"
                    )
                ),
                HumanMessage(content=prompt),
            ]
        )
        answer = str(response.content).strip() or "未找到相关产品信息。"
        sources = self._sources(documents) if show_sources else None
        return answer, sources

    def _retrieval_query(self, question: str, history: list[ChatHistoryMessage]) -> str:
        recent_user_context = " ".join(
            " ".join(item.content.split())[:300]
            for item in history[-6:]
            if item.role == "user"
        )
        return f"{recent_user_context}\n{question}".strip()

    def _format_history(self, history: list[ChatHistoryMessage]) -> str:
        if not history:
            return "无"
        lines = []
        for item in history[-6:]:
            role = "用户" if item.role == "user" else "客服"
            content = " ".join(item.content.split())[:500]
            if content:
                lines.append(f"{role}：{content}")
        return "\n".join(lines) if lines else "无"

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
