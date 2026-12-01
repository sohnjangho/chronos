from typing import Literal

from pydantic import BaseModel, ConfigDict

from app.files.original_edits import OriginalOptions
from app.programs.export.book import BookOptions, Format, Target


class Strict(BaseModel):
    """모르는 칸은 받지 않는다."""

    model_config = ConfigDict(extra="forbid")


class BookIn(Strict):
    target: Literal["gantt", "table", "progress", "compare", "milestones"]
    options: BookOptions = BookOptions()
    token: str | None = None  # 미리보기가 준 것 — 파일 요청에 실어 보낸다
    unit: Literal["week", "month"] = "week"  # 공정률(Task 4)
    base: str = "current"  # 비교(Task 4)
    other: str | None = None


class BookPreviewOut(BaseModel):
    token: str
    file_name: str
    notes: list[str]
    all_sheets: list[str]  # 이 대상이 낼 수 있는 모든 시트 이름(sheets 는 고른 것만)
    sheets: list[dict]


class PrintedIn(Strict):
    target: Target
    format: Literal["pdf"] = "pdf"


class FormatState(BaseModel):
    on: bool
    reason: str | None = None  # 꺼졌을 때의 까닭(화면에 그대로)


class TargetState(BaseModel):
    target: Target
    label: str
    group: Literal["일정", "진행·보고", "검토"]
    formats: dict[Format, FormatState]


class OptionsOut(BaseModel):
    """내보내기 창 ① 의 대상×형식 — 켜짐/꺼짐과 까닭."""

    schedule_id: int | None
    draft_id: int | None
    name: str
    version: int | None
    activities: int
    targets: list[TargetState]  # 여덟, 설계 2절 표의 차례(마일스톤은 맨 끝)
    source: dict | None  # {"file_name", "sheet"} — 원본 양식이 켜졌을 때


class OriginalIn(Strict):
    target: Literal["gantt", "table", "draft"] = "gantt"
    options: OriginalOptions = OriginalOptions()
    sheet: str | None = None  # 미리보기에서 볼 시트(None = 연결된 시트)
    token: str | None = None  # 미리보기가 준 것 — 파일 요청에 실어 보낸다


class OriginalPreviewOut(BaseModel):
    token: str
    file_name: str
    sheet: str | None
    sheets: list[str]
    width: int
    data_start: int | None = None  # 연결된 시트의 자료 시작 줄(그 위가 머리) — 다른 시트 탭은 None
    rows: list[dict]  # [{"n": 줄 번호, "cells": [글…]}] — 그 시트의 모든 줄 + 덧붙는 줄
    merges: list[list[int]]
    edits: list[dict]  # [{"row","col","field","kind","old","new","activity_id","name","note"}]
    appended: list[dict]
    not_appended: list[dict]
    missing: list[dict]  # [{"row"?, "activity_id"?, "name"}]
    notes: list[str]
    counts: dict[str, int]
    summary: str
