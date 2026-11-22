# -*- coding: utf-8 -*-
"""공시 에이전트 — 질문을 입력하면 과거 유사 공시의 반응 범위를 답한다 (채팅형).

이 화면이 답하는 질문
  - 말로 물었을 때 에이전트가 **어떤 근거로** 답을 만드는지 과정이 보이는가?
  - 핵심 숫자(사례 수·중앙값·오른 비율)와 **방향을 말할 수 있는지**가 한눈에 보이는가?

**이 화면은 계산하지 않는다.** 숫자는 전부 `src/agent/agent200.py`가 돌려준 것을 읽어
배치만 한다(철칙 2). 2026-11-22부터 **코스피 비금융 시총 상위 200개 기업 데이터만** 쓴다(ADR-031) —
기존 50개 기업 산출물(`parsed/`·`analysis_market_adj/`)은 읽지 않는다. 요약은 해설 모델 키가 있으면
`plain_answer.py`가 쉬운 말로 다시 쓴 문단(숫자 대조 통과분만), 없으면 규칙 문장이다.

화면 순서 (2026-11-22 일반 투자자 피드백 반영)
  ① 결론 문단 → ② 질문한 기업의 사례(몇 번 중 몇 번·실적 증감과 반응을 나란히·전부)
  → ③ 200개 기업 전체 비교(기업 숫자와 섞이지 않게 제목·설명으로 가른다) → ④ 읽을 때 주의(펼치지 않아도 보임)
  → ⑤ 연구용 상세(CAR·%p·검정)는 접어 둔다

왜 `pages/`인가: 기존 리포트 앱(`app.py`)은 `st.navigation`을 쓰지 않는 한 장 앱이라
`pages/` 자동 인식이 그대로 동작한다. 앱 본문을 건드리지 않고 메뉴 한 칸만 늘리려는 선택이다
(앱 영역 담당은 병익 — `README.md`). 나중에 `st.navigation`으로 바꿀 때는 이 폴더도
`app_pages/`로 옮겨야 한다. 둘을 같이 쓰면 메뉴가 두 번 생긴다.

띄우기
  streamlit run src/apps/disclosure_report/app.py   -> 왼쪽 메뉴 "공시 에이전트"
"""
from __future__ import annotations

import sys
from pathlib import Path

import streamlit as st
from html import escape

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[3]
for d in (REPO / "src" / "agent", REPO / "src" / "analysis"):
    if str(d) not in sys.path:
        sys.path.insert(0, str(d))

import agent200 as A  # noqa: E402

DART_URL = "https://dart.fss.or.kr/dsaf001/main.do?rcpNo={rcept_no}"

# 사이드바 예시 질문 — 답 종류(이벤트반응·재무위험·사실조회·거절 2종)를 하나씩 보여 준다.
# 버튼 글자는 사용자 말로 쓴다(이전의 "(유형 전체)"·"(거절합니다)" 같은 시험용 꼬리표는 뺐다).
# 50개 기준 골든셋(eval/golden_set.jsonl)은 200개판과 맞지 않아 여기서 쓰지 않는다(ADR-031 4절).
EXAMPLES = [
    ("자사주 사들이면 주가는?", "자기주식 취득 공시가 나오면 주가가 과거에 어떻게 반응했어?"),
    ("현대차 실적 발표 때 주가는?", "현대차 실적 공시가 나오면 주가가 보통 어떻게 움직였어?"),
    ("아시아나항공 재무 상태", "아시아나항공 재무위험 어때?"),
    ("한국카본 계약금액", "한국카본 계약금액 알려줘"),
    ("유상증자하면 떨어질까?", "유상증자 하면 주가 떨어질까?"),
    ("카카오뱅크 대출 잔액", "카카오뱅크 작년 대출 잔액 알려줘"),
]

LIMITS = (
    "과거 사례를 모은 것이고, 다음 공시 때 주가가 어떻게 될지를 말하는 것이 아닙니다.",
    "반응 = 공시 당일과 다음 날 이틀 동안 코스피 지수보다 더 오르거나(+) 덜 오른(−) 폭입니다. "
    "같은 날 나온 다른 공시 영향은 통계로 뺐습니다.",
    "2026-10-30까지 공개된 공시·주가만 씁니다. 코스피 시가총액 상위 200개 비금융 기업이 대상입니다.",
    "사례가 30번보다 적으면 '보통 이렇다'고 단정하지 않습니다.",
)
FOOT = "과거 반응일 뿐 투자 권유가 아니에요 · 반응 = 종목 수익률 − 코스피 수익률 (공시 당일~다음 날)"

# ── 디자인 토큰 — docs/design/gongsignal-ui/tokens.css (민주, PR #63 · v3) ─────────────
# 예외 하나: 상승 빨강·하락 파랑. 토큰 문서는 "빨강·파랑을 쓰지 않는다"지만 2026-11-22 사용자 피드백
# (숫자 대비가 없어 일일이 읽어야 한다)으로 경모가 결정했다. 색만으로 말하지 않게 ▲▼ 기호를 같이 붙인다.
INK, SLATE, LINE, LIME, LIME_TEXT = "#0B1020", "#4A5163", "#E8E8E4", "#8BCB28", "#5E8A15"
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
.gs-label {{ font-size: 12px; font-weight: 700; letter-spacing: .08em; color: {LIME_TEXT}; margin: 18px 0 2px; }}
.gs-title {{ font-size: 21px; font-weight: 900; color: {INK}; margin: 0 0 6px; }}
.gs-summary {{ font-size: 16px; line-height: 1.65; color: {INK}; border-left: 3px solid {LIME};
  padding: 2px 0 2px 12px; margin: 4px 0 6px; }}
.gs-chips {{ margin: 0 0 10px; }}
.gs-chip {{ display: inline-block; background: #F2F4F7; color: {SLATE}; border-radius: 9px;
  padding: 2px 9px; font-size: 11.5px; margin: 0 5px 4px 0; }}
.gs-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 10px; margin: 6px 0 10px; }}
.gs-card {{ background: #FFFFFF; border: 1px solid {LINE}; border-radius: 13px;
  box-shadow: 0 8px 24px rgba(11,16,32,.07); padding: 12px 14px; }}
.gs-card .lab {{ font-size: 12.5px; color: {SLATE}; }}
.gs-card .val {{ font-size: 30px; font-weight: 900; line-height: 1.2; margin-top: 2px; }}
.gs-card .sub {{ font-size: 11.5px; color: {SLATE}; margin-top: 2px; }}
.gs-gauge {{ display: flex; height: 12px; border-radius: 7px; overflow: hidden; background: #F2F4F7; }}
.gs-gauge-legend {{ display: flex; justify-content: space-between; font-size: 12px; color: {SLATE}; margin: 4px 0 8px; }}
.gs-foot {{ font-size: 11px; color: {SLATE}; border-top: 1px solid {LINE}; padding-top: 8px; margin-top: 14px; }}
</style>
"""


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


def gauge(up: int, down: int, up_word: str = "코스피보다 더 오름", down_word: str = "덜 오르거나 내림") -> None:
    """오른 횟수 대 내린 횟수 막대. 글자만으로 비교하지 않게 한다."""
    n = max(up + down, 1)
    st.markdown(
        f'<div class="gs-gauge" role="img" aria-label="{up_word} {up}번, {down_word} {down}번">'
        f'<div style="width:{up / n * 100:.1f}%;background:{UP}"></div>'
        f'<div style="width:{down / n * 100:.1f}%;background:{DOWN}"></div></div>'
        f'<div class="gs-gauge-legend"><span style="color:{UP}">▲ {up_word} {up}번</span>'
        f'<span style="color:{DOWN}">{down_word} {down}번 ▼</span></div>', unsafe_allow_html=True)


def section(label: str, title: str, chips: tuple = ()) -> None:
    chip_html = "".join(f'<span class="gs-chip">{escape(c)}</span>' for c in chips)
    st.markdown(f'<div class="gs-label">{escape(label)}</div><div class="gs-title">{escape(title)}</div>'
                + (f'<div class="gs-chips">{chip_html}</div>' if chips else ""), unsafe_allow_html=True)


def color_pct(df, cols):
    """표의 % 열을 부호에 따라 빨강·파랑 글자로."""
    def f(v):
        try:
            return f"color: {UP}" if v > 0 else f"color: {DOWN}" if v < 0 else ""
        except TypeError:
            return ""
    return df.style.map(f, subset=cols)


EARN_GROUP = {"증가": "영업이익 늘었을 때", "흑자전환": "영업이익 늘었을 때", "감소": "영업이익 줄었을 때",
              "적자전환": "영업이익 줄었을 때", "적자지속": "영업이익 줄었을 때", "적자": "영업이익 줄었을 때"}


# ── 데이터·에이전트 (캐시) ──────────────────────────────────────────────────
@st.cache_data(show_spinner=False, ttl=3600)
def ask(question: str) -> dict:
    """질문 하나 -> 화면이 쓸 값들. **같은 질문은 다시 계산하지 않는다.**

    `st.cache_data`는 돌려준 값을 복사해 저장하므로 `Answer` 객체를 그대로 두지 않고
    화면에 필요한 것만 평범한 dict로 뽑아 담는다.
    """
    r = A.answer(question)
    s = r.stats or {}
    cat = s.get("category")
    return {
        "route": r.kind,
        "refused": r.kind == "거절",
        "summary": r.summary, "summary_source": r.summary_source,
        "firm_cases": s.get("firm_cases") or [], "firm_summary": s.get("firm_summary") or {},
        "cell_rows": s.get("cell_rows") or [],
        "summary_badge": r.summary_badge,
        "text": r.text, "note": r.note, "stage": r.stage,
        "firm_block": r.firm_block, "stats_block": r.stats_block,
        "direction_block": r.direction_block, "basis_block": r.basis_block,
        "category": cat,
        "n_calc": s.get("n_calc"), "n_up": s.get("n_up"), "median_car": s.get("median_car"),
        "pos_ratio": s.get("pos_ratio"), "p10": s.get("p10"), "p90": s.get("p90"),
        "corp_name": s.get("corp_name"),
        "representative": s.get("representative") or [],
        "checks": _checks(cat),
        "cars": s.get("cars") or [],
        "ratios": s.get("ratios") or {}, "ratio_year": s.get("ratio_year"),
        "window": s.get("window", "0_1"),
        "values": r.values, "citations": r.citations(),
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
    for sel, color, nm in (([v for v in pct if v > 0], UP, "더 오름"), ([v for v in pct if v <= 0], DOWN, "덜 오르거나 내림")):
        fig.add_histogram(x=sel, xbins=bins, marker_color=color, marker_line_width=0, name=nm, opacity=.85,
                          hovertemplate="반응 %{x:.1f}%<br>%{y}건<extra></extra>")
    fig.update_layout(barmode="overlay")
    fig.add_vline(x=0, line_dash="dot", line_width=1,
                  annotation_text="시장과 같음(0%)", annotation_position="top")
    if median is not None:
        fig.add_vline(x=median * 100, line_width=2,
                      annotation_text=f"가운데 값 {median * 100:+.2f}%", line_color=INK,
                      annotation_position="top right")
    fig.update_layout(height=280, margin=dict(l=10, r=10, t=30, b=10),
                      xaxis_title="공시 직후 이틀 동안 코스피 대비 움직임 (%)",
                      yaxis_title="사례 수", showlegend=False, bargap=0.02)
    st.plotly_chart(fig, width="stretch", key=key,
                    alt=f"{label} 과거 사례 {len(cars)}건의 누적 반응 분포 히스토그램")


def pattern_chart(cases: list, fs: dict, *, name: str, key: str):
    """'영업이익 늘었을 때 vs 줄었을 때' 반응을 점으로 — 첫 화면에서 1초 만에 패턴이 보이게.
    점 하나 = 공시 하나, 세로 막대 = 가운데 값. 색은 반응 부호(빨강 더 오름 / 파랑 덜 오름·내림)."""
    import plotly.graph_objects as go
    rows = [c for c in cases if c["car"] is not None]
    groups = [g for g in ("영업이익 늘었을 때", "영업이익 줄었을 때") if any(EARN_GROUP.get(c["earn_label"]) == g for c in rows)]
    if not groups:
        groups = ["모든 공시"]
    fig = go.Figure()
    for g in groups:
        sel = [c for c in rows if g == "모든 공시" or EARN_GROUP.get(c["earn_label"]) == g]
        ys = [c["car"] * 100 for c in sel]
        fig.add_scatter(x=ys, y=[g] * len(sel), mode="markers", showlegend=False,
                        marker=dict(size=13, color=[UP if v > 0 else DOWN for v in ys], opacity=.85,
                                    line=dict(width=2, color="#FFFFFF")),
                        customdata=[[c["event_date"], c["earn_text"] or c["title"]] for c in sel],
                        hovertemplate="%{customdata[0]}<br>%{customdata[1]}<br>반응 %{x:+.2f}%<extra></extra>")
        # 가운데 값은 에이전트가 낸 것을 그대로 쓴다(화면에서 계산하지 않는다)
        g_key = {"영업이익 늘었을 때": "earn_up", "영업이익 줄었을 때": "earn_dn"}.get(g)
        med = (fs[g_key]["median"] if g_key else fs["median"]) * 100
        fig.add_scatter(x=[med], y=[g], mode="markers", showlegend=False,
                        marker=dict(symbol="line-ns", size=26, line=dict(width=3, color=INK)),
                        hovertemplate=f"{g} 가운데 값 %{{x:+.2f}}%<extra></extra>")
    fig.add_vline(x=0, line_width=1, line_dash="dot", line_color=NEUTRAL)
    fig.update_layout(height=90 + 60 * len(groups), margin=dict(l=10, r=10, t=10, b=10),
                      xaxis=dict(title="코스피 대비 반응 (%) — 점 하나 = 공시 한 번, 검은 막대 = 가운데 값",
                                 zeroline=False, gridcolor="#F0F0EC"),
                      yaxis=dict(autorange="reversed"), plot_bgcolor="#FFFFFF")
    st.plotly_chart(fig, width="stretch", key=key,
                    alt=f"{name} 공시별 반응을 실적 방향별로 나눈 점 그림")


def firm_chart(cases: list, *, name: str, key: str):
    """날짜순 막대 — 위로 길면 코스피보다 더 올랐다. 색은 반응 부호."""
    import plotly.graph_objects as go
    rows = sorted([c for c in cases if c["car"] is not None], key=lambda c: c["event_date"])
    ys = [c["car"] * 100 for c in rows]
    fig = go.Figure(go.Bar(x=[c["event_date"] for c in rows], y=ys, marker_line_width=0,
                           marker_color=[UP if v > 0 else DOWN for v in ys],
                           customdata=[c["earn_text"] or c["title"] for c in rows],
                           hovertemplate="%{x}<br>%{customdata}<br>반응 %{y:+.2f}%<extra></extra>"))
    fig.add_hline(y=0, line_width=1, line_color=NEUTRAL)
    fig.update_layout(height=280, margin=dict(l=60, r=10, t=10, b=10), bargap=0.35, showlegend=False,
                      xaxis=dict(type="category", tickangle=-45), yaxis_title="코스피 대비 (%)",
                      plot_bgcolor="#FFFFFF")
    st.plotly_chart(fig, width="stretch", key=key, alt=f"{name} 공시 {len(rows)}건의 날짜별 주가 반응 막대그림")


def _pc(x, d: int = 2) -> str:
    return "—" if x is None else f"{x * 100:+.{d}f}%"


def next_questions(a: dict) -> list:
    """'다음으로 살펴볼 시그널' — 후속 질문 3개(설계 02 화면). (버튼 글자, 실제 질문). 숫자를 만들지 않는다."""
    corp, cat = a["corp_name"], a["category"]
    out = []
    if corp:
        if a["route"] != "재무위험":
            out.append((f"{corp} 재무 상태", f"{corp} 재무위험 어때?"))
        if cat != "잠정실적":
            out.append((f"{corp} 실적 발표 때", f"{corp} 실적 공시가 나오면 주가가 어떻게 됐어?"))
        if not str(cat).startswith("자기주식"):
            out.append((f"{corp} 자사주 매입 때", f"{corp} 자기주식 취득 공시 나오면 주가 어땠어?"))
        if cat:
            out.append((f"{cat} · 200개 기업 전체", f"{cat} 공시가 나오면 주가가 어떻게 반응했어?"))
    elif cat:
        out += [(f"현대차의 {cat}", f"현대차 {cat} 공시 나오면 주가 어땠어?"),
                (f"삼성전자의 {cat}", f"삼성전자 {cat} 공시 나오면 주가 어땠어?"),
                ("공급계약 공시 전체", "공급계약 공시가 나오면 주가가 어떻게 반응했어?") if cat != "공급계약 체결"
                else ("자사주 매입 공시 전체", "자기주식 취득 공시가 나오면 주가가 어떻게 반응했어?")]
    return list(dict.fromkeys(out))[:3]


# ── 답변 그리기 ─────────────────────────────────────────────────────────────
def render(a: dict, slot: int) -> None:
    """한 답변을 화면에 그린다. 기록에서 다시 그릴 때도 같은 함수를 쓴다.

    `slot`은 답변의 순서다. 같은 질문을 두 번 물으면 그림·표가 같은 인자로 두 번
    만들어져 Streamlit이 자동 ID 충돌로 멈추므로, 키에 순서를 넣어 갈라 준다.
    """
    import pandas as pd

    # ① 결론 — 해석만 1~2문장. 숫자는 바로 아래 카드가 맡는다(같은 숫자를 두 번 읽히지 않는다)
    if a["refused"]:
        st.info(a["text"].split(". ")[0] + ".", icon=":material/block:")
    if a["summary"]:
        by_model = str(a["summary_source"]).startswith("해설모델") and "대조 통과" in (a["summary_badge"] or "")
        st.markdown(":green-badge[AI 해설 · 숫자 검증 통과]" if by_model else ":gray-badge[요약]")
        st.markdown(f'<div class="gs-summary">{escape(a["summary"]).replace(" 참고로 200개 기업", "<br><br>참고로 200개 기업")}</div>',
                    unsafe_allow_html=True)
        if by_model:
            st.caption("AI가 아래 표의 숫자만 써서 풀어 쓴 문장입니다. 숫자가 표와 다르면 내보내지 않습니다.")
    elif a["text"] and not a["refused"]:
        st.markdown(f"**{a['text']}**")
    if a["refused"] and a["note"]:
        st.caption(a["note"])

    # ② 질문한 기업
    fs, cases, name = a["firm_summary"], a["firm_cases"], a["corp_name"]
    if fs.get("n"):
        section("SIGNAL · 이 기업의 과거 반응", f"{name}의 {a['category']} 공시 {fs['n']}번",
                ("공시 당일~다음 날", "코스피 대비", "같은 날 다른 공시 영향 뺌",
                 f"{fs['n']}건 · " + ("30건 이상" if fs["n"] >= 30 else "30건 미만 — 판정 안 함")))
        cards(card("코스피보다 더 오른 날", f"{fs['up']}번", f"{fs['n']}번 중 {fs.get('up_pct')}%", "up"),
              card("덜 오르거나 내린 날", f"{fs['down']}번", f"{fs['n']}번 중", "down"),
              card("가운데 값 (코스피 대비)", _pc(fs["median"]), "절반은 이보다 높고 절반은 낮았어요",
                   tone_of(fs["median"])))
        gauge(fs["up"], fs["down"])
        items = []
        for key, word in (("earn_up", "영업이익 늘었을 때"), ("earn_dn", "영업이익 줄었을 때")):
            g = fs.get(key)
            if g:
                items.append(card(f"{word} · 코스피 대비 가운데 값", _pc(g["median"]),
                                  f"{g['n']}번 중 {g['up']}번 더 오름", tone_of(g["median"])))
        if items:
            cards(*items)
        pattern_chart(cases, fs, name=name, key=f"pattern_{slot}")

        has_earn = any(c["earn_text"] for c in cases)
        df = pd.DataFrame([{"공시일": c["event_date"],
                            **({"그날 발표한 실적": c["earn_text"] or "—"} if has_earn else {"공시": c["title"]}),
                            "주가 반응(%)": None if c["car"] is None else round(c["car"] * 100, 2),
                            "원문": c["url"]} for c in cases])
        st.markdown(f"**사례 {fs['n']}건 전부** (최근 순)")
        st.dataframe(color_pct(df, ["주가 반응(%)"]), hide_index=True, width="stretch", key=f"firm_tbl_{slot}",
                     height=35 * (len(df) + 1) + 3,      # 표 안에서 스크롤하지 않게 — 잘린 것처럼 보인다
                     column_config={"원문": st.column_config.LinkColumn("원문", display_text="DART에서 보기"),
                                    "주가 반응(%)": st.column_config.NumberColumn(
                                        format="%+.2f", help="공시 당일과 다음 날 이틀 동안 코스피 대비. 같은 날 다른 공시 영향은 뺀 값")},
                     alt=f"{name} 공시 {len(df)}건 전체 — 날짜·실적·주가 반응·원문 링크")
        if any(c.get("earn_filled") for c in cases):
            st.caption("일부 실적 증감은 공시 본문의 '전년동기' 칸을 읽지 못해 1년 전 같은 분기 공시의 금액과 비교했습니다.")
        with st.expander("날짜순 막대로 보기", icon=":material/bar_chart:"):
            firm_chart(cases, name=name, key=f"firm_{slot}")
    elif name and a["route"] in ("이벤트반응", "거절") and a["category"]:
        st.caption(f"{name}의 {a['category']} 공시 사례는 찾지 못했습니다. 아래는 200개 기업 전체 사례입니다.")

    # ③ 200개 기업 전체
    if a["n_calc"]:
        section("SIGNAL · 200개 기업 전체", "200개 기업 전체와 비교" if fs.get("n") else f"200개 기업의 {a['category']} 공시",
                ("공시 당일~다음 날", "코스피 대비", f"{a['n_calc']:,}건"))
        if fs.get("n"):
            st.caption(f"아래 숫자는 {a['category']} 공시를 낸 **200개 기업 전체** 기준입니다 — {name}만의 숫자가 아닙니다.")
        if a["cell_rows"]:
            cdf = pd.DataFrame([{"공시 내용": r["desc"], "사례 수": r["n"],
                                 "평균 반응(%)": None if r["effect"] is None else round(r["effect"] * 100, 2),
                                 "이 평균을 믿을 만한가": r["verdict"]} for r in a["cell_rows"]])
            st.dataframe(color_pct(cdf, ["평균 반응(%)"]), hide_index=True, width="stretch", key=f"cells_{slot}",
                         column_config={"평균 반응(%)": st.column_config.NumberColumn(format="%+.2f")},
                         alt="세부 공시 내용별 200개 기업 평균 반응")
        up_n = a.get("n_up")
        cards(card("전체 사례 수", f"{a['n_calc']:,}건", f"{a['category']} 공시"),
              card("전체 가운데 값 (코스피 대비)", _pc(a["median_car"]), "평균이 아니라 가운데 값",
                   tone_of(a["median_car"])),
              card("코스피보다 오른 비율", f"{a['pos_ratio'] * 100:.0f}%", "50%면 반반이에요"))
        if up_n is not None:
            gauge(up_n, a["n_calc"] - up_n)
        box = st.expander("전체 사례 분포 그림 보기", icon=":material/bar_chart:") if fs.get("n") else st.container()
        with box:
            if a["cars"]:
                histogram(a["cars"], median=a["median_car"], label=a["category"] or "", key=f"hist_{slot}")
            if a["p10"] is not None:
                st.caption(f"사례 10건 중 8건이 {a['p10'] * 100:+.2f}% ~ {a['p90'] * 100:+.2f}% 사이였습니다. "
                           "같은 공시라도 이만큼 넓게 흩어집니다.")

    if a["representative"] and not fs.get("n"):
        st.markdown("##### 대표 사례")
        st.caption("반응이 작은 쪽부터 큰 쪽까지 고르게 골랐습니다 — 많이 오른 사례만 고르지 않습니다.")
        rdf = pd.DataFrame([{"기업": r["corp_name"], "공시일": r["event_date"], "공시명": r["report_nm"],
                             "주가 반응(%)": r["car_pct"], "원문": DART_URL.format(rcept_no=r["rcept_no"])}
                            for r in a["representative"]])
        st.dataframe(color_pct(rdf, ["주가 반응(%)"]), hide_index=True, width="stretch", key=f"peers_{slot}",
                     column_config={"원문": st.column_config.LinkColumn("원문", display_text="DART에서 보기"),
                                    "주가 반응(%)": st.column_config.NumberColumn(format="%+.2f")},
                     alt="대표 사례 표 — 기업·공시일·공시명·주가 반응·DART 원문 링크")

    if a["ratios"]:
        section("SIGNAL · 기업의 재무적 특징", f"재무비율 ({a['ratio_year']}년, %)")
        cols = st.columns(len(a["ratios"]))
        for col, (k, v) in zip(cols, a["ratios"].items()):
            col.metric(k, f"{v:,.1f}")
    if a["firm_block"] and a["route"] not in ("이벤트반응", "거절"):
        st.markdown("##### 상세")
        st.text(a["firm_block"])

    if a["values"]:
        st.markdown("##### 공시 원문에서 읽은 수치")
        st.dataframe(a["values"], hide_index=True, width="stretch",
                     key=f"values_{slot}", alt="공시 표에서 읽어 낸 수치 목록")

    if a["checks"]:
        with st.expander("확인할 점", icon=":material/checklist:"):
            for i, s in enumerate(a["checks"], 1):
                st.markdown(f"{i}. {s}")

    # ④ 읽을 때 주의 — 접지 않는다(접힌 제목만 보이면 빈 섹션처럼 읽힌다)
    if a["route"] in ("이벤트반응", "거절", "재무위험") and (a["n_calc"] or a["ratios"]):
        st.markdown("##### 읽을 때 주의")
        st.caption("\n".join(f"- {s}" for s in LIMITS))

    # ⑤ 연구용 상세
    if a["stats_block"] or a["basis_block"]:
        with st.expander("연구용 상세 수치와 근거 (CAR·통계 검정·접수번호)", icon=":material/science:"):
            if a["stats_block"]:
                st.text(a["stats_block"])
            if a["basis_block"]:
                st.text(a["basis_block"])

    if a["route"] == "확인불가" and a["stage"]:
        st.caption(f"어디서 막혔나: {a['stage']}")

    # ⑥ 다음으로 살펴볼 시그널 + 하단 고지(모든 답변에 고정 — 설계 02 화면)
    nq = next_questions(a)
    if nq:
        st.markdown('<div class="gs-label">다음으로 살펴볼 시그널</div>', unsafe_allow_html=True)
        for i, (col, (lab, q)) in enumerate(zip(st.columns(len(nq)), nq)):
            if col.button(lab, key=f"next_{slot}_{i}", width="stretch", help=q):
                st.session_state.pending = q
    st.markdown(f'<div class="gs-foot">{FOOT}</div>', unsafe_allow_html=True)


# ── 화면 ────────────────────────────────────────────────────────────────────
st.markdown(CSS, unsafe_allow_html=True)
st.title("공시그널", anchor=False)
st.caption("공시가 나왔을 때 **주가가 과거에 어떻게 움직였는지**를 근거와 함께 보여 드려요. 앞일은 말하지 않아요.")

with st.sidebar:
    st.subheader("이렇게 물어보세요", anchor=False)
    for label, q in EXAMPLES:
        if st.button(label, width="stretch", key=f"ex_{label}"):
            st.session_state.pending = q

    st.divider()
    st.subheader("어떤 데이터인가요", anchor=False)
    st.markdown(
        "- **2026년 10월 30일**까지 공개된 공시와 주가\n"
        "- 코스피 시가총액 상위 **200개** 기업 (은행·보험 등 금융회사 제외)\n"
        "- 공시 2022년 1월 ~ 2026년 10월\n"
        "- 같은 날 겹친 다른 공시 영향은 빼고 계산\n"
        "- 재무 수치는 2023년 ~ 2026년 상반기 사업·반기보고서")

    st.divider()
    st.warning("**사라·팔라, 오를 것이다 같은 말은 하지 않아요.** 과거에 어땠는지만 보여 드려요.",
               icon=":material/block:")
    try:
        import plain_answer as PA
        if PA.enabled():
            st.caption("AI가 결론을 쉬운 말로 풀어 드려요. 숫자는 표와 맞는 것만 내보냅니다.")
    except Exception:                                    # noqa: BLE001
        pass

if "messages" not in st.session_state:
    st.session_state.messages = []
if "pending" not in st.session_state:
    st.session_state.pending = None

for slot, m in enumerate(st.session_state.messages):
    with st.chat_message(m["role"]):
        if m["role"] == "user":
            st.write(m["content"])
        else:
            render(m["answer"], slot)

typed = st.chat_input("예: 현대차 실적 발표 나오면 주가 어땠어?",
                      submit_mode="disable")
prompt = typed or st.session_state.pending
st.session_state.pending = None

if prompt:
    st.session_state.messages.append({"role": "user", "content": prompt})
    with st.chat_message("user"):
        st.write(prompt)
    with st.chat_message("assistant"):
        # 진행 단계를 보여 준다 — 색인을 만드는 질문은 몇 초 이상 걸린다.
        # 단계를 숨기면 사용자는 멈춘 줄 안다.
        with st.status(":shimmer[과거 공시를 찾는 중]", type="compact") as status:
            with st.status("어떤 기업·공시인지 찾기", type="step"):
                st.caption("질문에서 기업 이름과 공시 종류를 찾습니다.")
            with st.status("과거 사례 모으기", type="step"):
                st.caption("미리 계산해 둔 과거 사례와 재무 수치를 읽습니다.")
                try:
                    a = ask(prompt)
                except Exception as e:                   # noqa: BLE001
                    a = None
                    err = f"{type(e).__name__}: {e}"
            status.update(label=("답을 만들었습니다" if a else "답을 만들지 못했습니다"),
                          state="complete" if a else "error")
        if a is None:
            st.error(f"답을 만들지 못했습니다 — {err}\n\n"
                     "데이터가 준비됐는지 확인해 주세요: "
                     "`python src/pipeline/fetch_data.py --set core --check`")
        else:
            render(a, len(st.session_state.messages))
            st.session_state.messages.append({"role": "assistant", "answer": a})
