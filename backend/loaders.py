from pathlib import Path

from dashscope import MultiModalConversation
from docx import Document as DocxDocument
from fastapi import HTTPException
from langchain_core.documents import Document
from pypdf import PdfReader

from backend.config import Settings

TEXT_EXTENSIONS = {".txt", ".md"}
PDF_EXTENSIONS = {".pdf"}
WORD_EXTENSIONS = {".docx"}
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp"}
SUPPORTED_EXTENSIONS = TEXT_EXTENSIONS | PDF_EXTENSIONS | WORD_EXTENSIONS | IMAGE_EXTENSIONS


def source_type_for_extension(extension: str) -> str:
    if extension in TEXT_EXTENSIONS:
        return "text"
    if extension in PDF_EXTENSIONS:
        return "pdf"
    if extension in WORD_EXTENSIONS:
        return "word"
    if extension in IMAGE_EXTENSIONS:
        return "image"
    return "unknown"


def load_file(path: Path, filename: str, settings: Settings) -> list[Document]:
    extension = path.suffix.lower()
    if extension not in SUPPORTED_EXTENSIONS:
        supported = ", ".join(sorted(SUPPORTED_EXTENSIONS))
        raise ValueError(f"不支持的文件格式：{extension}。支持格式：{supported}")

    if extension in TEXT_EXTENSIONS:
        text = path.read_text(encoding="utf-8", errors="ignore")
        return [Document(page_content=text, metadata={"filename": filename, "source_type": "text"})]

    if extension == ".pdf":
        reader = PdfReader(str(path))
        if len(reader.pages) > settings.max_pdf_pages:
            raise HTTPException(
                status_code=400,
                detail=f"PDF 页数超过 {settings.max_pdf_pages} 页。",
            )
        documents = []
        for index, page in enumerate(reader.pages, start=1):
            text = page.extract_text() or ""
            if text.strip():
                documents.append(
                    Document(
                        page_content=text,
                        metadata={"filename": filename, "page": index, "source_type": "pdf"},
                    )
                )
        return documents

    if extension in IMAGE_EXTENSIONS:
        text = extract_image_text(path, settings)
        return [
            Document(
                page_content=text,
                metadata={"filename": filename, "source_type": "image"},
            )
        ]

    docx = DocxDocument(str(path))
    paragraphs = [paragraph.text for paragraph in docx.paragraphs if paragraph.text.strip()]
    return [
        Document(
            page_content="\n".join(paragraphs),
            metadata={"filename": filename, "source_type": "word"},
        )
    ]


def extract_image_text(path: Path, settings: Settings) -> str:
    if not settings.dashscope_api_key:
        raise HTTPException(
            status_code=500,
            detail="Missing DASHSCOPE_API_KEY. Configure it in the .env file.",
        )

    messages = [
        {
            "role": "user",
            "content": [
                {"image": path.resolve().as_uri()},
                {
                    "text": (
                        "请提取这张产品说明书图片中的全部文字。"
                        "只输出图片中可见的文字，不要添加解释。"
                    )
                },
            ],
        }
    ]
    response = MultiModalConversation.call(
        model=settings.dashscope_vision_model,
        api_key=settings.dashscope_api_key,
        messages=messages,
    )
    text = _extract_dashscope_text(response)
    if not text.strip():
        raise HTTPException(
            status_code=400,
            detail="图片 OCR 失败，请上传清晰图片或改用 PDF/DOCX/Markdown。",
        )
    return text


def _extract_dashscope_text(response) -> str:
    try:
        message = response.output.choices[0].message
        content = message.get("content") if isinstance(message, dict) else message.content
    except Exception as exc:
        raise HTTPException(
            status_code=400,
            detail="图片 OCR 失败，请上传清晰图片或改用 PDF/DOCX/Markdown。",
        ) from exc

    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for item in content:
            if isinstance(item, dict):
                parts.append(str(item.get("text") or ""))
            else:
                parts.append(str(getattr(item, "text", "") or ""))
        return "\n".join(part for part in parts if part)
    return str(content or "")
