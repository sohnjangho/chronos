"""화면 시험 자료(frontend/src/shared/milestones/__fixtures__)가 서버 읽기 API 응답 그대로인가.

서버 글·칸이 바뀌면 이 시험이 먼저 실패한다 — 그때 `CHRONOS_WRITE_FIXTURES=1` 로 돌리면 견주는 대신 자료 넷을 다시 쓴다
(화면 시험은 그 자료로 다시 맞춘다). 일정 id 는 DB 마다 달라 1 로 고정해 견준다.
"""

import json
import os
from datetime import date
from pathlib import Path

import pytest

from app.agent import context
from tests import milestone_kit as kit
from tests import schedules

FIXTURES = Path(__file__).resolve().parents[3] / "frontend" / "src" / "shared" / "milestones" / "__fixtures__"
NONE_TODAY = date(2026, 12, 1)  # none.json 의 data_date(일정에 Data Date 가 없어 서버가 오늘로 가정)


def late_with_delays(session) -> int:
    """kit.late + 반영된 지연(A 3일 「비로 타설 중지」 3/3) + 열린 지연(B 2일 「자재」 3/15) — testKit.ts 의 설명과 같다."""
    sid = kit.late(session)
    kit.delay(session, sid, "A", 3, "비로 타설 중지", date(2027, 3, 3))
    kit.delay(session, sid, "B", 2, "자재", date(2027, 3, 15), "open")
    return sid


def no_milestones(session) -> int:
    return kit.store(session, schedules.sample(), [], slip=False)


CASES = {"late": late_with_delays, "many": kit.many, "quiet": kit.quiet, "none": no_milestones}


@pytest.mark.skipif(not FIXTURES.is_dir(), reason="frontend 폴더가 없다")
@pytest.mark.parametrize("name", CASES)
def test_screen_fixtures_are_the_server_response(name, client, session, admin, monkeypatch):
    monkeypatch.setattr(context, "today", lambda: NONE_TODAY)
    r = client.get(f"/api/schedules/{CASES[name](session)}/milestones", headers=admin)  # preflight 10: 로그인 필수
    assert r.status_code == 200, r.json()
    got = {**r.json(), "schedule_id": 1}
    path = FIXTURES / f"{name}.json"
    if os.environ.get("CHRONOS_WRITE_FIXTURES") == "1":
        path.write_text(json.dumps(got, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        return
    assert got == json.loads(path.read_text(encoding="utf-8"))
