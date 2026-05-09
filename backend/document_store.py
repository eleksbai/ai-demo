import json
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock
from uuid import uuid4

from backend.schemas import DocumentInfo


class DocumentStore:
    """Stores the global document catalog.

    Uploaded manuals are shared by all browser sessions. Chat history remains
    browser-local on the frontend and is not stored here.
    """

    def __init__(self, index_path: Path):
        self.index_path = index_path
        self._lock = Lock()

    def _load(self) -> list[dict]:
        if not self.index_path.exists():
            return []
        with self.index_path.open("r", encoding="utf-8") as handle:
            data = json.load(handle)
        if isinstance(data, list):
            return data
        return []

    def _save(self, data: list[dict]) -> None:
        self.index_path.parent.mkdir(parents=True, exist_ok=True)
        with self.index_path.open("w", encoding="utf-8") as handle:
            json.dump(data, handle, ensure_ascii=False, indent=2)

    def add(
        self,
        filename: str,
        chunk_count: int,
        document_id: str | None = None,
        file_size: int | None = None,
        content_type: str | None = None,
        source_type: str | None = None,
    ) -> DocumentInfo:
        document = DocumentInfo(
            document_id=document_id or uuid4().hex,
            filename=filename,
            chunk_count=chunk_count,
            created_at=datetime.now(timezone.utc).isoformat(),
            file_size=file_size,
            content_type=content_type,
            source_type=source_type,
        )
        with self._lock:
            data = self._load()
            data.append(document.model_dump())
            self._save(data)
        return document

    def list(self) -> list[DocumentInfo]:
        return [DocumentInfo(**item) for item in self._load()]

    def get(self, document_id: str) -> DocumentInfo | None:
        for document in self.list():
            if document.document_id == document_id:
                return document
        return None

    def remove(self, document_id: str) -> bool:
        with self._lock:
            data = self._load()
            next_documents = [
                item for item in data if item.get("document_id") != document_id
            ]
            removed = len(next_documents) != len(data)
            if removed:
                self._save(next_documents)
            return removed
