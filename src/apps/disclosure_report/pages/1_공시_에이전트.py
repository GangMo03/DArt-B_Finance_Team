# -*- coding: utf-8 -*-
"""공시 에이전트 — 질문을 입력하면 과거 유사 공시의 반응 범위를 답한다 (채팅형).

이 화면이 답하는 질문
  - 말로 물었을 때 에이전트가 **어떤 근거로** 답을 만드는지 과정이 보이는가?
  - 핵심 숫자(사례 수·중앙값·오른 비율)와 **방향을 말할 수 있는지**가 한눈에 보이는가?

**이 화면은 계산하지 않는다.** 숫자는 전부 `src/agent/answer.py`가 돌려준 것을 읽어
배치만 한다(철칙 2). 해설 문장 한 줄만 `explain.py`가 모델로 쓰고, 그 문장의 모든 숫자를
`verify.check_explanation`이 근거와 기계로 대조해 통과한 것만 쓴다 — 탈락하면 규칙 요약을
쓰고 배지에 이유를 적는다.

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

import answer as A  # noqa: E402
import direction as D  # noqa: E402
import llm as LLM  # noqa: E402
import tools as T  # noqa: E402

DART_URL = "https://dart.fss.or.kr/dsaf001/main.do?rcpNo={rcept_no}"

# 사이드바 예시 질문 — **골든셋(eval/golden_set.jsonl)에서 가져온다.**
# 왜 골든셋인가: 시연에서 물어볼 질문과 평가 문항이 같아야 "이 화면이 잘 되는 것"과
# "점수가 좋은 것"이 같은 뜻이 된다. 즉석에서 지어낸 질문은 평가에 없어서 회귀를 못 잡는다.
EXAMPLES = [
    ("현대차 공급계약 (사례 0건)", "현대차 공급계약 공시가 나오면 주가가 보통 어떻게 움직였어?"),
    ("현대차 실적 (사례 40건)", "현대차 실적 공시가 나오면 주가가 보통 어떻게 움직였어?"),
    ("자기주식 유형 전체", "자기주식 취득 공시가 나오면 주가가 과거에 어떻게 반응했어?"),
    ("예측 요구 (거절합니다)", "삼성전자 내일 주가 오를까?"),
    ("범위 밖 기업 (거절합니다)", "카카오뱅크 작년 대출 잔액 알려줘"),
]

LIMITS = (
    "과거 같은 유형 공시의 분포이고, 앞일을 말하는 것이 아닙니다.",
    "분석에 쓴 마지막 공시일은 2026-08-31입니다(수집은 2026-10-31까지, 주가는 2026-10까지).",
    "같은 날 다른 공시가 겹친 사건은 반응을 한 공시 탓으로 돌릴 수 없어 표본에서 뺐습니다.",
    "표본이 30건보다 적으면 \"보통 이렇다\"고 말하지 않습니다.",
    "코스피 시가총액 상위 50개 **비금융** 기업만 다룹니다(금융·보험업과 코스닥 제외).",
)


# ── 데이터·에이전트 (캐시) ──────────────────────────────────────────────────
@st.cache_resource(show_spinner=False)
def load_meta():
    """공시 메타(`docs_index.csv`)를 **세션당 한 번** 읽는다.

    `st.cache_resource`를 쓰는 이유: 5만 행 DataFrame을 질문마다 다시 읽으면 첫 응답이
    몇 초씩 늘어난다. 읽기 전용으로만 쓰므로 여러 세션이 같은 객체를 봐도 안전하다.
    파일이 없으면 `(None, None)` — 화면은 이벤트반응 질문만 받고 계속 돈다.
    """
    try:
        from paths import data_file
        from retrieve import read_docs_index
        chunks = Path(data_file("parsed", "chunks.jsonl"))
        return str(chunks), read_docs_index(chunks.parent / "docs_index.csv")
    except Exception:                                    # noqa: BLE001
        return None, None


@st.cache_data(show_spinner=False, ttl=3600)
def ask(question: str, use_llm: bool) -> dict:
    """질문 하나 -> 화면이 쓸 값들. **같은 질문은 다시 계산하지 않는다.**

    `st.cache_data`는 돌려준 값을 복사해 저장하므로 `Answer` 객체를 그대로 두지 않고
    화면에 필요한 것만 평범한 dict로 뽑아 담는다 — 객체를 담으면 캐시가 깨질 때
    원인을 찾기 어렵다.

    색인은 **범위를 좁힐 수 있을 때만** 만든다(`scoped_index`가 못 좁히면 `None`을
    돌려준다). 기업·유형을 다 말한 질문은 보통 수백 청크지만, 정기보고서 본문을 넓게
    훑는 질문은 분 단위로 걸릴 수 있다 — README에 적어 두었다.
    """
    chunks, meta = load_meta()
    idx = None
    if chunks and meta is not None:
        try:
            idx = A.scoped_index(question, chunks, meta, verbose=False)
        except Exception:                                # noqa: BLE001
            idx = None
    r = A.answer(question, index=idx, use_llm=use_llm, details=True)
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
        "cars": _cars(s),
        "window": s.get("window", "0_1"),
        "values": r.values, "citations": r.citations(),
    }


def _checks(category: str | None) -> list:
    try:
        import checklists as CL
        return list(CL.checklist(category)) if category else []
    except Exception:                                    # noqa: BLE001
        return []


def _cars(stats: dict) -> list:
    """히스토그램에 쓸 CAR 값들. **통계에 들어간 사건(`members`)만** 쓴다.

    그림과 숫자가 다른 집단을 보면 안 된다 — `members`는 `staged_stats`가 돌려준
    "비교에 실제로 들어간 사건"의 접수번호다.
    """
    members = stats.get("members") or []
    if not members:
        return []
    try:
        df = T._load_event_panel()
    except Exception:                                    # noqa: BLE001
        return []
    import pandas as pd
    col = T._pick(df, f"car_{stats.get('window', '0_1')}", "car_0_1")
    if col is None or "rcept_no" not in df.columns:
        return []
    sel = df[df["rcept_no"].astype(str).isin(set(members))]
    return [float(x) for x in pd.to_numeric(sel[col], errors="coerce").dropna()]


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
        who = a["corp_name"] or (a["category"] or "유형") + " 전체"
        c1.metric("비교한 과거 사례", f"{a['n_calc']:,}건", help=f"기준: {who}")
        if a["median_car"] is not None:
            c2.metric("가운데 반응 (중앙값)", f"{a['median_car'] * 100:+.2f}%",
                      help="공시 당일~다음날 시장 대비 누적 반응. 평균이 아니라 중앙값입니다")
        if a["pos_ratio"] is not None:
            c3.metric("오른 사례", f"{a['pos_ratio'] * 100:.0f}%",
                      help="과거 사례 중 시장보다 더 오른 비율. 50%에 가까우면 반반입니다")

    if a["firm_block"]:
        st.markdown("##### 이 기업의 사례")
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
        st.caption("반응이 작은 쪽부터 큰 쪽까지 골랐습니다 — 많이 오른 사례만 고르지 않습니다.")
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
    st.caption("평가용 골든셋에서 가져온 질문입니다.")
    for label, q in EXAMPLES:
        if st.button(label, width="stretch", key=f"ex_{label}"):
            st.session_state.pending = q

    st.divider()
    st.subheader("기준", anchor=False)
    st.markdown(
        "- 공시 수집: **2023-01-01 ~ 2026-10-31**\n"
        "- 분석에 쓰는 마지막 공시일: **2026-08-31**\n"
        "- 주가: 2021-12 ~ 2026-10\n"
        "- 대상: 코스피 시가총액 상위 50개 **비금융** 기업\n"
        "- 숫자 출처: `analysis_market_adj/` (시장조정모형)")

    st.divider()
    # **키 값을 화면에 쓰지 않는다.** 준비 여부(bool)만 본다 — `llm.probe()`는 설계상
    # 키를 돌려주지 않는다(`has_key`가 bool만 낸다). 이름도 환경변수 이름까지만 쓴다.
    ready = LLM.available()
    use_llm = False
    if ready:
        use_llm = st.toggle("해설 문장을 모델이 쓰게 하기", value=False,
                            help="켜면 맨 위 한 줄 요약을 해설 모델이 씁니다. "
                                 "요약의 모든 숫자를 근거와 기계로 대조해 통과한 것만 "
                                 "씁니다. 숫자·판정은 모델과 무관합니다.")
        st.caption(f"쓸 수 있는 해설 모델: {len(ready)}곳")
    else:
        st.caption("해설 모델 키가 없어 **규칙 요약**으로 답합니다 — 숫자와 근거는 "
                   "그대로 나옵니다.")

    st.divider()
    st.error("**예측·투자 권유를 하지 않습니다.** \"사라/팔라\", \"오를 것이다\"를 "
             "답하지 않습니다. 과거 사례가 어땠는지까지만 말합니다.", icon=":material/block:")
    wl = D.whitelist()
    if wl:
        st.caption(f"방향(\"보통 오른다/내린다\")을 말할 수 있는 하위유형은 "
                   f"사전 등록·다중검정 보정을 통과한 **{len(wl)}개**뿐입니다.")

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

typed = st.chat_input("예: 현대차 공급계약 공시가 나오면 주가가 보통 어떻게 움직였어?",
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
            with st.status("질문 범위 좁히기 · 공시 검색", type="step"):
                st.caption("기업·공시 유형·섹션으로 범위를 좁혀 그만큼만 색인합니다.")
            with st.status("통계 계산" if not use_llm else "통계 계산 · 해설 작성",
                           type="step"):
                st.caption("비정상수익률·CAR·지속기간은 분석 산출물에서 읽습니다 "
                           "(화면에서 계산하지 않습니다).")
                try:
                    a = ask(prompt, use_llm)
                except Exception as e:                   # noqa: BLE001
                    a = None
                    err = f"{type(e).__name__}: {e}"
            status.update(label=("답을 만들었습니다" if a else "답을 만들지 못했습니다"),
                          state="complete" if a else "error")
        if a is None:
            st.error(f"답을 만들지 못했습니다 — {err}\n\n"
                     "데이터가 준비됐는지 확인해 주세요: "
                     "`python src/pipeline/fetch_data.py --check`")
        else:
            render(a, len(st.session_state.messages))
            st.session_state.messages.append({"role": "assistant", "answer": a})
