from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.agent.review import Edits
from app.db import get_session
from app.programs.drafts import service
from app.programs.drafts.schemas import ReviewOut
from app.security.deps import require_editor
from app.store.tables import User

# 초안은 그 대화를 만든 사용자와 관리자만 본다. 현장 관리자는 열 수 없다(일정 쓰기 규칙).
router = APIRouter(prefix="/api/drafts", tags=["drafts"])

SessionDep = Annotated[Session, Depends(get_session)]
EditorDep = Annotated[User, Depends(require_editor)]


@router.get("/{draft_id}/review")
def read_review(draft_id: int, session: SessionDep, user: EditorDep) -> ReviewOut:
    return service.view(session, service.find(session, draft_id, user))


@router.put("/{draft_id}/review")
def put_review(draft_id: int, body: Edits, session: SessionDep, user: EditorDep) -> ReviewOut:
    return service.save(session, service.find(session, draft_id, user), body)
