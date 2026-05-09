from pydantic import BaseModel, Field


class DocumentInfo(BaseModel):
    document_id: str
    filename: str
    chunk_count: int
    created_at: str


class ChatRequest(BaseModel):
    message: str = Field(min_length=1)
    show_sources: bool = False


class SourceSnippet(BaseModel):
    filename: str
    chunk_index: int | None = None
    page: int | None = None
    text: str


class ChatResponse(BaseModel):
    answer: str
    sources: list[SourceSnippet] | None = None
