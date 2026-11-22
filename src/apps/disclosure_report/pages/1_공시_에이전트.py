# -*- coding: utf-8 -*-
"""공시 에이전트 — 질문을 입력하면 과거 유사 공시의 반응 범위를 답한다 (채팅형).

이 화면이 답하는 질문
  - 말로 물었을 때 에이전트가 **어떤 근거로** 답을 만드는지 과정이 보이는가?
  - 핵심 숫자(사례 수·중앙값·오른 비율)와 **방향을 말할 수 있는지**가 한눈에 보이는가?

**이 화면은 계산하지 않는다.** 숫자는 전부 `src/agent/agent200.py`가 돌려준 것을 읽어
배치만 한다(철칙 2). 2026-11-22부터 **코스피 비금융 시총 상위 200개 기업 데이터만** 쓴다(ADR-031) —
기존 50개 기업 산출물(`parsed/`·`analysis_market_adj/`)은 읽지 않는다. 요약은 규칙 문장이다
(해설 모델 연결은 50개 기준 근거 묶음에 묶여 있어 200개판에 다시 붙일 때까지 끈다).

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
    "과거 같은 유형 공시의 분포이고, 앞일을 말하는 것이 아닙니다.",
    "기준일은 2026-10-30입니다. 공시·사례·재무비율 모두 그날까지 공개된 것만 씁니다.",
    "유형별 평균 반응은 승문 200개 기업 겹침 분리 결과(2022-01~2026-08 추정)입니다 — "
    "같은 날 겹친 다른 공시 몫을 회귀로 걷어냈습니다.",
    "결론에는 사건 50건 이상·검증 통과(보고 단계 ①) 유형만 씁니다. 그 밖은 '참고'이거나 수치를 말하지 않습니다.",
    "코스피 시가총액 상위 200개 **비금융** 기업만 다룹니다(금융·보험업과 코스닥 제외). 재무비율은 195개 기업입니다.",
)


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
                                 hovertemplate="CAR %{x:.1f}%<br>%{y}건<extra></extra>",
                                 name="과거 사례"))
    fig.add_vline(x=0, line_dash="dot", line_width=1,
                  annotation_text="시장과 같음(0%)", annotation_position="top")
    if median is not None:
        fig.add_vline(x=median * 100, line_width=2,
                      annotation_text=f"중앙값 {median * 100:+.2f}%",
                      annotation_position="top right")
    fig.update_layout(height=280, margin=dict(l=10, r=10, t=30, b=10),
                      xaxis_title="공시 당일~다음날 누적 반응 (%)",
                      yaxis_title="사례 수", showlegend=False, bargap=0.02)
    st.plotly_chart(fig, width="stretch", key=key,
                    alt=f"{label} 과거 사례 {len(cars)}건의 누적 반응 분포 히스토그램")


# ── 답변 그리기 ─────────────────────────────────────────────────────────────
def render(a: dict, slot: int) -> None:
    """한 답변을 화면에 그린다. 기록에서 다시 그릴 때도 같은 함수를 쓴다.

    `slot`은 답변의 순서다. 같은 질문을 두 번 물으면 그림·표가 같은 인자로 두 번
    만들어져 Streamlit이 자동 ID 충돌로 멈추므로, 키에 순서를 넣어 갈라 준다.
    """
    if a["summary"]:
        badge = "검증 통과" if "대조 통과" in (a["summary_badge"] or "") else "규칙 요약"
        color = "green" if badge == "검증 통과" else "gray"
        st.markdown(f":{color}-badge[{badge}] &nbsp; **{a['summary']}**")
        if a["summary_source"]:
            st.caption(f"요약 출처: {a['summary_source']} {a['summary_badge']}")
    elif a["text"]:
        st.markdown(f"**{a['text']}**")

    if a["refused"]:
        st.info(a["text"])
        if a["note"]:
            st.caption(a["note"])

    # 핵심 숫자 3개
    if a["n_calc"]:
        c1, c2, c3 = st.columns(3)
        # 큰 숫자 3개는 언제나 **유형 전체(200개 기업)** 사례다. 기업 사례는 아래 "이 기업의 사례"에 따로 낸다
        who = (a["category"] or "유형") + " 전체 (200개 기업)"
        c1.metric("비교한 과거 사례", f"{a['n_calc']:,}건", help=f"기준: {who}")
        if a["median_car"] is not None:
            c2.metric("가운데 반응 (중앙값)", f"{a['median_car'] * 100:+.2f}%",
                      help="공시 당일~다음날 시장 대비 누적 반응. 평균이 아니라 중앙값입니다")
        if a["pos_ratio"] is not None:
            c3.metric("오른 사례", f"{a['pos_ratio'] * 100:.0f}%",
                      help="과거 사례 중 시장보다 더 오른 비율. 50%에 가까우면 반반입니다")

    if a["ratios"]:
        st.markdown(f"##### 재무비율 ({a['ratio_year']}, %)")
        cols = st.columns(len(a["ratios"]))
        for col, (k, v) in zip(cols, a["ratios"].items()):
            col.metric(k, f"{v:,.1f}")

    if a["firm_block"]:
        st.markdown("##### 이 기업의 사례" if a["route"] in ("이벤트반응", "거절") else "##### 상세")
        st.text(a["firm_block"])

    if a["cars"]:
        st.markdown("##### 과거 반응 분포")
        histogram(a["cars"], median=a["median_car"], label=a["category"] or "",
                  key=f"hist_{slot}")
        if a["p10"] is not None:
            st.caption(f"사례 10건 중 8건이 {a['p10'] * 100:+.2f}% ~ "
                       f"{a['p90'] * 100:+.2f}% 사이였습니다.")

    if a["direction_block"]:
        st.markdown("##### 보통 오르나 내리나")
        st.warning(a["direction_block"].split("\n", 1)[-1].strip())

    if a["representative"]:
        st.markdown("##### 대표 사례")
        st.caption("반응이 작은 쪽부터 큰 쪽까지 골랐습니다 — 많이 오른 사례만 고르지 않습니다. "
                   "누적 반응은 겹친 다른 공시 몫을 걷어낸 값(깨끗한 CAR)입니다.")
        st.dataframe(
            [{"기업": r["corp_name"], "공시일": r["event_date"],
              "공시명": r["report_nm"], "누적 반응(%)": r["car_pct"],
              "DART 원문": DART_URL.format(rcept_no=r["rcept_no"]),
              "접수번호": r["rcept_no"]} for r in a["representative"]],
            hide_index=True, width="stretch", key=f"peers_{slot}",
            column_config={"DART 원문": st.column_config.LinkColumn(
                "DART 원문", display_text="원문 보기"),
                "누적 반응(%)": st.column_config.NumberColumn(format="%+.2f")},
            alt="대표 사례 표 — 기업·공시일·공시명·누적 반응·DART 원문 링크")

    if a["values"]:
        st.markdown("##### 공시 원문에서 읽은 수치")
        st.dataframe(a["values"], hide_index=True, width="stretch",
                     key=f"values_{slot}", alt="공시 표에서 읽어 낸 수치 목록")

    if a["checks"]:
        with st.expander("확인할 점", icon=":material/checklist:"):
            for i, s in enumerate(a["checks"], 1):
                st.markdown(f"{i}. {s}")

    with st.expander("이 숫자를 읽을 때의 한계", icon=":material/info:"):
        for s in LIMITS:
            st.markdown(f"- {s}")
        if a["basis_block"]:
            st.caption("근거")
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
    st.caption("방향(\"보통 오른다/내린다\")은 검증을 통과하고 0과 구분되는 유형에서만, "
               "\"과거 평균은 플러스/마이너스였다\"까지만 말합니다.")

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
