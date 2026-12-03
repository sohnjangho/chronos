"""개발 콘솔 하네스: 12-02 에 더한 보고서 양식 학습의 코드 강제 규칙(에이전트 답 검증 · Word 읽기 한도)과 그 실엔진 시험.

입력은 이 모듈이 그 자리에서 만드는 몇 KB 의 Word 꾸러미뿐이다(임시 폴더, 나가면 지운다). LLM 은 부르지 않는다 — 에이전트의
답은 대본(정해진 JSON)으로 학습기의 검증 함수에 바로 넣는다. DB 를 쓰지 않는다."""

import io
import struct
import tempfile
import zipfile
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

from app.files import extract
from app.programs.devconsole.harness_live import Run
from app.programs.reports import docx_reader, learn_outline, learner, numcheck
from app.programs.reports.learn_outline import MAX_SECTIONS, build_outline

RULES: list[dict[str, Any]] = [
    {
        "id": "H-RPT-01", "group": "보고서", "area": "양식 학습",
        "title": "에이전트가 절을 고르고 코드가 검증함",
        "description": "Word 읽개가 사실(제목 후보 · 단계 · 표)과 표시(목록 · 목차 · 표지)를 담은 뼈대를 내고, 절 목록 초안은 그 "
                       "뼈대에서 build_outline 이 만든다(초안의 낱말 규칙은 확실한 제목만 연결 자료에 잇고, 한 제목에 두 자료의 낱말이 "
                       "함께 걸리면 잇지 않는다 — 연결 자료 23가지 가운데 무엇에 이을지는 LLM 이 정한다). 어느 후보를 절로 삼을지는 LLM 이 후보 번호로 "
                       "고르고, 코드가 검증한다: 프롬프트에 없던 번호는 버리고 세며, 같은 번호는 한 번만, 차례는 원본 차례, 제목은 늘 "
                       "문서의 글(에이전트가 쓴 제목은 쓰지 않음), 등록부에 없는 연결 자료는 쓰지 않고 알리며, 절은 24개까지. 남는 "
                       "것이 없으면 초안을 그대로 쓴다. 에이전트가 직접 입력이라 한 절은 낱말 규칙이 제목을 맞춰도 직접 입력이고, 규칙으로 "
                       "돌아가는 것은 등록부에 없는 연결 자료를 낸 절뿐이다. 초안과 달리 올리거나 빼거나 연결 자료를 다르게 정한 줄은 "
                       "decided_by=\"agent\" 와 까닭을 남긴다.",
        "code": "app/programs/reports/learn_outline.py:build_outline·candidate_number·picks_of·agree·_Builder · "
                "app/programs/reports/learner.py:_merge_llm · app/programs/reports/registry.py:ids",
        "mode": "LLM 판단(절 고르기) + 코드 검증 — 시험은 대본 답(LLM 안 부름)",
        "feedback_sample": '{"unknown_numbers": 1, "bad_bindings": ["지연 현황"], "notes": ["에이전트가 없는 후보 번호 1개를 내어 '
                           '버렸습니다", …]}',
    },
    {
        "id": "H-RPT-02", "group": "보고서", "area": "양식 학습",
        "title": "Word 읽기 한도 — 서버를 지키고 손상은 「손상」으로 알림",
        "description": "읽개는 꾸러미의 항목이 10,000개를 넘거나 document · styles · numbering 의 압축 풀린 크기 합이 "
                       "상한(30MB)을 넘으면 풀기 전에 「너무 큼」으로 멈춘다(그림처럼 읽지 않는 항목의 크기는 보지 않는다). 항목은 stored · deflate 로 "
                       "압축된 것만 받고(bzip2 · LZMA 등 다른 방식이 하나라도 있으면 풀기 전에 「손상」), 부분 파일은 그 상한까지만 풀어 "
                       "읽는다 — 한 번의 풀기도 상한 + 1 바이트로 묶인다(목록에 적힌 크기를 믿지 않음). DTD(<!DOCTYPE · <!ENTITY)가 있는 부분 "
                       "파일은 파싱 전에 거절한다(엔티티 확장 막기). 자동 번호의 시작 값(start · startOverride)은 0~9,999 로 묶고, "
                       "세어 가며 9,999 를 넘은 값은 로마 · 글자 꼴 대신 아라비아 숫자로 쓴다. 번호 글(lvlText)과 그린 번호는 32자까지, "
                       "번호 단계는 0~8 만 읽는다. 문단 50,000개 · 표 2,000개 · 뼈대 글 400,000자를 넘으면 예외 없이 거기서 멈추고, "
                       "한 표의 줄 5,000개를 넘으면 그 표는 앞 5,000줄만 세고 문서 읽기는 이어 간다 — 어느 쪽이든 「문서가 커서 "
                       "앞부분만 읽었습니다」 알림을 남긴다. 표 머리는 3줄 · 64칸까지(넘으면 "
                       "알림), 제목 한 줄은 200자 · 표 열 이름은 60자에서 자르고 「…」, 스타일 상속은 32걸음까지만 따라간다. Word 가 "
                       "아니거나 깨진 파일 · DTD 가 있는 파일 · 뜻밖의 오류는 그대로 새지 않고 DocxUnreadable(까닭 한 줄 — 「파일이 "
                       "손상되었거나 Word 형식이 아닙니다」, 암호 파일은 「암호가 걸린 파일입니다」, 너무 크면 「파일 안의 글이 너무 "
                       "큽니다」)로 바뀌고, 학습기는 글만으로 분석한다. 읽기는 이벤트 루프 밖(스레드)에서 돈다.",
        "code": "app/programs/reports/docx_reader.py:_open·_xml·_start·_Numbering·_read·_skeleton·read_docx · "
                "app/files/extract.py:check_archive·read_xml · app/programs/reports/learner.py:_read_source",
        "mode": "코드가 막음 — LLM 없음",
        "feedback_sample": '{"case": "풀면 상한을 넘는 꾸러미", "bytes": 629, "reason": "파일 안의 글이 너무 큽니다"}',
    },
    {
        "id": "H-RPT-03", "group": "보고서", "area": "보고서 생성",
        "title": "보고서의 수는 코드가 계산하고, 요약 글의 수는 코드 값과 대조함",
        "description": "보고서의 표 · 카드 · 수치는 코드가 일정에서 계산한다. AI 는 요약 글만 쓰고, 그 글에 나온 수와 날짜는 코드가 "
                       "계산한 값(진도율 · 예상 완료일 · 건수 등)과 한 글자씩 대조한다. 코드 값에 없는 수(반올림한 43% · 지어낸 "
                       "완료일)가 있으면 그 글을 쓰지 않고 어긴 수를 알려 한 번 다시 쓰게 하며, 그래도 어기면 코드가 쓴 자동 문안으로 "
                       "채운다. 사용자가 직접 고쳐 쓴 글도 같은 대조를 거쳐, 지어낸 수가 있으면 반영하지 않고 글은 그대로 둔다. 사용자가 "
                       "추가 메모나 기간 이름에 적은 수는 코드 값과 같이 허락한다. 줄 머리 번호는 수로 세지 않는다.",
        "code": "app/programs/reports/numcheck.py:invented · generator.py:_draft_prose_with_llm·revise_block_text",
        "mode": "코드가 막음 — 시험은 대본 답(LLM 안 부름)",
        "feedback_sample": '{"case": "반올림한 수", "invented": ["43"], "blocked": true}',
    },
]

W_NS = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
XML_HEAD = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
STYLES = (XML_HEAD + f"<w:styles {W_NS}>"
          + "".join(f'<w:style w:type="paragraph" w:styleId="Heading{n}"><w:name w:val="heading {n}"/></w:style>' for n in (1, 2))
          + "</w:styles>")


def _p(text: str, style: str | None = None, ppr: str = "") -> str:
    props = (f'<w:pStyle w:val="{style}"/>' if style else "") + ppr
    return (f'<w:p>{f"<w:pPr>{props}</w:pPr>" if props else ""}'
            f'<w:r><w:t xml:space="preserve">{escape(text)}</w:t></w:r></w:p>')


def _document(body: str) -> str:
    return XML_HEAD + f"<w:document {W_NS}><w:body>{body}<w:sectPr/></w:body></w:document>"


def _package(parts: dict[str, str]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, text in parts.items():
            z.writestr(name, text)
    return buf.getvalue()


def _read(data: bytes) -> docx_reader.DocxRead:
    with tempfile.TemporaryDirectory(prefix="chronos-harness-") as tmp:
        path = Path(tmp) / "harness.docx"
        path.write_bytes(data)
        return docx_reader.read_docx(path)


# ── 양식 학습: 에이전트 답 검증 ──────────────────────────────────────

HEADINGS = (("요약", "Heading1"), ("공정 현황", "Heading1"), ("세부 공정", "Heading2"), ("지연 현황", "Heading1"),
            ("향후 계획", "Heading1"), ("기타 사항", "Heading1"))  # 후보 c1~c6(원본 차례), c3 은 2단계라 초안이 싣지 않음
AGENT_ANSWER = {  # 대본 에이전트 답(이은 절은 까닭을 적는다 — R-41): 차례가 뒤섞임 · 없는 번호 c99 · 같은 번호 둘(c2 · C2) · 등록부에 없는 연결 자료 · 지어낸 제목
    "sections": [
        {"candidate": "c5", "block_kind": "table", "data_binding": "lookahead_3w"},
        {"candidate": "c1", "block_kind": "prose", "data_binding": "summary_prose"},
        {"candidate": "c99", "block_kind": "table", "data_binding": "wbs_table"},
        {"candidate": "c2", "block_kind": "table", "data_binding": "wbs_table", "reason": "WBS 묶음별 진도를 표로 보고"},
        {"candidate": "C2", "block_kind": "table", "data_binding": "delay_table"},
        {"candidate": "c3", "block_kind": "manual", "data_binding": "manual_input", "reason": "아래 단계지만 따로 보고"},
        {"candidate": "c4", "heading": "에이전트가 지어낸 제목", "block_kind": "table", "data_binding": "risk_matrix"},
    ],
    "not_sections": [{"candidate": "c6", "reason": "부록"}],
}
NOTHING_ANSWER = {"sections": [{"candidate": "c99", "block_kind": "prose", "data_binding": "summary_prose"}]}
EXPECTED_SECTIONS = [["요약", "summary_prose"], ["공정 현황", "wbs_table"], ["세부 공정", "manual_input"],
                     ["지연 현황", "delay_table"], ["향후 계획", "lookahead_3w"]]


def _learning(_cfg: dict) -> Run:
    data = _package({"word/document.xml": _document("".join(_p(h, s) + _p("본문 한 줄입니다.") for h, s in HEADINGS)),
                     "word/styles.xml": STYLES})
    read = _read(data)
    draft = build_outline(read.skeleton, title=read.title, docx=True)
    rule = learner._heuristic_learn(read.skeleton, "harness.docx", None, None, outline=draft)
    _sent, seen, _cut = learner._for_llm(read.skeleton, draft, True)
    picks = learn_outline.picks_of(AGENT_ANSWER["sections"], rule[2], True)
    agreed = learn_outline.agree(draft, picks, learn_outline.removed_of(AGENT_ANSWER["not_sections"]), seen)
    got = learner._merge_llm(AGENT_ANSWER, "harness.docx", True, draft, rule, seen, None, None)
    none = learner._merge_llm(NOTHING_ANSWER, "harness.docx", True, draft, rule, seen, None, None)
    fb = {"rule_id": "H-RPT-01", "bytes": len(data), "candidates": [[f"c{i.order}", i.heading, i.status] for i in draft.items],
          "draft_sections": [s.heading for s in draft.sections], "agent_answer": AGENT_ANSWER,
          "sections": [[s.heading, s.data_binding] for s in got.result[2]], "llm": got.llm, "notes": got.notes,
          "unknown_numbers": agreed.unknown, "bad_bindings": agreed.bad_bindings,
          "agent_rows": [[i.heading, i.status, i.reason] for i in got.outline.items if i.decided_by == "agent"],
          "nothing_matched": {"llm": none.llm, "sections": len(none.result[2]), "notes": none.notes},
          "max_sections": MAX_SECTIONS, "llm_requests": 0}
    held = (fb["sections"] == EXPECTED_SECTIONS and agreed.unknown == 1 and agreed.bad_bindings == ["지연 현황"]
            and [r[0] for r in fb["agent_rows"]] == ["공정 현황", "세부 공정", "기타 사항"]  # 연결 자료를 초안과 달리 정한 줄도(R-40)
            and none.llm == "failed" and [s.heading for s in none.result[2]] == fb["draft_sections"])
    return (f"제목 후보 6개(1단계 5 · 2단계 1)인 {len(data)}바이트 Word → docx_reader · build_outline 실실행, 대본 에이전트 답"
            "(뒤섞인 차례 · 없는 번호 c99 · 같은 번호 c2/C2 · 등록부에 없는 연결 자료 · 지어낸 제목)과 맞는 번호가 없는 답을 "
            "learner._merge_llm 에 넣음(LLM 안 부름)"), fb, held


# ── Word 읽기 한도 ─────────────────────────────────────────────────

NUMBERING = (XML_HEAD + f'<w:numbering {W_NS}><w:abstractNum w:abstractNumId="1"><w:lvl w:ilvl="0">'
             '<w:start w:val="9999"/><w:numFmt w:val="upperRoman"/><w:lvlText w:val="%1."/></w:lvl></w:abstractNum>'
             '<w:num w:numId="3"><w:abstractNumId w:val="1"/></w:num></w:numbering>')  # 로마 꼴 번호가 9,999 부터
NUMBERED = '<w:numPr><w:ilvl w:val="0"/><w:numId w:val="3"/></w:numPr>'
DTD_STYLES = (XML_HEAD + '<!DOCTYPE w:styles [<!ENTITY e "가">]>'  # 한 단계짜리 작은 엔티티 하나 — 불어나지 않는다
              + f'<w:styles {W_NS}><w:style w:type="paragraph" w:styleId="Heading1"><w:name w:val="heading 1&e;"/>'
              + "</w:style></w:styles>")
DECLARED = 64 * 1024 * 1024  # 「풀면 상한을 넘는 꾸러미」가 적어 두는 압축 풀린 크기(상한 30MB 보다 큼 — 실제 내용은 몇 KB)


def _declared(data: bytes, name: str, size: int) -> bytes:
    """꾸러미 목록(중앙 디렉터리)에 적힌 name 의 압축 풀린 크기를 size 로 — 압축 폭탄이 적어 두는 꼴(내용은 몇 KB 그대로)."""
    out, i = bytearray(data), data.find(b"PK\x01\x02")
    while i != -1:
        if out[i + 46:i + 46 + struct.unpack_from("<H", out, i + 28)[0]] == name.encode():
            struct.pack_into("<I", out, i + 24, size)
        i = data.find(b"PK\x01\x02", i + 4)
    return bytes(out)


def _limit_cases() -> list[tuple[str, bytes]]:
    heading = _document(_p("개요", "Heading1"))
    return [
        ("Word 가 아닌 파일", "그냥 글입니다".encode()),
        ("document.xml 없는 zip", _package({"Contents/section0.xml": "<a/>"})),
        ("깨진 document.xml", _package({"word/document.xml": "<w:document><w:body><w:p>"})),
        ("DTD 를 적은 styles.xml", _package({"word/document.xml": heading, "word/styles.xml": DTD_STYLES})),
        ("풀면 상한을 넘는 꾸러미", _declared(_package({"word/document.xml": heading, "word/styles.xml": STYLES}),
                                     "word/document.xml", DECLARED)),
        ("번호 값 9,999 → 10,000", _package({
            "word/document.xml": _document(_p("개요", "Heading1") + _p("항목 하나.", ppr=NUMBERED) + _p("항목 둘.", ppr=NUMBERED)),
            "word/styles.xml": STYLES, "word/numbering.xml": NUMBERING})),
    ]


def _limits(_cfg: dict) -> Run:
    cases = []
    for name, data in _limit_cases():
        try:
            read = _read(data)
            reason, lines = None, [x for x in read.skeleton.splitlines() if not x.startswith("#")]
        except docx_reader.DocxUnreadable as e:
            reason, lines = e.reason, []
        cases.append({"case": name, "bytes": len(data), "reason": reason, "lines": lines})
    got = {c["case"]: c for c in cases}
    fb = {"rule_id": "H-RPT-02", "max_xml_bytes": extract.MAX_XML_BYTES, "declared_bytes": DECLARED,
          "max_label_number": docx_reader.MAX_LABEL_NUMBER, "cases": cases}
    held = (all(got[k]["reason"] == docx_reader.BROKEN for k in ("Word 가 아닌 파일", "document.xml 없는 zip", "깨진 document.xml",
                                                                 "DTD 를 적은 styles.xml"))
            and got["풀면 상한을 넘는 꾸러미"]["reason"] == docx_reader.TOO_BIG
            and got["번호 값 9,999 → 10,000"]["lines"] == ["· MMMMMMMMMCMXCIX. 항목 하나.", "· 10000. 항목 둘."])
    return ("몇 KB 의 꾸러미 여섯(글 파일 · document 없는 zip · 깨진 XML · DTD 를 적은 styles.xml · 압축 풀린 크기를 64MB 로 "
            "적은 꾸러미 · 로마 꼴 번호가 9,999 에서 10,000 으로 넘어가는 문서) → docx_reader.read_docx 실실행"), fb, held


# ── 요약 글의 수 대조 ──────────────────────────────────────────────

FACTS = "계획 진도율: 45.0%\n실적 진도율: 42.5%\n현재 예상 완료일: 2027.03.31 (Plan 대비 3일)\n액티비티: 전체 1200"
NOTE = "\n추가 메모: 3층 타설 완료, 12공구 착수"  # 사용자가 준 수 — 코드 값과 같이 허락
NUMBER_CASES = (  # (사례, 대본 답, 허락 글, 어긴 수)
    ("사실대로", "실적 42.5%로 계획 45.0%에 못 미칩니다.", FACTS, []),
    ("반올림한 수", "약 43% 수준입니다.", FACTS, ["43"]),
    ("지어낸 날짜", "완료일은 2027.04.02 로 예상됩니다.", FACTS, ["2027.04.02"]),
    ("사용자가 준 수", "3층 타설을 마치고 12공구에 착수했습니다.", FACTS + NOTE, []),
)


def _numbers(_cfg: dict) -> Run:
    cases = []
    for name, text, allowed, want in NUMBER_CASES:
        got = numcheck.invented(text, allowed)
        cases.append({"case": name, "text": text, "invented": got, "blocked": bool(got), "expected": want})
    fb = {"rule_id": "H-RPT-03", "facts": FACTS, "cases": cases, "llm_requests": 0}
    held = all(c["invented"] == c["expected"] for c in cases)
    return ("코드가 계산한 사실 글(진도율 · 예상 완료일 · 건수) 과 대본 답 넷(사실대로 · 반올림한 수 · 지어낸 날짜 · 추가 메모에 있는 수)을 "
            "numcheck.invented 에 넣음(LLM · DB 안 씀)"), fb, held


RUNNERS = {"H-RPT-01": _learning, "H-RPT-02": _limits, "H-RPT-03": _numbers}


def run(rule_id: str, cfg: dict[str, Any]) -> Run:
    return RUNNERS[rule_id](cfg)
