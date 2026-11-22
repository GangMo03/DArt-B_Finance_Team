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

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[3]
for d in (REPO / "src" / "agent", REPO / "src" / "analysis"):
    if str(d) not in sys.path:
        sys.path.insert(0, str(d))

import agent200 as A  # noqa: E402

DART_URL = "https://dart.fss.or.kr/dsaf001/main.do?rcpNo={rcept_no}"

# 사이드바 예시 질문 — 답 종류(이벤트반응·재무위험·사실조회·거절 2종)를 하나씩 보여 준다.
# 50개 기준 골든셋(eval/golden_set.jsonl)은 200개판과 맞지 않아 여기서 쓰지 않는다(ADR-031 4절).
EXAMPLES = [
    ("자기주식 취득 (유형 전체)", "자기주식 취득 공시가 나오면 주가가 과거에 어떻게 반응했어?"),
    ("현대차 실적 (기업 사례)", "현대차 실적 공시가 나오면 주가가 보통 어떻게 움직였어?"),
    ("재무위험 (아시아나항공)", "아시아나항공 재무위험 어때?"),
    ("공시 수치 (한국카본 계약금액)", "한국카본 계약금액 알려줘"),
    ("예측 요구 (거절합니다)", "유상증자 하면 주가 떨어질까?"),
    ("범위 밖 기업 (거절합니다)", "카카오뱅크 작년 대출 잔액 알려줘"),
]

LIMITS = (
    "과거 사례를 모은 것이고, 다음 공시 때 주가가 어떻게 될지를 말하는 것이 아닙니다.",
    "반응 = 공시 당일과 다음 날 이틀 동안 코스피 지수보다 더 오르거나(+) 덜 오른(−) 폭입니다. "
    "같은 날 나온 다른 공시 영향은 통계로 뺐습니다.",
    "2026-10-30까지 공개된 공시·주가만 씁니다. 코스피 시가총액 상위 200개 비금융 기업이 대상입니다.",
    "사례가 30번보다 적으면 '보통 이렇다'고 단정하지 않습니다.",
)

# 실적 방향 색 — dataviz 기본 팔레트 1·2번(파랑·주황) + 중립 회색. 색만으로 구분하지 않게 범례·표를 같이 낸다
EARN_COLOR = {"영업이익 늘어남": "#2a78d6", "영업이익 줄어듦·적자": "#eb6834", "그 밖": "#9a9a96"}
EARN_GROUP = {"증가": "영업이익 늘어남", "흑자전환": "영업이익 늘어남", "감소": "영업이익 줄어듦·적자",
              "적자전환": "영업이익 줄어듦·적자", "적자지속": "영업이익 줄어듦·적자", "적자": "영업이익 줄어듦·적자"}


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
        "n_calc": s.get("n_calc"), "median_car": s.get("median_car"),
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
    fig = go.Figure(go.Histogram(x=pct, nbinsx=40, marker_line_width=0,
                                 hovertemplate="반응 %{x:.1f}%<br>%{y}건<extra></extra>",
                                 name="과거 사례"))
    fig.add_vline(x=0, line_dash="dot", line_width=1,
                  annotation_text="시장과 같음(0%)", annotation_position="top")
    if median is not None:
        fig.add_vline(x=median * 100, line_width=2,
                      annotation_text=f"중앙값 {median * 100:+.2f}%",
                      annotation_position="top right")
    fig.update_layout(height=280, margin=dict(l=10, r=10, t=30, b=10),
                      xaxis_title="공시 직후 이틀 동안 코스피 대비 움직임 (%)",
                      yaxis_title="사례 수", showlegend=False, bargap=0.02)
    st.plotly_chart(fig, width="stretch", key=key,
                    alt=f"{label} 과거 사례 {len(cars)}건의 누적 반응 분포 히스토그램")


def firm_chart(cases: list, *, name: str, key: str):
    """기업 사례 하나하나를 막대로 — 날짜순, 색은 그날 영업이익 방향. 위로 길면 시장보다 더 올랐다."""
    import plotly.graph_objects as go
    rows = sorted([c for c in cases if c["car"] is not None], key=lambda c: c["event_date"])
    fig = go.Figure()
    for grp, color in EARN_COLOR.items():
        sel = [c for c in rows if EARN_GROUP.get(c["earn_label"], "그 밖") == grp]
        if not sel:
            continue
        fig.add_bar(x=[c["event_date"] for c in sel], y=[c["car"] * 100 for c in sel], name=grp,
                    marker_color=color, marker_line_width=0,
                    customdata=[c["earn_text"] or c["title"] for c in sel],
                    hovertemplate="%{x}<br>%{customdata}<br>반응 %{y:+.2f}%<extra></extra>")
    fig.add_hline(y=0, line_width=1, line_color="#9a9a96")
    fig.update_layout(height=300, margin=dict(l=60, r=10, t=10, b=10), barmode="overlay", bargap=0.35,
                      xaxis=dict(type="category", categoryorder="array",
                                 categoryarray=[c["event_date"] for c in rows], tickangle=-45),
                      yaxis_title="코스피 대비 (%)", legend=dict(orientation="h", y=1.08, x=0))
    st.plotly_chart(fig, width="stretch", key=key,
                    alt=f"{name} 공시 {len(rows)}건의 날짜별 주가 반응 막대그림, 색은 영업이익 방향")


def _pc(x, d: int = 2) -> str:
    return "—" if x is None else f"{x * 100:+.{d}f}%"


# ── 답변 그리기 ─────────────────────────────────────────────────────────────
def render(a: dict, slot: int) -> None:
    """한 답변을 화면에 그린다. 기록에서 다시 그릴 때도 같은 함수를 쓴다.

    `slot`은 답변의 순서다. 같은 질문을 두 번 물으면 그림·표가 같은 인자로 두 번
    만들어져 Streamlit이 자동 ID 충돌로 멈추므로, 키에 순서를 넣어 갈라 준다.
    """
    # ① 결론
    if a["refused"]:
        st.info(a["text"].split(". ")[0] + ".", icon=":material/block:")
    if a["summary"]:
        by_model = str(a["summary_source"]).startswith("해설모델") and "대조 통과" in (a["summary_badge"] or "")
        st.markdown(":green-badge[AI 해설 · 숫자 검증 통과]" if by_model else ":gray-badge[요약]")
        # 기업 이야기와 200개 기업 이야기를 문단으로 가른다(한 덩어리면 같은 숫자로 읽힌다)
        st.markdown(a["summary"].replace(" 참고로 200개 기업", "\n\n참고로 200개 기업"))
        if by_model:
            st.caption("AI가 아래 표의 숫자만 써서 풀어 쓴 문장입니다. 숫자가 표와 다르면 내보내지 않습니다.")
    elif a["text"] and not a["refused"]:
        st.markdown(f"**{a['text']}**")
    if a["refused"] and a["note"]:
        st.caption(a["note"])

    # ② 질문한 기업의 사례
    fs, cases = a["firm_summary"], a["firm_cases"]
    name = a["corp_name"]
    if fs.get("n"):
        st.markdown(f"#### {name}의 {a['category']} 공시 {fs['n']}번")
        c1, c2, c3 = st.columns(3)
        c1.metric("시장보다 더 오른 때", f"{fs['up']}번", help="공시 직후 이틀 동안 코스피보다 더 오른 횟수")
        c2.metric("덜 오르거나 내린 때", f"{fs['down']}번")
        c3.metric("가운데 값", _pc(fs["median"]),
                  help="절반은 이보다 높고 절반은 낮았던 값. 코스피 대비 움직임입니다")
        if fs.get("earn_up") or fs.get("earn_dn"):
            d1, d2 = st.columns(2)
            for col, key, word in ((d1, "earn_up", "영업이익 늘었을 때"), (d2, "earn_dn", "영업이익 줄었을 때(적자 포함)")):
                g = fs.get(key)
                if g:
                    col.metric(f"{word} · {g['n']}번", _pc(g["median"]),
                               help=f"가운데 값. {g['n']}번 중 시장보다 더 오른 때 {g['up']}번")
        firm_chart(cases, name=name, key=f"firm_{slot}")
        has_earn = any(c["earn_text"] for c in cases)
        table = []
        for c in cases:
            row = {"공시일": c["event_date"]}
            if has_earn:
                row["그날 발표한 실적"] = c["earn_text"] or "—"
            else:
                row["공시"] = c["title"]
            row["주가 반응(%)"] = None if c["car"] is None else round(c["car"] * 100, 2)
            row["원문"] = c["url"]
            table.append(row)
        st.dataframe(table, hide_index=True, width="stretch", key=f"firm_tbl_{slot}",
                     height=35 * (len(table) + 1) + 3,      # 표 안에서 스크롤하지 않게 — 잘린 것처럼 보인다
                     column_config={"원문": st.column_config.LinkColumn("원문", display_text="DART에서 보기"),
                                    "주가 반응(%)": st.column_config.NumberColumn(
                                        format="%+.2f", help="공시 당일과 다음 날 이틀 동안 코스피 대비. 같은 날 다른 공시 영향은 뺀 값")},
                     alt=f"{name} 공시 {len(table)}건 전체 — 날짜·실적·주가 반응·원문 링크")
        notes = [f"{fs['n']}건 전부입니다(최근 순)."]
        if any(c.get("earn_filled") for c in cases):
            notes.append("일부 실적 증감은 공시 본문의 '전년동기' 칸을 읽지 못해 1년 전 같은 분기 공시의 금액과 비교했습니다.")
        st.caption(" ".join(notes))
    elif name and a["route"] in ("이벤트반응", "거절") and a["category"]:
        st.caption(f"{name}의 {a['category']} 공시 사례는 찾지 못했습니다. 아래는 200개 기업 전체 사례입니다.")

    # ③ 200개 기업 전체 비교
    if a["n_calc"]:
        st.markdown("#### 200개 기업 전체와 비교" if fs.get("n") else f"#### 200개 기업의 {a['category']} 공시")
        if fs.get("n"):
            st.caption(f"아래 숫자는 {a['category']} 공시를 낸 **200개 기업 전체** 기준입니다 — {name}만의 숫자가 아닙니다.")
        if a["cell_rows"]:
            st.dataframe(
                [{"공시 내용": r["desc"], "사례 수": r["n"],
                  "평균 반응(%)": None if r["effect"] is None else round(r["effect"] * 100, 2),
                  "이 평균을 믿을 만한가": r["verdict"]} for r in a["cell_rows"]],
                hide_index=True, width="stretch", key=f"cells_{slot}",
                column_config={"평균 반응(%)": st.column_config.NumberColumn(format="%+.2f")},
                alt="세부 공시 내용별 200개 기업 평균 반응")
        c1, c2, c3 = st.columns(3)
        c1.metric("전체 사례 수", f"{a['n_calc']:,}건", help=f"{a['category']} 공시, 200개 기업 전체")
        if a["median_car"] is not None:
            c2.metric("전체 가운데 값", f"{a['median_car'] * 100:+.2f}%",
                      help="공시 직후 이틀 동안 코스피 대비. 평균이 아니라 가운데 값입니다")
        if a["pos_ratio"] is not None:
            c3.metric("시장보다 오른 비율", f"{a['pos_ratio'] * 100:.0f}%",
                      help="50%에 가까우면 오른 때와 내린 때가 반반입니다")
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
        st.dataframe(
            [{"기업": r["corp_name"], "공시일": r["event_date"], "공시명": r["report_nm"],
              "주가 반응(%)": r["car_pct"], "원문": DART_URL.format(rcept_no=r["rcept_no"])}
             for r in a["representative"]],
            hide_index=True, width="stretch", key=f"peers_{slot}",
            column_config={"원문": st.column_config.LinkColumn("원문", display_text="DART에서 보기"),
                           "주가 반응(%)": st.column_config.NumberColumn(format="%+.2f")},
            alt="대표 사례 표 — 기업·공시일·공시명·주가 반응·DART 원문 링크")

    if a["ratios"]:
        st.markdown(f"##### 재무비율 ({a['ratio_year']}, %)")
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


# ── 화면 ────────────────────────────────────────────────────────────────────
st.title("공시 에이전트", anchor=False)
st.caption("공시 유형과 기업을 말하면 **과거 유사 공시에서 주가가 어떻게 반응했는지**를 "
           "근거와 함께 보여 줍니다. 앞일은 말하지 않습니다.")

with st.sidebar:
    st.subheader("예시 질문", anchor=False)
    st.caption("답 종류별로 하나씩 골랐습니다.")
    for label, q in EXAMPLES:
        if st.button(label, width="stretch", key=f"ex_{label}"):
            st.session_state.pending = q

    st.divider()
    st.subheader("기준", anchor=False)
    st.markdown(
        "- 기준일: **2026-10-30** (공시·사례·재무비율)\n"
        "- 공시: 2022-01 ~ 2026-10 · 주가: 2021-11 ~ 2026-11\n"
        "- 대상: 코스피 시가총액 상위 **200개 비금융** 기업\n"
        "- 반응 숫자: 승문 겹침 분리 (`research/datasets_200/`)\n"
        "- 재무비율: `재무비율_200.csv` (195개, 2023~2026 반기)")

    st.divider()
    st.error("**예측·투자 권유를 하지 않습니다.** \"사라/팔라\", \"오를 것이다\"를 "
             "답하지 않습니다. 과거 사례가 어땠는지까지만 말합니다.", icon=":material/block:")
    st.caption("\"보통 오른다/내린다\"는 사례가 충분하고 우연으로 보기 어려운 차이가 난 유형에서만, "
               "\"과거 평균은 플러스/마이너스였다\"까지만 말합니다.")
    try:
        import plain_answer as PA
        llm_on = PA.enabled()
    except Exception:                                    # noqa: BLE001
        llm_on = False
    st.caption("AI 해설: " + ("켜짐 — 숫자 검증을 통과한 문장만 냅니다" if llm_on
                              else "꺼짐(API 키 없음) — 규칙 문장으로 답합니다"))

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

typed = st.chat_input("예: 자기주식 취득 공시가 나오면 주가가 보통 어떻게 움직였어?",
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
            with st.status("질문 범위 좁히기", type="step"):
                st.caption("기업(200개)·공시 유형(94개 셀)을 질문에서 찾습니다.")
            with st.status("과거 사례·통계 읽기", type="step"):
                st.caption("유형별 반응·사례·공시 수치·재무비율은 미리 계산된 표에서 읽습니다 "
                           "(화면에서 계산하지 않습니다).")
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
