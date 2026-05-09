from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


class Settings(BaseSettings):
    dashscope_api_key: str = Field(default="", alias="DASHSCOPE_API_KEY")
    qwen_chat_model: str = Field(default="qwen-turbo", alias="QWEN_CHAT_MODEL")
    dashscope_embedding_model: str = Field(
        default="text-embedding-v1", alias="DASHSCOPE_EMBEDDING_MODEL"
    )
    chroma_dir: Path = Field(default=BASE_DIR / "data" / "chroma", alias="CHROMA_DIR")
    upload_dir: Path = Field(default=BASE_DIR / "data" / "uploads", alias="UPLOAD_DIR")
    log_file: Path = Field(default=BASE_DIR / "data" / "logs" / "app.log", alias="LOG_FILE")

    model_config = SettingsConfigDict(extra="ignore", populate_by_name=True)

    @property
    def document_index_path(self) -> Path:
        return self.upload_dir.parent / "documents.json"


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    settings.upload_dir.mkdir(parents=True, exist_ok=True)
    settings.chroma_dir.mkdir(parents=True, exist_ok=True)
    settings.document_index_path.parent.mkdir(parents=True, exist_ok=True)
    settings.log_file.parent.mkdir(parents=True, exist_ok=True)
    return settings
