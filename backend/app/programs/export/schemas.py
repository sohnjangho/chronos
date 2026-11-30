from typing import Literal

from pydantic import BaseModel, ConfigDict

from app.programs.export.book import BookOptions, Target


class Strict(BaseModel):
    """모르는 칸은 받지 않는다."""

    model_config = ConfigDict(extra="forbid")


class BookIn(Strict):
    target: Literal["gantt", "table", "progress", "compare"]
    options: BookOptions = BookOptions()
    token: str | None = None  # 미리보기가 준 것 — 파일 요청에 실어 보낸다
    unit: Literal["week", "month"] = "week"  # 공정률(Task 4)
    base: str = "current"  # 비교(Task 4)
    other: str | None = None


class BookPreviewOut(BaseModel):
    token: str
    file_name: str
    notes: list[str]
    sheets: list[dict]


class PrintedIn(Strict):
    target: Target
    format: Literal["pdf"] = "pdf"
