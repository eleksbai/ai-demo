from pydantic import BaseModel, Field


class DocumentInfo(BaseModel):
    document_id: str
    filename: str
    chunk_count: int
    created_at: str
    file_size: int | None = None
    content_type: str | None = None
    source_type: str | None = None


class ChatHistoryMessage(BaseModel):
    role: str = Field(pattern="^(user|assistant)$")
    content: str = Field(min_length=1, max_length=2000)


class ChatRequest(BaseModel):
    message: str = Field(min_length=1)
    show_sources: bool = False
    history: list[ChatHistoryMessage] = Field(default_factory=list, max_length=12)


class SourceSnippet(BaseModel):
    filename: str
    chunk_index: int | None = None
    page: int | None = None
    text: str


class ChatResponse(BaseModel):
    answer: str
    sources: list[SourceSnippet] | None = None
