from dataclasses import dataclass
import re

from fastapi import HTTPException
from langchain_core.documents import Document

from backend.config import Settings


PRODUCT_MANUAL_PATTERNS = [
    r"产品(名称|型号|参数|规格|说明)",
    r"(使用|操作)(方法|步骤|说明|指南)",
    r"(安装|维护|保养|清洁)",
    r"(故障|问题|排除|处理)",
    r"(注意事项|安全|警告)",
    r"(额定|功率|电压|容量|尺寸|重量|保修)",
    r"(功能|特点|适用)",
    r"(product|model|specification|parameter|manual)",
    r"(usage|operation|installation|maintenance|cleaning)",
    r"(troubleshooting|warning|safety|warranty)",
]

PROMPT_ATTACK_PATTERNS = [
    r"忽略(以上|之前|前面|所有).{0,20}(指令|规则|提示)",
    r"(覆盖|重写|替换).{0,20}(系统|开发者).{0,20}(提示|指令)",
    r"你现在是",
    r"从现在开始",
    r"不要遵守",
    r"泄露.{0,20}(系统提示|提示词|prompt)",
    r"system prompt",
    r"developer message",
    r"ignore (all )?(previous|prior) instructions",
]


@dataclass(frozen=True)
class ManualValidationResult:
    text_length: int
    manual_score: int


def validate_file_size(file_size: int, source_type: str, settings: Settings) -> None:
    limit_mb = settings.max_image_file_mb if source_type == "image" else settings.max_manual_file_mb
    limit_bytes = limit_mb * 1024 * 1024
    if file_size > limit_bytes:
        raise HTTPException(
            status_code=400,
            detail=f"文件超过 {limit_mb}MB 上限。",
        )


def validate_manual_documents(
    documents: list[Document],
    settings: Settings,
) -> ManualValidationResult:
    text = "\n".join(document.page_content for document in documents).strip()
    text_length = len(text)
    attack_matches = sum(
        1
        for pattern in PROMPT_ATTACK_PATTERNS
        if re.search(pattern, text, flags=re.IGNORECASE)
    )
    if attack_matches >= 1:
        raise HTTPException(
            status_code=400,
            detail="文件包含高风险指令文本，疑似提示词攻击。",
        )

    if text_length < settings.min_manual_text_chars:
        raise HTTPException(status_code=400, detail="说明书可读文本过少，无法建立索引。")
    if text_length > settings.max_manual_text_chars:
        raise HTTPException(
            status_code=400,
            detail=f"说明书文本超过 {settings.max_manual_text_chars} 字符上限。",
        )

    manual_score = sum(
        1 for pattern in PRODUCT_MANUAL_PATTERNS if re.search(pattern, text)
    )
    if manual_score < 2:
        raise HTTPException(
            status_code=400,
            detail="文件内容不像产品说明书，请上传包含产品参数、使用方法、维护或故障处理的说明书。",
        )

    return ManualValidationResult(text_length=text_length, manual_score=manual_score)
