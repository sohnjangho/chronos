from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.db import get_session
from app.programs.milestones import service
from app.programs.milestones.schemas import MilestonesOut
from app.security.deps import current_user

# 로그인한 사람은 누구나 읽는다(공정률 창과 같다). 읽기 전용.
router = APIRouter(prefix="/api/schedules", tags=["milestones"], dependencies=[Depends(current_user)])

SessionDep = Annotated[Session, Depends(get_session)]


@router.get("/{schedule_id}/milestones")
def read_milestones(schedule_id: int, session: SessionDep) -> MilestonesOut:
    return service.read(session, schedule_id)
