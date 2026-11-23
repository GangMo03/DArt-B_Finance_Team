"""공시그널 Streamlit 진입점."""
from __future__ import annotations

import logging
import re
import sys
from pathlib import Path

import streamlit as st
from html import escape

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
for d in (REPO / "src" / "agent", REPO / "src" / "analysis"):
    if str(d) not in sys.path:
        sys.path.insert(0, str(d))

import final_agent as A  # noqa: E402

LOG = logging.getLogger(__name__)
DART_URL = "https://dart.fss.or.kr/dsaf001/main.do?rcpNo={rcept_no}"


STARTERS = (
    ("최근 공시 분석", "삼성전자 최근 공시는 긍정적이야?"),
    ("용어", "자사주가 뭐예요?"),
    ("주가 반응", "공급계약 공시 뒤 주가가 어땠어?"),
    ("기업 + 주가 반응", "현대차 실적 발표 뒤 주가가 어떻게 움직였어?"),
    ("공시 건수", "2025년 전체 공시는 몇 건이야?"),
    ("공시 항목", "한화시스템 2026-04-20 공급계약 금액과 종료일 알려줘"),
)
HERO = """<div class="gs-hero"><div><h1>공시그널</h1>
<p>기업 공시를 찾고, 같은 유형의 공시 뒤 주가가 어떻게 움직였는지 살펴보세요.</p>
<div class="gs-period">코스피 비금융 200개 기업 · 2026년 10월 30일 기준</div></div>
<div class="gs-map"><div>공시와 DART 원문</div><div>시장모형 주가 반응</div><div>앞선 사례와 비교</div></div></div>"""
DISCLAIMER = "과거 사례를 정리한 것이에요 · 미래 수익을 보장하지 않아요 · 투자 권유가 아니에요"

INK, UP, DOWN, NEUTRAL = "#112826", "#a63c2d", "#215ca8", "#84948e"
CSS = (HERE / "workspace.css").read_text(encoding="utf-8")
def tone_of(x) -> str | None:
    """부호 → 색 이름. 0이나 없음은 색을 칠하지 않는다."""
    if x is None:
        return None
    return "up" if x > 0 else "down" if x < 0 else None



def card(label: str, value: str, sub: str = "", tone: str | None = None) -> str:
    color = {"up": UP, "down": DOWN}.get(tone, INK)
    arrow = {"up": "▲ ", "down": "▼ "}.get(tone, "")
    sub_html = f'<div class="sub">{escape(sub)}</div>' if sub else ""
    return (f'<div class="gs-card"><div class="lab">{escape(label)}</div>'
            f'<div class="val" style="color:{color}">{arrow}{escape(value)}</div>{sub_html}</div>')



def cards(*items: str) -> None:
    st.markdown('<div class="gs-grid">' + "".join(items) + "</div>", unsafe_allow_html=True)



def section(label: str, title: str, chips: tuple = ()) -> None:
    """섹션 머리 — 라벨·제목 + 조건을 한 줄 글자로(알약 4개는 세로 자리를 많이 먹어 첫 화면을 밀어냈다)."""
    meta = f'<div class="gs-meta">{" · ".join(escape(c) for c in chips)}</div>' if chips else ""
    st.markdown(f'<div class="gs-label">{escape(label)}</div><h3 class="gs-title">{escape(title)}</h3>{meta}',
                unsafe_allow_html=True)



def color_pct(df, cols):
    """표의 % 열을 부호에 따라 빨강·파랑 글자로."""
    def f(v):
        try:
            return f"color: {UP}" if v > 0 else f"color: {DOWN}" if v < 0 else ""
        except TypeError:
            return ""
    return df.style.map(f, subset=cols)



def histogram(cars: list, *, median: float | None, label: str, key: str):
    """과거 반응 분포. 기존 리포트 화면과 **같은 라이브러리(plotly)** 를 쓴다.

    한 앱에서 차트 라이브러리를 섞으면 축·색·글꼴이 달라져 같은 화면처럼 안 보인다.

    `key`가 **반드시 필요하다.** 채팅은 같은 질문을 두 번 물을 수 있고, 그러면 같은
    인자로 만든 그림이 두 개 생겨 Streamlit이 "같은 자동 ID" 오류로 화면을 멈춘다
    (실측: 2026-11-21 테스트에서 잡혔다). 답변 순서를 키에 넣어 갈라 준다.
    """
    import plotly.graph_objects as go
    pct = [c * 100 for c in cars]
    fig = go.Figure()
    # 같은 구간 폭으로 두 겹 — 0보다 크면 빨강, 작으면 파랑
    lo, hi = min(pct), max(pct)
    bins = dict(start=lo, end=hi, size=(hi - lo) / 40 or 1)
    for sel, color, nm in (([v for v in pct if v > 0], UP, "0보다 큼"), ([v for v in pct if v <= 0], DOWN, "0 이하")):
        fig.add_histogram(x=sel, xbins=bins, marker_color=color, marker_line_width=0, name=nm, opacity=.85,
                          hovertemplate="반응 %{x:.1f}%p<br>%{y}건<extra></extra>")
    fig.update_layout(barmode="overlay")
    fig.add_vline(x=0, line_dash="dot", line_width=1,
                  line_color=NEUTRAL)
    if median is not None:
        fig.add_vline(x=median * 100, line_width=2,
                      annotation_text=f"가운데 값 {median * 100:+.2f}%p", line_color=INK,
                      annotation_position="top right")
    fig.update_layout(height=280, margin=dict(l=10, r=10, t=30, b=10),
                      xaxis_title="시장모형 CAR (%p)",
                      yaxis_title="사례 수", showlegend=False, bargap=0.02)
    st.plotly_chart(fig, width="stretch", key=key,
                    alt=f"{label} 과거 사례 {len(cars)}건의 누적 반응 분포 히스토그램")



def _pc(x, d: int = 2) -> str:
    return "—" if x is None else f"{x * 100:+.{d}f}%p"



def _source_link(receipt: str, source: dict) -> None:
    title = source.get("report_nm") or "공시 원문"
    title = re.sub(r"[\[\]\n|]", " ", str(title))
    date = re.match(r"^20\d{2}-\d{2}-\d{2}", str(source.get("rcept_dt") or ""))
    link_label = title + (f" · {date[0]}" if date else "")
    st.markdown(f"금융감독원 공시 원문 · [{link_label}]({DART_URL.format(rcept_no=receipt)})")



def queue_question(question: str) -> None:
    st.session_state.pending = question



def clear_chat() -> None:
    st.session_state.final_messages = []
    st.session_state.pending = None


def _filings_table(rows: list[dict], slot: int) -> None:
    import pandas as pd

    frame = pd.DataFrame(rows)
    nums = [col for col in frame if col.endswith("(%p)")]
    styled = color_pct(frame, nums) if nums else frame
    st.dataframe(styled, hide_index=True, width="stretch", key=f"filings_{slot}",
                 column_config={"원문": st.column_config.LinkColumn(display_text="DART에서 보기"),
                                **{col: st.column_config.NumberColumn(format="%+.2f") for col in nums}})


def _distribution(result: dict, slot: int, *, detailed: bool) -> None:
    stat = result["stat"]
    section("최종 선별 공시", result["label"],
            (f"접수 {result['dates'][0]} ~ {result['dates'][1]}",
             f"접수일 기준 CAR {result['window']} 거래일"))
    if stat["n"] >= A.MIN_CASES:
        cards(card("CAR 계산 가능", f"{stat['n']:,}건", f"선별 공시 {result['total']:,}건 중"),
              card("가운데 값", _pc(stat["median"]), "방향을 포함한 시장모형 CAR", tone_of(stat["median"])),
              card("보통 반응 크기", _pc(stat["magnitude"]).lstrip("+"), "방향을 빼고 본 가운데 값"),
              card("플러스였던 공시", f"{stat['positive']:.1%}", "CAR가 0보다 큰 비율"))
        histogram(result["cars"], median=stat["median"], label=result["label"], key=f"hist_{slot}")
        st.caption(f"가운데 80%는 {_pc(stat['lo'])} ~ {_pc(stat['hi'])} 사이였어요.")
    else:
        st.info(f"비교 가능한 공시가 {stat['n']}건이에요. {A.MIN_CASES}건부터 분포를 표시합니다.")
    same, nxt = result["paired"]
    if same["n"] >= A.MIN_CASES:
        with st.expander("사건일을 다음 거래일로 바꾸면", expanded=detailed):
            st.caption(f"두 기준에서 모두 CAR가 있는 같은 공시 {same['n']:,}건을 비교했어요.")
            st.dataframe([
                {"사건일 기준": day, "가운데 값 (%p)": round(item["median"] * 100, 2),
                 "플러스 비율 (%)": round(item["positive"] * 100, 1)}
                for day, item in zip(("접수 당일 또는 이후 첫 거래일", "접수일 다음 거래일"), (same, nxt))
            ], hide_index=True, width="stretch", key=f"timing_{slot}")
    with st.expander("최근 사례와 DART 원문", expanded=detailed):
        _filings_table(result["rows"], slot)


def _case_windows(rows: list[dict], slot: int) -> None:
    import plotly.graph_objects as go

    fig = go.Figure()
    for key, label, color in (("same", "접수 당일 기준", "#267560"), ("next", "다음 거래일 기준", "#655a8e")):
        fig.add_bar(name=label, x=[r["window"] for r in rows],
                    y=[r[key] * 100 if r[key] is not None else None for r in rows],
                    marker_color=color, hovertemplate="%{y:+.2f}%p")
    fig.update_layout(barmode="group", height=260, margin=dict(l=10, r=10, t=10, b=10),
                      legend=dict(orientation="h", y=1.17), yaxis_title="시장모형 CAR (%p)")
    st.plotly_chart(fig, width="stretch", key=f"windows_{slot}",
                    alt="선택한 공시의 사건일 기준과 거래일 구간별 CAR")
    st.caption("공시 목록 첫 건의 CAR예요. 같은 공시를 두 사건일 기준에서 관측했습니다.")


def _parsed_case(case: dict, slot: int, *, detailed: bool, selected: bool) -> None:
    section("공시에서 확인한 항목", case["title"], tuple(x for x in (case["date"], case["group"], case["stage"]) if x))
    _source_link(case["receipt"], {"report_nm": case["title"], "rcept_dt": case["date"]})
    if case["label_review"]:
        st.caption("이 공시는 유형 분류를 다시 확인할 대상으로 표시돼 있어요.")
    rows = case["rows"] if selected or detailed else (case["core"] or case["rows"])[:6]
    if rows:
        st.dataframe([{k: row[k] for k in ("항목", "값", "범위")} for row in rows],
                     hide_index=True, width="stretch", key=f"parsed_{slot}")
    else:
        st.caption("이 접수번호의 파싱값을 확인할 수 없어요.")
    excerpts = [row for row in rows if not row["unit"] and len(row["값"]) > 80]
    if excerpts:
        with st.expander("공시 설명 펼쳐 보기", expanded=selected or detailed):
            for row in excerpts:
                st.text(" · ".join(filter(None, (row["항목"], row["범위"]))))
                st.markdown(f'<div class="gs-excerpt">{escape(row["값"])}</div>', unsafe_allow_html=True)
    if case["termination"]:
        st.caption("계약 해지 공시입니다. 표시된 해지금액은 신규 계약금액과 구분해 주세요.")
    if case["contract"]:
        with st.expander("공급계약 보조 지표", expanded=detailed):
            st.dataframe(case["contract"], hide_index=True, width="stretch", key=f"contract_{slot}")
    if case["rows"]:
        with st.expander("항목별 원문 위치", expanded=detailed):
            evidence = []
            for row in case["rows"]:
                src = row["evidence"]
                location = " · ".join(f"{name} {src[key]}" for key, name in (("table", "표"), ("row", "행"), ("column", "열"))
                                      if src.get(key) not in (None, ""))
                evidence.append({"항목": row["항목"], "값": row["값"], "범위": row["범위"], "원문 위치": location,
                                 "근거 키": src.get("field_key", "")})
            st.dataframe(evidence, hide_index=True, width="stretch", key=f"parsed_sources_{slot}")


def _contract_comparison(result: dict, slot: int) -> None:
    import plotly.express as px

    section("공급계약과 주가 반응", "매출 대비 계약 규모별 비교",
            (f"CAR {result['window']} 거래일", f"조회 범위 내 선별 공시 {result['base_count']:,}건"))
    table = result["table"]
    fig = px.bar(table, x="매출 대비 비율 구간", y="CAR 크기 가운데 값 (%p)",
                 color_discrete_sequence=["#267560"], text_auto=True)
    fig.update_layout(height=230, margin=dict(l=10, r=10, t=18, b=10))
    st.plotly_chart(fig, width="stretch", key=f"contract_comparison_{slot}")
    st.dataframe(table, hide_index=True, width="stretch", key=f"contract_stats_{slot}")


def render(a, slot: int, *, detailed: bool) -> None:
    stats = a.stats or {}
    if stats.get("term"):
        st.subheader(stats["term"], anchor=False)
    if a.summary:
        st.markdown(f'<div class="gs-summary">{escape(a.summary)}</div>', unsafe_allow_html=True)
    elif a.kind == "거절":
        st.info(a.text)
    else:
        st.write(a.text)
    if a.note and not stats.get("setup_required"):
        st.caption(a.note)
    if stats.get("setup_required"):
        st.code(A.COMMAND, language="bash")
    if stats.get("table"):
        st.dataframe(stats["table"], hide_index=True, width="stretch", key=f"counts_{slot}")
    result = stats.get("final_result")
    if result and result["kind"] == "distribution":
        _distribution(result, slot, detailed=detailed)
    elif result and result["kind"] == "contract_comparison":
        _contract_comparison(result, slot)
    elif result and result["kind"] == "parsed":
        _parsed_case(result["case"], slot, detailed=detailed, selected=True)
        if reaction := result["reaction"]:
            with st.expander("같은 공시의 시장 반응", expanded=detailed):
                section("주가 반응", f"시장모형 CAR {reaction['window']} 거래일")
                cards(*(card(label, _pc(reaction[mode]) if reaction[mode] is not None else "자료 없음")
                        for label, mode in (("접수 당일 기준", "same"), ("다음 거래일 기준", "next"))))
                st.caption(A.METHOD_NOTE)
    elif result:
        labels = (f"시장모형 CAR {result['window']} 거래일",) if "window" in result else ()
        section("공시 조회", result["label"], labels)
        if parsed := stats.get("parsed_case"):
            _parsed_case(parsed, slot, detailed=detailed, selected=False)
        if result.get("focus"):
            if (source := result.get("focus_source")) and not stats.get("parsed_case"):
                _source_link(source["rcept_no"], source)
            _case_windows(result["focus"], slot)
        _filings_table(result["rows"], slot)
        if labels:
            st.caption("CAR는 최종 엑셀의 선별 공시에서만 표시해요. 빈칸은 해당 표본 또는 거래일 구간에서 값이 없다는 뜻이에요.")
    else:
        for source in a.evidence:
            _source_link(source["rcept_no"], source)
    if stats.get("glossary_examples"):
        with st.expander("용어집 예시로 이해하기", expanded=detailed):
            for term, example in stats["glossary_examples"]:
                st.caption(term)
                st.markdown(example)


def run() -> None:
    st.markdown(f"<style>{CSS}</style>", unsafe_allow_html=True)
    # 브라우저 자동 번역 막기 — Streamlit 페이지는 lang="en"이라 Chrome이 한국어를 '번역'해 문장을 망가뜨렸다
    # (2026-11-22 실사용: "앞일은 말하지 않아요" → "앞일은 보호합니다"). 페이지 html에 lang=ko·translate=no를 단다.
    st.html("<script>const d=document.documentElement;d.lang='ko';d.setAttribute('translate','no');"
            "d.classList.add('notranslate');</script>", unsafe_allow_javascript=True)
    messages = st.session_state.setdefault("final_messages", [])
    st.session_state.setdefault("pending", None)
    with st.sidebar:
        detailed = st.segmented_control("답변 보기", ["간단히", "자세히"], default="간단히", key="answer_detail",
                                        help="자세히: 표·원문 목록을 펼치고 연구용 상세도 보여 줘요. 숫자는 같아요.") == "자세히"
    with (st.bottom if hasattr(st, "bottom") else st.container()):
        # 고지를 입력창 **위**에 둔다 — 아래에 두면 Streamlit이 입력창을 세로로 크게 늘렸다(2026-11-22 실측)
        st.markdown(f'<div class="gs-foot">{DISCLAIMER}</div>', unsafe_allow_html=True)
        typed = st.chat_input("기업 이름과 궁금한 공시 내용을 물어보세요")

    prompt = typed or st.session_state.pending
    st.session_state.pending = None
    if prompt or messages:
        st.markdown('<h1 class="gs-brand">공시그널</h1>', unsafe_allow_html=True)
    else:
        st.markdown(HERO, unsafe_allow_html=True)
    if prompt:
        last = messages[-1] if messages else {}
        last_answer = last.get("answer")
        last_stats = (last_answer.stats or {}) if last_answer else {}
        previous = last_stats.get("corp_name")
        target = re.match(r"^(?:그럼\s+|그러면\s+)?(?:그|이)\s*(?:회사|기업)(?:의|는|은|이|가)?\s*(.+)$", prompt)
        if not target:
            target = re.fullmatch(r"(?:그럼|그러면)\s+((?:재무 상태|재무비율|유동비율|부채비율|최근 공시).*)", prompt)
        query = f"{previous} {target[1]}" if previous and target else prompt
        context = previous if query != prompt else None
        ref = re.match(r"^(?:그럼\s+|그러면\s+)?(?:그|이)\s*(?:공시|건)(?:에서|의|는|은|에)?\s*(.+)$", prompt)
        sources = last_answer.evidence if last_answer else []
        if len(sources) == 1:
            source = sources[0]
            receipt = source["rcept_no"]
            title = source.get("report_nm") or ""
            contract_end = re.fullmatch(r"(?:(?:그럼|그러면)\s+)?(?:언제|며칠에)\s*끝(?:나|나요|났어)\s*[?？.!]?", prompt)
            if "계약" in title and contract_end:
                query = f"{receipt} 계약 종료일 알려줘"
            elif ref:
                tail = f"건 {ref[1]}" if "계약" in title else ref[1]
                query = f"{receipt} {tail}"
            if ref or ("계약" in title and contract_end):
                context = title or receipt
        messages.append({"role": "user", "content": prompt})
        with st.spinner("관련 공시와 분석 결과를 확인하고 있어요."):
            try:
                answer = A.answer(query)
            except Exception:
                LOG.exception("공시 에이전트 답변 실패")
                answer = None
        messages.append({"role": "assistant", "answer": answer, "context": context})

    with st.sidebar:
        if messages:
            st.button("새 대화", width="stretch", on_click=clear_chat)
        with st.expander("데이터 범위"):
            st.markdown("- **2026년 10월 30일**까지 접수된 공시\n"
                        "- 코스피 시총 상위 **200개** 기업\n"
                        "- 주가 반응은 최종 엑셀 선별 공시 기준\n"
                        f"- [11개 유형 공시 파싱 자료]({A.parsed_source.REPOSITORY})\n"
                        f"- [최종자료들 Google Drive]({A.FOLDER_URL})")

    if not messages:
        st.subheader("질문으로 시작하기", anchor=False)
        error = A.readiness()
        if error:
            st.info(f"{error} 터미널에서 `{A.COMMAND}`를 실행해 주세요.")
        for column, pair in zip(st.columns(3), (STARTERS[::3], STARTERS[1::3], STARTERS[2::3])):
            for label, question in pair:
                column.button(question, width="stretch", help=label, key=f"start_{label}",
                              on_click=queue_question, args=(question,))

    for slot, message in enumerate(messages):
        with st.chat_message(message["role"]):
            if message["role"] == "user":
                st.write(message["content"])
            elif message["answer"] is None:
                st.error("지금은 답변을 불러오기 어려워요. 질문을 조금 바꿔 보거나 잠시 후 다시 시도해 주세요.")
            else:
                if message["context"]:
                    st.caption(f"{message['context']} 기준으로 확인했어요.")
                render(message["answer"], slot, detailed=detailed)


# 명시적 페이지 등록으로 이전 체크아웃에 남은 pages/도 메뉴에 추가되지 않는다.
st.set_page_config(page_title="공시그널", page_icon="📡", layout="wide")
st.navigation([st.Page(run, title="공시그널", default=True)], position="hidden").run()
