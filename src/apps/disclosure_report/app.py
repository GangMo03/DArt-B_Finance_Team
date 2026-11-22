# -*- coding: utf-8 -*-
"""공시그널 — 200개 기업 공시의 과거 주가 반응·재무비율·공시 원문을 묻고 답하는 채팅 화면.

이 화면이 답하는 질문
  - 금융을 모르는 사람이 "이 공시 뒤 주가가 과거에 어땠나"를 **기준(분모·위치)과 함께** 읽을 수 있는가?
  - 숫자가 어디서 왔는지(DART 원문) 바로 갈 수 있는가?

**이 화면은 계산하지 않는다.** 숫자는 전부 `src/agent/agent200.py`가 돌려준 것을 배치만 한다(철칙 2).
2026-11-22: 50개 기업 리포트 화면(옛 `app.py`)을 지우고 이 화면을 앱의 유일한 진입점으로 올렸다
(점검 문서 `docs/에이전트-보완점검-20261122.md`). 띄우기: `streamlit run src/apps/disclosure_report/app.py`
"""
from __future__ import annotations

import logging
import re
import sys
from pathlib import Path

import streamlit as st
from html import escape

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
st.set_page_config(page_title="공시그널", page_icon="📡", layout="centered")
for d in (REPO / "src" / "agent", REPO / "src" / "analysis"):
    if str(d) not in sys.path:
        sys.path.insert(0, str(d))

import agent200 as A  # noqa: E402

LOG = logging.getLogger(__name__)
DART_URL = "https://dart.fss.or.kr/dsaf001/main.do?rcpNo={rcept_no}"

# 첫 화면 예시 — 버튼 글자가 곧 실제 질문이다(무엇을 물을 수 있는지 문장째 보여 준다)
STARTERS = (
    ("용어", "자사주가 뭐예요?"),
    ("주가 반응", "유상증자 공시가 나오면 주가가 어땠어?"),
    ("기업 + 주가 반응", "현대차 실적 발표 뒤 주가가 어떻게 움직였어?"),
    ("재무 상태", "아시아나항공 재무 상태 어때?"),
    ("공시 내용", "한화시스템 2026-04-20 공급계약 공시의 계약 내용 알려줘"),
    ("공시 금액", "한국카본 계약금액 알려줘"),
)
TAGLINE = ("공시가 나왔을 때, **과거 비슷한 공시 뒤 주가가 어땠는지**를 근거 공시와 함께 보여 드려요. "
           "앞으로 오를지 내릴지는 말하지 않아요.")
DISCLAIMER = "과거 사례를 정리한 것이에요 · 미래 수익을 보장하지 않아요 · 투자 권유가 아니에요"
REACTION_NOTE = (
    "코스피는 코스피 시장의 주가 흐름을 보여주는 지수예요. "
    "예를 들어 주가가 1% 내리고 코스피가 2% 내리면, 코스피 대비 움직임은 +1%예요. "
    "이 화면의 추정치는 같은 시기에 나온 다른 공시의 영향도 통계 모형으로 조정한 값이에요. "
    "가운데 값은 사례를 작은 값부터 줄 세웠을 때 중간에 있는 값이에요."
)
RATIO_HELP = {
    "영업이익률": "매출 100원당 본업에서 남긴 이익이나 손실",
    "매출성장률": "비교 기간에 비해 매출이 얼마나 늘거나 줄었는지",
    "부채/총자산": "자산 100원당 부채가 몇 원인지",
    "유동비율": "곧 갚아야 할 부채 100원당 단기에 쓸 수 있는 자산이 몇 원인지",
    "영업현금흐름/총자산": "자산 100원당 본업에서 들어오고 나간 현금의 차이",
    "현금성자산/총자산": "자산 100원당 현금과 현금으로 쉽게 바꿀 수 있는 자산",
}

# ── 디자인 토큰 — docs/design/gongsignal-ui/tokens.css (민주, PR #63 · v3) ─────────────
# 예외 하나: 상승 빨강·하락 파랑. 토큰 문서는 "빨강·파랑을 쓰지 않는다"지만 2026-11-22 사용자 피드백
# (숫자 대비가 없어 일일이 읽어야 한다)으로 경모가 결정했다. 색만으로 말하지 않게 ▲▼ 기호를 같이 붙인다.
INK, SLATE, LINE, LIME = "#0B1020", "#4A5163", "#E8E8E4", "#8BCB28"
UP, DOWN, NEUTRAL = "#D93025", "#1A73E8", "#9A9A96"      # 흰 배경 대비 4.6:1 · 4.5:1 (글자로 써도 된다)

CSS = f"""
<style>
html, body, .stApp, .stMarkdown, button, input, textarea {{
  font-family: "Pretendard", "Pretendard Variable", "Noto Sans KR", -apple-system, BlinkMacSystemFont,
               "Apple SD Gothic Neo", "Malgun Gothic", sans-serif; }}
.stApp {{ background:
  radial-gradient(38% 200px at 12% 0, rgba(139,203,40,.30), transparent 70%),
  radial-gradient(34% 190px at 55% 0, rgba(92,120,255,.20), transparent 70%),
  radial-gradient(30% 170px at 92% 0, rgba(86,214,200,.22), transparent 70%), #FFFFFF;
  background-repeat: no-repeat; color: {INK}; }}
.gs-label {{ font-size: 12px; font-weight: 700; letter-spacing: .02em; color: #4B7110; margin: 12px 0 0; }}
.gs-title, .stMarkdown h3.gs-title {{ padding: 0; font-size: 19px; font-weight: 900; color: {INK}; margin: 0 0 2px; }}
.gs-meta {{ font-size: 11.5px; color: {SLATE}; margin: 0 0 6px; }}
.gs-excerpt {{ white-space: pre-wrap; overflow-wrap: anywhere; line-height: 1.6; margin-bottom: .5rem; }}
.gs-summary {{ white-space: pre-line; font-size: 15.5px; line-height: 1.55; color: {INK}; border-left: 3px solid {LIME};
  padding: 0 0 0 12px; margin: 0 0 4px; }}
.gs-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(min(132px, 100%), 1fr)); gap: 8px; margin: 4px 0 6px; }}
.gs-card {{ background: #FFFFFF; border: 1px solid {LINE}; border-radius: 13px;
  box-shadow: 0 6px 18px rgba(11,16,32,.06); padding: 8px 12px; }}
.gs-card .lab {{ font-size: 12px; color: {SLATE}; }}
.gs-card .val {{ overflow-wrap: anywhere; font-size: clamp(18px, 3vw, 24px); font-weight: 900; line-height: 1.2; }}
.gs-card .sub {{ font-size: 11px; color: {SLATE}; }}
.gs-bar {{ position: relative; height: 6px; margin: 8px 0 2px; border-radius: 3px;
  background: linear-gradient(90deg, #EDEDEA 0 75%, #F6D9D6 75% 100%); }}
.gs-bar span {{ position: absolute; top: -3px; width: 10px; height: 12px; border-radius: 3px; background: {INK}; }}
.gs-bar-lab {{ display: flex; justify-content: space-between; font-size: 10px; color: {SLATE}; }}
.gs-term {{ font-size: 13px; color: {SLATE}; background: #F7F8F4; border-radius: 10px; padding: 8px 12px; margin: 6px 0 2px; }}
.gs-term b {{ color: {INK}; }}
.gs-foot {{ font-size: 11.5px; color: {SLATE}; text-align: center; margin: 2px 0 0; }}
/* 후속 질문 버튼 글자가 '…'로 잘리지 않게 줄바꿈 허용 */
.stButton button p {{ white-space: normal !important; overflow: visible !important; text-overflow: clip !important; }}
[data-testid="stMainBlockContainer"] {{ padding-top: 4rem; }}
@media (max-width: 580px) {{
  [data-testid="stMainBlockContainer"] {{ padding-top: 3.5rem; }}
  .gs-card {{ padding: 7px 10px; }}
}}
</style>
"""


def tone_of(x) -> str | None:
    """부호 → 색 이름. 0이나 없음은 색을 칠하지 않는다."""
    if x is None:
        return None
    return "up" if x > 0 else "down" if x < 0 else None


def card(label: str, value: str, sub: str = "", tone: str | None = None, bar: float | None = None) -> str:
    """카드 하나. `bar`(0~100)를 주면 아래에 '비교 기업 중 위치' 막대를 그린다 — 왼쪽 낮음, 오른쪽 위험 신호 큼."""
    color = {"up": UP, "down": DOWN}.get(tone, INK)
    arrow = {"up": "▲ ", "down": "▼ "}.get(tone, "")
    sub_html = f'<div class="sub">{escape(sub)}</div>' if sub else ""
    bar_html = ""
    if bar is not None:
        b = max(0.0, min(100.0, float(bar)))
        bar_html = (f'<div class="gs-bar" title="위험 신호 백분위 {b:.0f}"><span style="left:calc({b:.1f}% - 5px)"></span></div>'
                    '<div class="gs-bar-lab"><span>위험 신호 작음</span><span>큼</span></div>')
    return (f'<div class="gs-card"><div class="lab">{escape(label)}</div>'
            f'<div class="val" style="color:{color}">{arrow}{escape(value)}</div>{sub_html}{bar_html}</div>')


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


# ── 데이터·에이전트 (캐시) ──────────────────────────────────────────────────
def ask(question: str) -> dict:
    """질문을 실행해 화면에 필요한 값과 근거를 가져온다."""
    r = A.answer(question)
    s = r.stats or {}
    cat = s.get("category")
    receipts = set(r.citations())
    return {
        "route": r.kind,
        "refused": r.kind == "거절",
        "summary": r.summary,
        "firm_cases": s.get("firm_cases") or [], "firm_summary": s.get("firm_summary") or {},
        "cell_rows": s.get("cell_rows") or [],
        "plain_explanation": s.get("plain_explanation"),
        "interpreted_question": s.get("interpreted_question"),
        "firm_reactions": s.get("firm_reactions") or [], "order": s.get("order"),
        "table": s.get("table") or [], "table_title": s.get("table_title") or "",
        "glossary_examples": s.get("glossary_examples") or [],
        "event_case": s.get("event_case"), "adjusted_pp": s.get("adjusted_pp"),
        "term": s.get("term"), "period_label": s.get("period_label"), "case_dates": s.get("case_dates"),
        "firm_dates": s.get("firm_dates"), "effect_period": s.get("effect_period"),
        "has_significant": s.get("has_significant"), "earnings_review": s.get("earnings_review"),
        "text": r.text, "note": r.note,
        "stats_block": r.stats_block,
        "basis_block": r.basis_block,
        "category": cat,
        "n_calc": s.get("n_calc"), "median_car": s.get("median_car"),
        "pos_ratio": s.get("pos_ratio"), "p10": s.get("p10"), "p90": s.get("p90"),
        "corp_name": s.get("corp_name"),
        "representative": s.get("representative") or [],
        "checks": _checks(cat),
        "cars": s.get("cars") or [],
        "ratios": s.get("ratios") or {}, "ratio_year": s.get("ratio_year"),
        "ratio_period": s.get("ratio_period") or "", "ratio_rows": s.get("ratio_rows") or [],
        "selected_ratio": s.get("selected_ratio"), "followups": s.get("followups") or [],
        "ratio_pct": s.get("ratio_pct") or {}, "ratio_n": s.get("ratio_n"),
        "ratio_annualized": s.get("ratio_annualized"),
        "plain_label": s.get("plain_label") or cat, "term_note": s.get("term_note"),
        "values": r.values, "fields": r.fields, "excerpts": s.get("excerpts") or [],
        "sources": {e["rcept_no"]: e for e in r.evidence
                    if str(e.get("rcept_no")) in receipts},
    }


def _checks(category: str | None) -> list:
    try:
        import checklists as CL
        return list(CL.checklist(category)) if category else []
    except Exception:                                    # noqa: BLE001
        return []



# ── 그림 ────────────────────────────────────────────────────────────────────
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
                          hovertemplate="반응 %{x:.1f}%<br>%{y}건<extra></extra>")
    fig.update_layout(barmode="overlay")
    fig.add_vline(x=0, line_dash="dot", line_width=1,
                  line_color=NEUTRAL)
    if median is not None:
        fig.add_vline(x=median * 100, line_width=2,
                      annotation_text=f"가운데 값 {median * 100:+.2f}%", line_color=INK,
                      annotation_position="top right")
    fig.update_layout(height=280, margin=dict(l=10, r=10, t=30, b=10),
                      xaxis_title="코스피 대비 주가 반응 (%)",
                      yaxis_title="사례 수", showlegend=False, bargap=0.02)
    st.plotly_chart(fig, width="stretch", key=key,
                    alt=f"{label} 과거 사례 {len(cars)}건의 누적 반응 분포 히스토그램")


def pattern_chart(cases: list, fs: dict, *, name: str, key: str):
    """공시별 추정치와 가운데 값을 같은 축에 표시한다."""
    import plotly.graph_objects as go
    rows = [c for c in cases if c["car"] is not None]
    ys = [c["car"] * 100 for c in rows]
    few = fs["n"] < A.MIN_CASES          # 30건 미만이면 색으로 방향을 말하지 않는다(카드와 같은 규칙)
    fig = go.Figure(go.Scatter(x=ys, y=[0] * len(ys), mode="markers",
                               marker=dict(size=11, color=[NEUTRAL if few else UP if v > 0 else DOWN for v in ys],
                                           opacity=.85,
                                           line=dict(width=1, color="#FFFFFF")),
                               customdata=[[c["filing_date"] or c["event_date"], c["title"]] for c in rows],
                               hovertemplate="%{customdata[0]}<br>%{customdata[1]}<br>%{x:+.2f}%<extra></extra>"))
    fig.add_vline(x=0, line_width=1, line_dash="dot", line_color=NEUTRAL)
    fig.add_vline(x=fs["median"] * 100, line_width=3, line_color=INK)
    fig.update_layout(height=152, margin=dict(l=10, r=10, t=10, b=10), showlegend=False,
                      xaxis=dict(title="코스피 대비 주가 반응 (%)", zeroline=False),
                      yaxis=dict(visible=False, fixedrange=True, range=[-0.5, 0.5]), plot_bgcolor="#FFFFFF")
    st.plotly_chart(fig, width="stretch", key=key,
                    alt=f"{name} 과거 공시 {len(rows)}건의 코스피 대비 반응. 가운데 값 {fs['median'] * 100:+.2f}%.")


def _pc(x, d: int = 2) -> str:
    return "—" if x is None else f"{x * 100:+.{d}f}%"


def next_questions(a: dict) -> list:
    """후속 질문 3개(설계 02 화면). 버튼 글자 = 실제 질문(사이드바와 같은 말투). 숫자를 만들지 않는다."""
    if a["followups"]:
        return a["followups"]
    if a["term"] == "공시":
        return ["잠정실적이 뭐예요?", "정정공시가 뭐예요?"]
    if a["term"]:
        return ["공시가 뭐예요?"]
    corp, cat, label = a["corp_name"], a["category"], a.get("plain_label") or a["category"]
    out = []
    if corp:
        if a["route"] == "되묻기":
            return [f"{corp} 최근 공시 알려줘", f"{corp} 재무 상태 어때?"]
        if a["route"] != "재무위험":
            out.append(f"{corp} 재무 상태 어때?")
        if cat != "잠정실적":
            out.append(f"{corp} 실적 발표 나오면 주가 어땠어?")
        if not str(cat).startswith("자기주식"):
            out.append(f"{corp} 자사주 사들이면 주가 어땠어?")
        if cat:
            out.append(f"{label} 공시 200개 기업 전체는 어땠어?")
    elif cat:
        out += [f"현대차 {label} 공시 나오면 주가 어땠어?", f"삼성전자 {label} 공시 나오면 주가 어땠어?",
                "공급계약 공시 나오면 주가 어땠어?" if cat != "공급계약 체결" else "자사주 사들이면 주가 어땠어?"]
    return list(dict.fromkeys(out))[:3]


def _source_link(receipt: str, source: dict) -> None:
    title = source.get("report_nm") or "공시 원문"
    title = re.sub(r"[\[\]\n|]", " ", str(title))
    date = re.match(r"^20\d{2}-\d{2}-\d{2}", str(source.get("rcept_dt") or ""))
    link_label = title + (f" · {date[0]}" if date else "")
    st.markdown(f"금융감독원 공시 원문 · [{link_label}]({DART_URL.format(rcept_no=receipt)})")


def queue_question(question: str) -> None:
    st.session_state.pending = question


def clear_chat() -> None:
    st.session_state.messages = []
    st.session_state.pending = None


def show_followups(questions: list[str], slot: int) -> None:
    for i, q in enumerate(questions):
        st.button(q, key=f"next_{slot}_{i}", width="stretch", on_click=queue_question, args=(q,))


def render(a: dict, slot: int, *, detailed: bool) -> None:
    """근거 숫자와 질문 범위를 먼저 배치하고, 설명과 연구용 자료는 펼쳐 볼 수 있게 한다."""
    import pandas as pd

    is_reaction = a["route"] in ("이벤트반응", "거절") and bool(a["category"])
    if a["refused"]:
        text = ("투자 판단·주가 예측은 답변하지 않습니다. 아래에서 과거 사례를 볼 수 있어요."
                if is_reaction else a["text"])
        st.info(text, icon=":material/info:")
    if a.get("interpreted_question"):
        st.caption(f"이렇게 이해했어요 · {a['interpreted_question']}")
    if a["term"]:
        st.subheader(a["term"], anchor=False)
    if a["summary"]:
        st.markdown(f'<div class="gs-summary">{escape(a["summary"])}</div>', unsafe_allow_html=True)
    elif not a["refused"] and a["text"]:
        st.write(a["text"])
    if a["event_case"] and a["adjusted_pp"]:
        st.caption(f"같은 시기의 다른 공시를 감안한 추정치는 {a['adjusted_pp']}예요.")
    if a["note"]:
        st.caption(a["note"])

    # 기업의 공시별 주가 반응 (agent200._firm_reactions) — 최근 순 / 많이 오른·내린 순
    if a.get("firm_reactions"):
        fr = a["firm_reactions"]
        order_word = {"최근순": "최근 순", "반응큰순": "크게 움직인 순", "상승큰순": "많이 오른 순",
                      "하락큰순": "많이 내린 순"}.get(a.get("order"), "")
        section("공시별 주가 반응", f"{a['corp_name']} 공시 {len(fr)}건",
                ("공시 당일~다음 날", "코스피 대비", order_word))
        if len(fr) == 1:
            c = fr[0]
            cards(card("공시", c["event_date"], c["title"]),
                  card("코스피 대비 반응", _pc(c["car_shown"]),
                       "같은 날 다른 공시 영향 포함" if c["mixed"] else "같은 날 다른 공시 영향 뺌",
                       tone_of(c["car_shown"])))
        fdf = pd.DataFrame([{"공시일": c["event_date"], "공시": c["title"],
                             "주가 반응(%)": None if c["car_shown"] is None else round(c["car_shown"] * 100, 2),
                             "같은 날 다른 공시": ("있음 · 섞인 값" if c["mixed"] else "있음 · 영향 뺀 값" if c.get("overlap") else ""),
                             "원문": c["url"]} for c in fr])
        st.dataframe(color_pct(fdf, ["주가 반응(%)"]), hide_index=True, width="stretch", key=f"firm_react_{slot}",
                     column_config={"원문": st.column_config.LinkColumn("원문", display_text="DART에서 보기"),
                                    "주가 반응(%)": st.column_config.NumberColumn(
                                        format="%+.2f", help="공시 당일과 다음 날 이틀 동안 코스피 대비")},
                     alt=f"{a['corp_name']} 공시별 주가 반응 표")
        st.caption("같은 날 공시가 여러 건이면 한 줄씩 따로 보여요. 그날 주가는 하나라서, 공시별 값은 다른 공시 영향을 "
                   "통계로 뺀 추정치예요. 크게 움직였다고 그 공시가 원인이라는 뜻은 아니에요.")

    # 공시 건수 (agent200._count_answer)
    if a.get("table"):
        st.markdown(f"##### {a['table_title']}")
        st.dataframe(a["table"], hide_index=True, width="stretch", key=f"table_{slot}", alt=a["table_title"])
    if a.get("term_note") and not a["term"]:
        # 용어집(기열 검토 확정) 첫 문단 — 이 공시가 무엇인지 한 줄로 먼저 알려 준다
        word, meaning = a["term_note"]
        st.markdown(f'<div class="gs-term"><b>{escape(word)}</b> · {escape(meaning)}</div>',
                    unsafe_allow_html=True)
    if a["glossary_examples"]:
        with st.expander("용어집 예시로 이해하기", expanded=detailed):
            for term, example in a["glossary_examples"]:
                if len(a["glossary_examples"]) > 1:
                    st.caption(term)
                st.markdown(example)

    src = a["sources"]
    if a["excerpts"]:
        for excerpt in a["excerpts"]:
            if excerpt["section"] not in ("", "(문서 시작)"):
                st.text(excerpt["section"])
            st.markdown(f'<div class="gs-excerpt">{escape(excerpt["text"])}</div>', unsafe_allow_html=True)
            rn = excerpt["rcept_no"]
            if rn in src:
                _source_link(rn, src[rn])
    elif src and (a["event_case"] or a["route"] in ("사실조회", "재무위험", "확인불가", "되묻기")):
        first = next(iter(src))
        if a["route"] == "재무위험":
            first = next(reversed(src))
        if a["route"] in ("확인불가", "되묻기"):
            for rn, entry in src.items():
                _source_link(rn, entry)
        else:
            _source_link(first, src[first])
    if not src and a["route"] == "확인불가" and a["followups"] == []:
        st.markdown("[금융감독원에서 공시 직접 검색하기](https://dart.fss.or.kr/)")
    if a["plain_explanation"] and a["plain_explanation"] != a["summary"]:
        st.markdown("**쉽게 읽는 법**")
        st.markdown(f'<div class="gs-excerpt">{escape(a["plain_explanation"])}</div>', unsafe_allow_html=True)

    if is_reaction and a["n_calc"]:
        fs, cases, name = a["firm_summary"], a["firm_cases"], a["corp_name"]
        st.caption("공시일이 거래일이면 그날부터, 휴장일이면 다음 거래일부터 이틀을 봤어요. "
                   "코스피 흐름과 같은 시기의 다른 공시를 감안한 추정치예요. "
                   "주가가 내려도 코스피보다 덜 내리면 비교값은 플러스일 수 있어요.")
        if a["earnings_review"]:
            st.caption("일부 실적 공시는 원문을 대조하고 있어 영업이익 증감별 평균은 보류했어요.")
        if fs.get("n"):
            section("질문한 기업", f"{name}의 과거 사례",
                    tuple(filter(None, (a["firm_dates"], "공시 접수일 기준", a["period_label"]))))
            few = fs["n"] < A.MIN_CASES       # 설계서: 표본 부족은 문구가 아니라 화면 구조로 막는다(색·화살표 없음)
            cards(card("코스피보다 더 오른 사례", f"{fs['n']}건 중 {fs['up']}건",
                       f"{A.MIN_CASES}건 미만 — 참고용" if few else ""),
                  card("사례의 가운데 값", _pc(fs["median"]), "코스피 대비 · 다른 공시 영향을 감안한 값",
                       None if few else tone_of(fs["median"])))
            if fs["n"] > 1:
                st.caption("점 하나는 공시 한 건이에요. 점선은 0%, 굵은 선은 사례의 가운데 값이에요.")
                pattern_chart(cases, fs, name=name, key=f"pattern_{slot}")
            has_earn = any(c.get("earn_short") for c in cases)
            df = pd.DataFrame([{"접수일": c.get("filing_date") or None, "반응 기준 거래일": c["event_date"],
                                "공시": c["title"],
                                **({"영업이익 (전년 동기 대비)": c.get("earn_short") or None} if has_earn else {}),
                                "코스피 대비 (%)": None if c["car"] is None else round(c["car"] * 100, 2),
                                "다른 공시 감안 전 (%)": None if c["car_obs"] is None else round(c["car_obs"] * 100, 2),
                                "원문": c["url"]} for c in cases])
            with st.expander("기업 사례와 DART 원문", expanded=detailed, icon=":material/table_rows:"):
                st.dataframe(color_pct(df, ["코스피 대비 (%)", "다른 공시 감안 전 (%)"]), hide_index=True,
                             width="stretch", key=f"firm_tbl_{slot}", height=min(360, 35 * (len(df) + 1) + 3),
                             column_config={"원문": st.column_config.LinkColumn(display_text="DART에서 보기"),
                                            "코스피 대비 (%)": st.column_config.NumberColumn(format="%+.2f"),
                                            "다른 공시 감안 전 (%)": st.column_config.NumberColumn(format="%+.2f")})
                if any(c.get("earn_filled") for c in cases):
                    st.caption("일부 영업이익 증감은 1년 전 공시 금액과 비교했어요.")

        section("전체 표본", "200개 기업 전체와 비교" if fs.get("n") else f"'{a['plain_label']}' 공시의 과거 반응",
                tuple(filter(None, (a["case_dates"], "접수일 기준", a["period_label"]))))
        up, median = a["pos_ratio"], a["median_car"]
        if a["n_calc"] >= A.MIN_CASES:
            # 기업 질문이어도 전체 표본을 큰 카드로 — 사례가 많은(믿을 만한) 쪽이 작게 보이던 문제
            cards(card("비교한 과거 사례", f"{a['n_calc']:,}건", "200개 기업"),
                  card("코스피보다 더 오른 사례", f"{up:.0%}", f"10건 중 {round(up * 10)}건꼴"),
                  card("사례의 가운데 값", _pc(median), "코스피 대비 · 다른 공시 영향을 감안한 값", tone_of(median)))
            st.caption(f"사례 10건 중 8건이 코스피 대비 {_pc(a['p10'])}에서 {_pc(a['p90'])} 사이였어요. "
                       "막대가 높을수록 그 구간에 들어간 과거 공시가 많아요.")
            histogram(a["cars"], median=median, label=a["plain_label"] or "", key=f"hist_{slot}")
        else:
            st.info(f"비교할 과거 사례가 {a['n_calc']:,}건뿐이라({A.MIN_CASES}건 미만) 크다·작다를 말하지 않아요. "
                    "사례 하나하나는 아래 원문에서 볼 수 있어요.")
        if a["cell_rows"]:
            cdf = pd.DataFrame([{"공시 세부 유형": r["desc"], "사례 수": r["n_cases"],
                                 "가운데 값 (코스피 대비, %)": None if r.get("median") is None else round(r["median"] * 100, 2),
                                 "플러스 비율 (%)": r.get("pos_pct"), "읽는 법": r["verdict"]}
                                for r in a["cell_rows"]])
            with st.expander("세부 유형별 비교", expanded=detailed):
                st.dataframe(color_pct(cdf, ["가운데 값 (코스피 대비, %)"]), hide_index=True,
                             width="stretch", key=f"cells_{slot}",
                             column_config={"가운데 값 (코스피 대비, %)": st.column_config.NumberColumn(format="%+.2f"),
                                            "플러스 비율 (%)": st.column_config.NumberColumn(format="%d%%")})
        if a["effect_period"] and not a["has_significant"]:
            st.caption("전체 기간 검정에서 방향을 판단할 만한 차이가 확인되지 않았어요.")
        if a["effect_period"]:
            st.caption(f"유형별 검정 기간 {a['effect_period']} · 위 사례 분포는 표시된 접수 기간 기준")
        if a["representative"] and not fs.get("n"):
            with st.expander("대표 사례와 DART 원문", expanded=detailed, icon=":material/link:"):
                st.caption("반응이 작은 쪽부터 큰 쪽까지 고르게 골랐어요.")
                for entry in a["representative"]:
                    rn = entry["rcept_no"]
                    if rn in src:
                        _source_link(rn, src[rn])
        with st.expander("이 숫자는 어떻게 읽나요?", expanded=detailed):
            st.write(REACTION_NOTE)

    if a["ratios"]:
        section("보고서 기준 재무비율", f"{a['ratio_year']}년 {a['ratio_period']}")
        focus, pct = a["selected_ratio"], a["ratio_pct"]

        def ratio_card(k, v):
            return card(k, f"{v:,.1f}%", RATIO_HELP[k], bar=pct.get(k))
        if a.get("ratio_annualized"):
            st.caption("상반기 보고서라 영업현금흐름은 1년치로 환산한 값이에요.")
        if pct:
            st.caption(f"막대는 같은 기간 보고서가 공개된 {a['ratio_n']}개 기업 중 위치예요. 오른쪽(붉은 칸, 상위 25%)일수록 "
                       "위험 신호가 큰 쪽이에요. 업종 차이는 조정하지 않았어요.")
        if focus:
            st.caption(RATIO_HELP[focus])
            cards(ratio_card(focus, a["ratios"][focus]))
            with st.expander("다른 재무비율"):
                cards(*(ratio_card(k, v) for k, v in a["ratios"].items() if k != focus))
        else:
            cards(*(ratio_card(k, v) for k, v in a["ratios"].items()))
    if a["ratio_rows"]:
        with st.expander("이전 보고서의 재무비율", expanded=detailed):
            history = pd.DataFrame(a["ratio_rows"])
            history["원문"] = history.pop("접수번호").map(
                lambda receipt: DART_URL.format(rcept_no=receipt) if re.fullmatch(r"\d{14}", receipt) else None)
            st.dataframe(history, hide_index=True, width="stretch", key=f"ratio_rows_{slot}",
                         column_config={**{c: st.column_config.NumberColumn(format="%.1f%%") for c in A.RATIO_COLS},
                                        "원문": st.column_config.LinkColumn(display_text="DART에서 보기")})
            st.caption("비어 있는 항목은 보고서에서 값이 확인되지 않았어요.")

    if a["values"] or a["fields"]:
        with st.expander("공시에서 확인한 항목", expanded=detailed):
            records = [{k: v for k, v in x.items() if k != "rcept_no"} for x in (*a["values"], *a["fields"])]
            st.dataframe(records, hide_index=True, width="stretch", key=f"values_{slot}")
    if src and not a["excerpts"] and a["route"] == "사실조회" and len(src) > 1:
        with st.expander("관련 DART 원문", expanded=detailed):
            for rn, entry in src.items():
                _source_link(rn, entry)

    if a["checks"]:
        with st.expander("이 공시를 볼 때 확인할 점", expanded=detailed, icon=":material/checklist:"):
            for item in a["checks"]:
                st.markdown(f"- {item}")
    # 연구용 표기(표준오차·깨끗한 CAR·보고 단계)는 '자세히'에서만 — 심사·분석자용
    if detailed and (a["stats_block"] or a["basis_block"]):
        with st.expander("연구용 상세 (분석자용)", icon=":material/science:"):
            if a["stats_block"]:
                st.text(a["stats_block"])
            if a["basis_block"]:
                st.text(a["basis_block"])

    nq = next_questions(a)
    if nq and a["route"] in ("되묻기", "거절", "확인불가", "용어설명"):
        show_followups(nq, slot)
    elif nq:
        with st.expander("이어서 물어보기"):
            show_followups(nq, slot)


# ── 화면 ────────────────────────────────────────────────────────────────────
st.markdown(CSS, unsafe_allow_html=True)
# 브라우저 자동 번역 막기 — Streamlit 페이지는 lang="en"이라 Chrome이 한국어를 '번역'해 문장을 망가뜨렸다
# (2026-11-22 실사용: "앞일은 말하지 않아요" → "앞일은 보호합니다"). 페이지 html에 lang=ko·translate=no를 단다.
st.html("<script>const d=document.documentElement;d.lang='ko';d.setAttribute('translate','no');"
        "d.classList.add('notranslate');</script>", unsafe_allow_javascript=True)
st.title("공시그널", anchor=False)
st.markdown(TAGLINE)
st.session_state.setdefault("messages", [])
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
if prompt:
    last = st.session_state.messages[-1] if st.session_state.messages else {}
    last_answer = last.get("answer") or {}
    previous = last_answer.get("corp_name")
    target = re.match(r"^(?:그럼\s+|그러면\s+)?(?:그|이)\s*(?:회사|기업)(?:의|는|은|이|가)?\s*(.+)$", prompt)
    if not target:
        target = re.fullmatch(r"(?:그럼|그러면)\s+((?:재무 상태|재무비율|유동비율|부채비율|최근 공시).*)", prompt)
    query = f"{previous} {target[1]}" if previous and target else prompt
    context = previous if query != prompt else None
    ref = re.match(r"^(?:그럼\s+|그러면\s+)?(?:그|이)\s*(?:공시|건)(?:에서|의|는|은|에)?\s*(.+)$", prompt)
    sources = last_answer.get("sources", {})
    if last_answer.get("route") == "사실조회" and len(sources) == 1:      # main #72 후속 문맥(계약 종료일)
        receipt, source = next(iter(sources.items()))
        title = source.get("report_nm") or ""
        contract_end = re.fullmatch(r"(?:(?:그럼|그러면)\s+)?(?:언제|며칠에)\s*끝(?:나|나요|났어)\s*[?？.!]?", prompt)
        if "계약" in title and contract_end:
            query = f"{receipt} 계약 종료일 알려줘"
        elif ref:
            tail = f"건 {ref[1]}" if "계약" in title else ref[1]
            query = f"{receipt} {tail}"
        if ref or ("계약" in title and contract_end):
            context = title or receipt
    st.session_state.messages.append({"role": "user", "content": prompt})
    with st.spinner("관련 공시와 분석 결과를 확인하고 있어요."):
        try:
            answer = ask(query)
        except Exception:
            LOG.exception("공시 에이전트 답변 실패")
            answer = None
    st.session_state.messages.append({"role": "assistant", "answer": answer, "context": context})

with st.sidebar:
    if st.session_state.messages:
        st.button("새 대화", width="stretch", on_click=clear_chat)
    with st.expander("데이터 범위"):
        st.markdown("- **2026년 10월 30일** 자료 기준\n"
                    "- 코스피 시총 상위 **200개** 비금융 기업\n"
                    "- 재무비율은 그중 195개 기업의 연간·상반기 보고서")

if not st.session_state.messages:
    st.markdown("##### 이렇게 물어보세요")
    for column, pair in zip(st.columns(2), (STARTERS[::2], STARTERS[1::2])):
        for label, question in pair:
            column.button(question, width="stretch", help=label, key=f"start_{label}",
                          on_click=queue_question, args=(question,))

for slot, message in enumerate(st.session_state.messages):
    with st.chat_message(message["role"]):
        if message["role"] == "user":
            st.write(message["content"])
        elif message["answer"] is None:
            st.error("지금은 답변을 불러오기 어려워요. 질문을 조금 바꿔 보거나 잠시 후 다시 시도해 주세요.")
        else:
            if message["context"]:
                st.caption(f"{message['context']} 기준으로 확인했어요.")
            render(message["answer"], slot, detailed=detailed)
