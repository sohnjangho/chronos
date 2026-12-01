import { useEffect, useRef, useState } from 'react';
import type { ProgramProps } from '../../os/registry';
import { useWindows, workArea } from '../../os/windowStore';
import { useZoom, zoomOf } from '../../os/zoom';
import Badge from '../../shared/ui/Badge';
import Composer from './Composer';
import ContextPanel from './ContextPanel';
import Conversation from './Conversation';
import ModelPicker from './ModelPicker';
import { useChat } from './chatStore';
import ThreadList, { OtherProjectNote, sessionTitle } from './ThreadList';
import './chat.css';

/** 창 본문 너비가 이 이상이면 큰 화면(왼쪽 대화 목록 · 가운데 대화 · 오른쪽 컨텍스트). */
export const WIDE_MIN = 1100;

/** 창 너비(확대면 작업 영역)를 배율로 나눈 본문 CSS 너비로 큰 화면인지 본다. */
function useWide(windowId: string): boolean {
  const win = useWindows((s) => s.wins.find((w) => w.id === windowId));
  useWindows((s) => s.insetRight);
  const zoom = useZoom((s) => zoomOf(s.levels, 'chat'));
  if (windowId === 'tablet-main') return true;
  if (!win) return false;
  const outer = win.maximized ? workArea().w : win.w;
  return (outer * 100) / zoom >= WIDE_MIN;
}

export const ASK_REJECTED = '앞의 요청이 끝난 뒤 다시 보내 주세요.';

/** 이미 보낸 ask 의 params 객체(StrictMode 가 효과를 두 번 불러도, 같은 params 로 다시 그려져도 한 번만 보낸다). */
const asked = new WeakSet<object>();

/** 보내기가 거절됐다는 안내를 지금 대화의 안내 줄에 둔다(이미 다른 안내가 있으면 그대로). */
function noteRejected() {
  useChat.setState((s) => {
    const id = s.currentId;
    if (id === null) return s.notice ? s : { notice: ASK_REJECTED };
    const t = s.threads[id];
    return !t || t.notice ? s : { threads: { ...s.threads, [id]: { ...t, notice: ASK_REJECTED } } };
  });
}

/**
 * params: session(그 대화 열기) · resume_questionnaire(제출한 질문지로 이어 가기) · resume_approval(다시 짜기로
 * 거부한 승인 건으로 이어 가기) · compose(입력창에 미리 넣을 글, 보내지는 않는다 — Composer 가 읽는다) ·
 * ask(보낼 글: session 이 있으면 그 대화를 열고, 없으면 새 대화에서 한 번 보낸다).
 * 열린 창에 새 params 가 오면(같은 값이어도) 다시 따른다.
 */
function useFollowParams(params: ProgramProps['params']) {
  useEffect(() => {
    const session = Number(params?.session);
    const chat = useChat.getState();
    // 다른 창에서 고른 대화는 자기 프로젝트를 데리고 온다(메뉴바의 지금 프로젝트를 그 대화의 것으로). ask 는 바꾼 뒤에 보낸다.
    if (params?.ask) {
      if (asked.has(params)) return; // StrictMode 의 두 번째 효과·같은 params 재그림: 대화도 다시 열지 않는다
      asked.add(params);
      const ask = params.ask;
      void (async () => {
        if (Number.isInteger(session) && session > 0) {
          await chat.openSession(session);
          await chat.adoptProject(session);
        } else chat.newChat();
        if (!(await useChat.getState().send(ask))) noteRejected();
      })();
      return;
    }
    if (!Number.isInteger(session) || session <= 0) return;
    void chat.adoptProject(session);
    const questionnaire = Number(params?.resume_questionnaire);
    const approval = Number(params?.resume_approval);
    if (questionnaire > 0) void chat.resume(session, { questionnaire_id: questionnaire });
    else if (approval > 0) void chat.resume(session, { approval_id: approval });
    else void chat.openSession(session);
  }, [params]);
}

/** 작은 화면 위쪽: 대화 고르기(펼치면 대화 목록) · 새 대화 · 파일(펼치면 오른쪽 위에 대화 정보 패널, B2). */
function SessionBar() {
  const [open, setOpen] = useState(false);
  const [filesOpen, setFilesOpen] = useState(false);
  const barRef = useRef<HTMLDivElement>(null);
  const title = useChat((s) => sessionTitle(s.sessions, s.currentId));
  const retries = useChat((s) => s.sessions.reduce((n, x) => n + (x.pending_retries ?? 0), 0));
  const fileCount = useChat((s) => (s.currentId === null ? 0 : (s.threads[s.currentId]?.files ?? []).filter((f) => !f.deleted).length));
  useEffect(() => {
    if (!filesOpen) return;
    const onDown = (e: PointerEvent) => {
      if (!barRef.current?.contains(e.target as Node)) setFilesOpen(false);
    };
    document.addEventListener('pointerdown', onDown);
    return () => document.removeEventListener('pointerdown', onDown);
  }, [filesOpen]);
  return (
    <div
      ref={barRef}
      className="ch-bar"
      onKeyDown={(e) => {
        if (e.key !== 'Escape') return;
        setOpen(false);
        setFilesOpen(false);
      }}
    >
      <button
        type="button"
        className="ch-pill ch-picker"
        aria-expanded={open}
        aria-label={`${title ? `대화 고르기: ${title}` : '대화 고르기'}${retries > 0 ? `, 다시 짜기 대기 ${retries}건` : ''}`}
        onClick={() => {
          setOpen(!open);
          setFilesOpen(false);
        }}
      >
        <span className="ch-ellipsis">{title || '대화 고르기'}</span>
        {retries > 0 && (
          <Badge tone="warning" className="ch-th-badge">
            다시 짜기 {retries}
          </Badge>
        )}
        <span aria-hidden="true">▾</span>
      </button>
      <span className="ch-gap" />
      <ModelPicker />
      <button type="button" className="ch-pill" onClick={() => useChat.getState().newChat()}>
        <span aria-hidden="true">+</span> 새 대화
      </button>
      <button
        type="button"
        className="ch-pill"
        aria-expanded={filesOpen}
        onClick={() => {
          setFilesOpen(!filesOpen);
          setOpen(false);
        }}
      >
        {fileCount > 0 ? `파일 (${fileCount})` : '파일'}
      </button>
      {open && (
        <div className="ch-pop">
          <ThreadList popover onPicked={() => setOpen(false)} />
        </div>
      )}
      {filesOpen && (
        <div className="ch-ctx-pop">
          <ContextPanel />
        </div>
      )}
    </div>
  );
}

interface ConvHeaderProps {
  isTabletMain?: boolean;
  showThreads?: boolean;
  onToggleThreads?: () => void;
  showContext?: boolean;
  onToggleContext?: () => void;
}

function ConvHeader({
  isTabletMain,
  showThreads,
  onToggleThreads,
  showContext,
  onToggleContext,
}: ConvHeaderProps) {
  const title = useChat((s) => sessionTitle(s.sessions, s.currentId));
  return (
    <div className="ch-head">
      {isTabletMain && (
        <button
          type="button"
          className="ch-pill"
          aria-pressed={showThreads}
          onClick={onToggleThreads}
        >
          대화 목록
        </button>
      )}
      <h2 className="ch-title ch-ellipsis">{title || '무엇을 도와드릴까요?'}</h2>
      <span className="ch-gap" />
      {isTabletMain && (
        <button
          type="button"
          className="ch-pill"
          aria-pressed={showContext}
          onClick={onToggleContext}
        >
          컨텍스트
        </button>
      )}
      <ModelPicker />
    </div>
  );
}

/** 에이전트 대화 프로그램. 창 너비 1100 이상(또는 태블릿 메인)이면 큰 화면, 미만이면 작은 화면. */
export default function Chat({ windowId, params }: ProgramProps) {
  const wide = useWide(windowId);
  const isTabletMain = windowId === 'tablet-main';
  const [showThreads, setShowThreads] = useState(true);
  const [showContext, setShowContext] = useState(true);
  useFollowParams(params);
  useEffect(() => {
    void useChat.getState().loadSessions();
  }, []);
  return (
    <div className={`ch-root ${wide ? 'is-wide' : 'is-narrow'}`}>
      {wide && (!isTabletMain || showThreads) && <ThreadList />}
      <div className="ch-main">
        {wide ? (
          <ConvHeader
            isTabletMain={isTabletMain}
            showThreads={showThreads}
            onToggleThreads={() => setShowThreads((v) => !v)}
            showContext={showContext}
            onToggleContext={() => setShowContext((v) => !v)}
          />
        ) : (
          <SessionBar />
        )}
        <OtherProjectNote />
        <Conversation />
        <Composer params={params} />
      </div>
      {wide && (!isTabletMain || showContext) && <ContextPanel />}
    </div>
  );
}
