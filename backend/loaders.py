from pathlib import Path

from docx import Document as DocxDocument
from langchain_core.documents import Document
from pypdf import PdfReader


SUPPORTED_EXTENSIONS = {".pdf", ".txt", ".md", ".docx"}


def load_file(path: Path, filename: str) -> list[Document]:
    extension = path.suffix.lower()
    if extension not in SUPPORTED_EXTENSIONS:
        supported = ", ".join(sorted(SUPPORTED_EXTENSIONS))
        raise ValueError(f"不支持的文件格式：{extension}。支持格式：{supported}")

    if extension in {".txt", ".md"}:
        text = path.read_text(encoding="utf-8", errors="ignore")
        return [Document(page_content=text, metadata={"filename": filename})]

    if extension == ".pdf":
        reader = PdfReader(str(path))
        documents = []
        for index, page in enumerate(reader.pages, start=1):
            text = page.extract_text() or ""
            if text.strip():
                documents.append(
                    Document(
                        page_content=text,
                        metadata={"filename": filename, "page": index},
                    )
                )
        return documents

    docx = DocxDocument(str(path))
    paragraphs = [paragraph.text for paragraph in docx.paragraphs if paragraph.text.strip()]
    return [
        Document(
            page_content="\n".join(paragraphs),
            metadata={"filename": filename},
        )
    ]
