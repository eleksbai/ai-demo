from pathlib import Path

from fastapi.testclient import TestClient

from backend.document_store import DocumentStore
from backend.main import app, get_document_store, get_rag_service
from backend.schemas import SourceSnippet


class FakeRagService:
    def __init__(self, upload_root: Path):
        self.upload_root = upload_root
        self.deleted = []

    async def save_upload(self, document_id, upload):
        target_dir = self.upload_root / document_id
        target_dir.mkdir(parents=True, exist_ok=True)
        path = target_dir / upload.filename
        path.write_bytes(await upload.read())
        return path

    def index_file(self, document_id, path, filename):
        return 2

    def delete_document(self, document_id):
        self.deleted.append(document_id)

    def answer(self, message, show_sources):
        sources = None
        if show_sources:
            sources = [
                SourceSnippet(
                    filename="manual.txt",
                    chunk_index=0,
                    text="产品最大功率为 1200W。",
                )
            ]
        return "产品最大功率为 1200W。", sources


def make_client(tmp_path):
    store = DocumentStore(tmp_path / "documents.json")
    rag = FakeRagService(tmp_path / "uploads")
    app.dependency_overrides[get_document_store] = lambda: store
    app.dependency_overrides[get_rag_service] = lambda: rag
    return TestClient(app), rag


def teardown_function():
    app.dependency_overrides.clear()


def test_session_cookie_is_created(tmp_path):
    client, _ = make_client(tmp_path)

    response = client.get("/api/session")

    assert response.status_code == 200
    assert response.json()["session_id"]
    assert "ai_customer_session_id" in response.cookies


def test_upload_and_list_documents(tmp_path):
    client, _ = make_client(tmp_path)

    response = client.post(
        "/api/documents",
        files={"file": ("manual.txt", b"power: 1200W", "text/plain")},
    )

    assert response.status_code == 200
    document = response.json()
    assert document["filename"] == "manual.txt"
    assert document["chunk_count"] == 2
    assert document["document_id"]

    list_response = client.get("/api/documents")
    assert list_response.status_code == 200
    assert [item["document_id"] for item in list_response.json()] == [
        document["document_id"]
    ]


def test_documents_are_shared_across_sessions(tmp_path):
    client_a, _ = make_client(tmp_path)
    upload_response = client_a.post(
        "/api/documents",
        files={"file": ("manual.txt", b"power: 1200W", "text/plain")},
    )
    assert upload_response.status_code == 200
    document = upload_response.json()

    client_b, _ = make_client(tmp_path)
    list_response = client_b.get("/api/documents")

    assert list_response.status_code == 200
    assert [item["document_id"] for item in list_response.json()] == [
        document["document_id"]
    ]


def test_chat_source_toggle(tmp_path):
    client, _ = make_client(tmp_path)
    client.post(
        "/api/documents",
        files={"file": ("manual.txt", b"power: 1200W", "text/plain")},
    )

    without_sources = client.post(
        "/api/chat",
        json={
            "message": "最大功率是多少？",
            "show_sources": False,
        },
    )
    with_sources = client.post(
        "/api/chat",
        json={
            "message": "最大功率是多少？",
            "show_sources": True,
        },
    )

    assert without_sources.status_code == 200
    assert without_sources.json()["sources"] is None
    assert with_sources.status_code == 200
    assert with_sources.json()["sources"][0]["text"] == "产品最大功率为 1200W。"


def test_delete_document_removes_it_globally(tmp_path):
    client, rag = make_client(tmp_path)
    document = client.post(
        "/api/documents",
        files={"file": ("manual.txt", b"power: 1200W", "text/plain")},
    ).json()

    response = client.delete(f"/api/documents/{document['document_id']}")

    assert response.status_code == 200
    assert client.get("/api/documents").json() == []
    assert rag.deleted == [document["document_id"]]


def test_chat_uses_global_product_index(tmp_path):
    client, _ = make_client(tmp_path)

    response = client.post(
        "/api/chat",
        json={
            "message": "最大功率是多少？",
            "show_sources": False,
        },
    )

    assert response.status_code == 200
    assert response.json()["answer"] == "产品最大功率为 1200W。"
