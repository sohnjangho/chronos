"""HTTP 라우트(만들기 · 다시 만들기)에서 생성의 LLM 앞 읽기는 이벤트 루프 밖(스레드 풀)에서 돈다(전체 검토 I-5 · R-42 ⑤,
에이전트 도구 길은 R-43 ① 로 그 자리에서) — 그동안 같은 프로세스의 다른 요청
(채팅 SSE · 핑)이 선다. 세션은 저장소의 꼴(contacts/router 의 run_in_threadpool(csv_import.run, session, …))대로 넘긴다:
요청은 스레드가 끝나기를 기다리므로 같은 세션을 두 스레드가 동시에 쓰지 않는다. 차례 「읽기 → commit → LLM」은 그대로.
시간은 재지 않는다 — 차례만 본다(다른 코루틴이 읽기 도중에 돌았는가 · 어느 스레드에서 읽었는가 · LLM 앞에 commit 했는가)."""

import asyncio
import threading
from types import SimpleNamespace

from app.llm import fake as llm_fake
from app.llm.client import LlmClient
from app.programs.progress import service as progress_service
from app.programs.reports import bindings
from app.programs.reports import service as reports_service
from app.programs.reports.schemas import ReportGenerateIn, ReportRegenerateIn
from app.tools import registry
from app.tools.context import ToolContext
from tests import milestone_kit, report_samples


def _watch(monkeypatch, events: list, threads: dict) -> None:
    """build_all · progress 를 부른 스레드를 적고, build_all 의 끝을 차례 목록에 적는다."""
    real_build, real_progress = bindings.build_all, progress_service.progress

    def build_all(sections, ctx):
        threads.setdefault("build_all", set()).add(threading.get_ident())
        out = real_build(sections, ctx)
        events.append("read")
        return out

    def progress(*args, **kwargs):
        threads.setdefault("progress", set()).add(threading.get_ident())
        return real_progress(*args, **kwargs)

    monkeypatch.setattr(bindings, "build_all", build_all)
    monkeypatch.setattr(progress_service, "progress", progress)


async def _run(path: str, session, sid: int):
    user = report_samples.admin_of(session)
    if path == "generate":
        return await reports_service.generate_report(session, user, sid, ReportGenerateIn(cadence="monthly", use_builtin=True))
    if path == "regenerate":
        rep = await reports_service.generate_report(session, user, sid, ReportGenerateIn(cadence="monthly", use_builtin=True))
        return await reports_service.regenerate_report(session, sid, rep.id, ReportRegenerateIn(use_builtin=True), user=user)
    registry.load_all()
    done = await registry.call("report.generate", {"cadence": "monthly"},
                               ToolContext(session=session, user=user, schedule_id=sid, emit=lambda e: None))
    assert done.ok, done.error
    return done


async def test_reading_runs_off_the_loop_on_the_http_paths_and_inline_on_the_tool_path(session, monkeypatch):
    """HTTP 라우트(만들기 · 다시 만들기)는 만들개 묶음(build_all)과 공정률 읽기(progress)를 루프 밖 스레드에서 돌린다.
    R-43 ①(재검토 I-A): 에이전트 도구 길은 전처럼 그 자리에서(루프 스레드) — 연결이 끊기면 에이전트 루프의 abort 가 같은 세션을
    기다리지 않고 쓰므로, 스레드 풀에 넘기면 두 스레드가 한 세션을 쓴다. 도구 길은 run_in_threadpool 을 한 번도 부르지 않는다."""
    from app.programs.reports import generator
    from app.programs.reports import service as reports_service_mod

    monkeypatch.setattr(llm_fake, "enabled", lambda: True)
    loop_thread = threading.get_ident()
    for path in ("generate", "regenerate", "tool"):
        sid = milestone_kit.late(session)
        threads: dict = {}
        pooled: list = []
        _watch(monkeypatch, [], threads)
        for mod in (generator, reports_service_mod):
            real_pool = mod.run_in_threadpool

            async def counted(fn, *a, _real=real_pool, _seen=pooled, **k):
                _seen.append(getattr(fn, "__name__", "?"))
                return await _real(fn, *a, **k)
            monkeypatch.setattr(mod, "run_in_threadpool", counted)
        done = await _run(path, session, sid)
        title = done.output["title"] if path == "tool" else done.title
        assert title == "월간 공정 보고서 — 시험 일정 (2027년 3월)", path   # 읽어 온 일정 이름(표의 줄 이름이 아니다)
        if path == "tool":
            assert pooled == [] and threads["build_all"] == threads["progress"] == {loop_thread}, path
        else:
            assert "_read_all" in pooled and "progress" in pooled, path
            assert threads["build_all"] and loop_thread not in threads["build_all"], path
            assert threads["progress"] and loop_thread not in threads["progress"], path
        monkeypatch.undo()
        monkeypatch.setattr(llm_fake, "enabled", lambda: True)


async def test_other_coroutines_run_while_the_report_reads(session, monkeypatch):
    """읽는 동안 루프의 다른 코루틴이 돈다 — 읽기가 루프를 막으면 문이 열리지 않아 기다림이 끝까지 간다(False)."""
    monkeypatch.setattr(llm_fake, "enabled", lambda: True)
    sid = milestone_kit.late(session)
    gate, seen = threading.Event(), {}
    real = bindings.build_all

    def build_all(sections, ctx):
        seen["started"] = True
        seen["other_ran"] = gate.wait(5)  # 루프의 다른 코루틴이 연다 — 차례만 본다(넉넉한 상한은 막혔을 때 끝내려고)
        return real(sections, ctx)

    async def other():
        for _ in range(1000):
            if seen.get("started"):
                gate.set()
                return
            await asyncio.sleep(0.005)

    monkeypatch.setattr(bindings, "build_all", build_all)
    await asyncio.gather(_run("generate", session, sid), other())
    assert seen["other_ran"] is True


async def test_read_then_commit_then_llm(session, monkeypatch):
    """LLM(요약 절)은 읽기와 그 뒤의 commit 이 끝난 다음에 루프에서 부른다 — 스레드가 세션을 쓰는 동안 LLM 을 기다리지 않는다."""
    sid = milestone_kit.late(session)
    events: list = []
    threads: dict = {}
    _watch(monkeypatch, events, threads)
    real_commit = session.commit

    def commit():
        events.append("commit")
        real_commit()

    async def chat(self, purpose, messages, **kwargs):
        events.append(("llm", threading.get_ident()))
        return SimpleNamespace(finish_reason="stop", text="요약입니다.", parsed=None)

    monkeypatch.setattr(session, "commit", commit)
    monkeypatch.setattr(llm_fake, "enabled", lambda: False)
    monkeypatch.setattr(LlmClient, "chat", chat)
    await _run("generate", session, sid)
    first_llm = next(i for i, e in enumerate(events) if isinstance(e, tuple))
    assert events.index("read") < first_llm and events[first_llm - 1] == "commit"   # 읽기 → commit → LLM
    assert events[first_llm][1] == threading.get_ident()                              # LLM 은 루프에서
