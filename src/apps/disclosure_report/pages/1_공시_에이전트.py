# -*- coding: utf-8 -*-
"""200개 기업 공시의 과거 반응, 재무비율, 공시 원문 항목을 보여 주는 채팅 화면."""
from __future__ import annotations

import logging
import re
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

LOG = logging.getLogger(__name__)
DART_URL = "https://dart.fss.or.kr/dsaf001/main.do?rcpNo={rcept_no}"

# 사이드바 예시 질문 — 답 종류(이벤트반응·재무위험·사실조회·거절 2종)를 하나씩 보여 준다.
# 버튼 글자는 사용자 말로 쓴다(이전의 "(유형 전체)"·"(거절합니다)" 같은 시험용 꼬리표는 뺐다).
# 50개 기준 골든셋(eval/golden_set.jsonl)은 200개판과 맞지 않아 여기서 쓰지 않는다(ADR-031 4절).
EXAMPLES = [   # 버튼 글자 = 실제로 묻는 문장 (누르면 똑같은 문장이 질문으로 들어간다)
    "자사주 사들이면 주가 어땠어?",
    "현대차 실적 발표 나오면 주가 어땠어?",
    "아시아나항공 재무 상태 어때?",
    "한국카본 계약금액 알려줘",
    "유상증자하면 주가 떨어질까?",
    "카카오뱅크 대출 잔액 알려줘",
]

REACTION_NOTE = ("공시 당일과 다음 거래일을 대상으로 계산해요. ‘보정 반응’은 주가 움직임을 코스피와 비교한 뒤 "
                 "동반 공시의 영향을 모형으로 보정한 추정치예요. 양수여도 그날 실제 주가가 올랐다는 뜻은 아니에요.")
FOOT = "과거 사례는 투자 권유가 아니에요."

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
.gs-label {{ font-size: 12px; font-weight: 700; letter-spacing: .02em; color: {LIME_TEXT}; margin: 12px 0 0; }}
.gs-title {{ font-size: 19px; font-weight: 900; color: {INK}; margin: 0 0 2px; }}
.gs-meta {{ font-size: 11.5px; color: {SLATE}; margin: 0 0 6px; }}
.gs-summary {{ font-size: 15.5px; line-height: 1.55; color: {INK}; border-left: 3px solid {LIME};
  padding: 0 0 0 12px; margin: 0 0 4px; }}
.gs-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(min(132px, 100%), 1fr)); gap: 8px; margin: 4px 0 6px; }}
.gs-card {{ background: #FFFFFF; border: 1px solid {LINE}; border-radius: 13px;
  box-shadow: 0 6px 18px rgba(11,16,32,.06); padding: 8px 12px; }}
.gs-card .lab {{ font-size: 12px; color: {SLATE}; }}
.gs-card .val {{ overflow-wrap: anywhere; font-size: clamp(18px, 3vw, 24px); font-weight: 900; line-height: 1.2; }}
.gs-card .sub {{ font-size: 11px; color: {SLATE}; }}
.gs-gauge {{ display: flex; height: 22px; border-radius: 8px; overflow: hidden; background: #F2F4F7; margin: 2px 0 8px; }}
.gs-gauge > div {{ min-width: 0; color: #FFFFFF; font-size: 12px; font-weight: 700; line-height: 22px; text-align: center;
  white-space: nowrap; overflow: hidden; }}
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


def card(label: str, value: str, sub: str = "", tone: str | None = None) -> str:
    color = {"up": UP, "down": DOWN}.get(tone, INK)
    arrow = {"up": "▲ ", "down": "▼ "}.get(tone, "")
    sub_html = f'<div class="sub">{escape(sub)}</div>' if sub else ""
    return (f'<div class="gs-card"><div class="lab">{escape(label)}</div>'
            f'<div class="val" style="color:{color}">{arrow}{escape(value)}</div>{sub_html}</div>')


def cards(*items: str) -> None:
    st.markdown('<div class="gs-grid">' + "".join(items) + "</div>", unsafe_allow_html=True)


def gauge(above: int, other: int) -> None:
    """표본 비율. 좁은 영역의 숫자는 바로 위 카드에서 읽을 수 있다."""
    segments = "".join(f'<div style="flex:0 0 {pct}%;background:{color}">{str(pct) + "%" if pct >= 12 else ""}</div>'
                       for pct, color in ((above, UP), (other, DOWN)) if pct)
    st.markdown(f'<div class="gs-gauge" role="img" aria-label="코스피 대비 플러스 {above}%, '
                f'같거나 낮음 {other}%">{segments}</div>', unsafe_allow_html=True)


def section(label: str, title: str, chips: tuple = ()) -> None:
    """섹션 머리 — 라벨·제목 + 조건을 한 줄 글자로(알약 4개는 세로 자리를 많이 먹어 첫 화면을 밀어냈다)."""
    meta = f'<div class="gs-meta">{" · ".join(escape(c) for c in chips)}</div>' if chips else ""
    st.markdown(f'<div class="gs-label">{escape(label)}</div><div class="gs-title">{escape(title)}</div>{meta}',
                unsafe_allow_html=True)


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
        "values": r.values, "fields": r.fields,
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
                      xaxis_title="동반 공시를 보정한 코스피 대비 반응 (%)",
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
                      xaxis=dict(title="동반 공시를 보정한 코스피 대비 반응 (%)",
                                 zeroline=False, gridcolor="#F0F0EC"),
                      yaxis=dict(autorange="reversed"), plot_bgcolor="#FFFFFF")
    st.plotly_chart(fig, width="stretch", key=key,
                    alt=f"{name} 공시별 반응을 실적 방향별로 나눈 점 그림")


def _pc(x, d: int = 2) -> str:
    return "—" if x is None else f"{x * 100:+.{d}f}%"


def next_questions(a: dict) -> list:
    """후속 질문 3개(설계 02 화면). 버튼 글자 = 실제 질문(사이드바와 같은 말투). 숫자를 만들지 않는다."""
    corp, cat = a["corp_name"], a["category"]
    out = []
    if corp:
        if a["route"] != "재무위험":
            out.append(f"{corp} 재무 상태 어때?")
        if cat != "잠정실적":
            out.append(f"{corp} 실적 발표 나오면 주가 어땠어?")
        if not str(cat).startswith("자기주식"):
            out.append(f"{corp} 자사주 사들이면 주가 어땠어?")
        if cat:
            out.append(f"{cat} 공시 200개 기업 전체는 어땠어?")
    elif cat:
        out += [f"현대차 {cat} 공시 나오면 주가 어땠어?", f"삼성전자 {cat} 공시 나오면 주가 어땠어?",
                "공급계약 공시 나오면 주가 어땠어?" if cat != "공급계약 체결" else "자사주 사들이면 주가 어땠어?"]
    return list(dict.fromkeys(out))[:3]


def _source_link(receipt: str, source: dict) -> None:
    title = source.get("report_nm") or "공시 원문"
    title = re.sub(r"[\[\]\n|]", " ", str(title))
    date = re.match(r"^20\d{2}-\d{2}-\d{2}", str(source.get("rcept_dt") or ""))
    st.markdown(f"[DART 원문 · {title}]({DART_URL.format(rcept_no=receipt)})"
                + (f" · {date[0]}" if date else ""))


def render(a: dict, slot: int, *, detailed: bool) -> None:
    """근거 숫자와 질문 범위를 먼저 배치하고, 설명과 연구용 자료는 펼쳐 볼 수 있게 한다."""
    import pandas as pd

    is_reaction = a["route"] in ("이벤트반응", "거절") and bool(a["category"])
    if a["refused"]:
        text = ("투자 판단·주가 예측은 답변하지 않습니다. 아래에서 과거 사례를 볼 수 있어요."
                if is_reaction else a["text"])
        st.info(text, icon=":material/info:")
    if a["term"]:
        st.subheader(a["term"], anchor=False)
    if a["summary"]:
        st.markdown(f'<div class="gs-summary">{escape(a["summary"])}</div>', unsafe_allow_html=True)
    elif not a["refused"] and a["text"]:
        st.write(a["text"])
    if a["note"]:
        st.caption(a["note"])

    src = a["sources"]
    if src and a["route"] in ("사실조회", "재무위험", "확인불가"):
        first = next(iter(src))
        if a["route"] == "재무위험":
            first = next(reversed(src))
        _source_link(first, src[first])
    if a["plain_explanation"]:
        with st.expander("AI 용어 해설", expanded=detailed, icon=":material/auto_awesome:"):
            st.text(a["plain_explanation"])

    if is_reaction and a["n_calc"]:
        fs, cases, name = a["firm_summary"], a["firm_cases"], a["corp_name"]
        st.caption(REACTION_NOTE)
        if a["earnings_review"]:
            st.caption("일부 잠정실적의 영업이익 증감을 원문과 대조하고 있어요.")
        if fs.get("n"):
            section("기업 사례", f"{name}의 {a['category']} 공시",
                    tuple(filter(None, (a["firm_dates"], "접수일 기준", a["period_label"]))))
            cards(card("코스피보다 나았던 경우", f"{fs['up']}번", f"{fs['n']}번 중 {fs['up_pct']}%", "up"),
                  card("코스피와 같거나 낮았던 경우", f"{fs['down']}번", f"{fs['n']}번 중 {fs['down_pct']}%", "down"),
                  card("가운데 값 (코스피 대비)", _pc(fs["median"]), "보정 반응", tone_of(fs["median"])))
            gauge(fs["up_pct"], fs["down_pct"])
            if fs["n"] < 30:
                st.info("기업 사례가 30건 미만이에요. 숫자는 이 기업에서 관찰한 과거 사례에 한해 읽어 주세요.")
            has_earn = any(c.get("earn_short") for c in cases)
            df = pd.DataFrame([{"접수일": c.get("filing_date") or None, "반응 기준 거래일": c["event_date"],
                                "공시": c["title"],
                                **({"영업이익 (전년 동기 대비)": c.get("earn_short") or None} if has_earn else {}),
                                "보정 반응 (%)": None if c["car"] is None else round(c["car"] * 100, 2),
                                "보정 전 코스피 대비 (%)": None if c["car_obs"] is None else round(c["car_obs"] * 100, 2),
                                "원문": c["url"]} for c in cases])
            with st.expander("기업 사례와 DART 원문", expanded=detailed, icon=":material/table_rows:"):
                st.dataframe(color_pct(df, ["보정 반응 (%)", "보정 전 코스피 대비 (%)"]), hide_index=True,
                             width="stretch", key=f"firm_tbl_{slot}", height=min(360, 35 * (len(df) + 1) + 3),
                             column_config={"원문": st.column_config.LinkColumn(display_text="DART에서 보기"),
                                            "보정 반응 (%)": st.column_config.NumberColumn(format="%+.2f"),
                                            "보정 전 코스피 대비 (%)": st.column_config.NumberColumn(format="%+.2f")})
                if any(c.get("earn_filled") for c in cases):
                    st.caption("일부 영업이익 증감은 1년 전 공시 금액과 비교했어요.")
                pattern_chart(cases, fs, name=name, key=f"pattern_{slot}")

        section("전체 표본", "200개 기업 전체와 비교" if fs.get("n") else f"{a['category']} 공시의 과거 반응",
                tuple(filter(None, (a["case_dates"], "접수일 기준", a["period_label"]))))
        if fs.get("n") and a["n_calc"] >= 30:
            st.caption(f"전체 {a['n_calc']:,}건 · 코스피 대비 보정 반응의 가운데 값 {_pc(a['median_car'])}")
        elif not fs.get("n"):
            up = a["pos_ratio"]
            median = a["median_car"]
            if a["n_calc"] >= 30:
                cards(card("전체 사례 수", f"{a['n_calc']:,}건"),
                      card("가운데 값 (코스피 대비)", _pc(median), "보정 반응", tone_of(median)),
                      card("코스피보다 나았던 비율", f"{up:.0%}", "보정 반응이 플러스였던 사례"))
                gauge(round(up * 100), 100 - round(up * 100))
                st.caption(f"가운데 80%의 보정 반응이 {_pc(a['p10'])}에서 {_pc(a['p90'])} 사이였어요.")
                with st.expander("반응 분포 그래프", expanded=detailed):
                    histogram(a["cars"], median=median, label=a["category"] or "", key=f"hist_{slot}")
            else:
                st.info(f"전체 사례 {a['n_calc']:,}건. 30건 미만이어서 범위를 요약하기 어려워요.")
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
        st.caption(FOOT)

    if a["ratios"]:
        section("보고서 기준 재무비율", f"{a['ratio_year']}년 {a['ratio_period']}")
        cards(*(card(k, f"{v:,.1f}%") for k, v in a["ratios"].items()))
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
    if src and a["route"] == "사실조회" and len(src) > 1:
        with st.expander("관련 DART 원문", expanded=detailed):
            for rn, entry in src.items():
                _source_link(rn, entry)

    if a["checks"] or a["stats_block"] or a["basis_block"]:
        with st.expander("계산 기준과 확인할 점", expanded=detailed, icon=":material/info:"):
            for item in a["checks"]:
                st.markdown(f"- {item}")
            if a["stats_block"]:
                st.text(a["stats_block"])
            if a["basis_block"]:
                st.text(a["basis_block"])

    nq = next_questions(a)
    if nq:
        with st.expander("이어서 물어보기"):
            for i, q in enumerate(nq):
                if st.button(q, key=f"next_{slot}_{i}", width="stretch"):
                    st.session_state.pending = q


# ── 화면 ────────────────────────────────────────────────────────────────────
st.markdown(CSS, unsafe_allow_html=True)
st.title("공시그널", anchor=False)
st.caption("공시 원문, 과거 주가 반응, 기업 재무비율")

with st.sidebar:
    st.subheader("예시 질문", anchor=False)
    for q in EXAMPLES:
        if st.button(q, width="stretch", key=f"ex_{q}"):
            st.session_state.pending = q
    with st.expander("데이터 범위"):
        st.markdown("- **2026년 10월 30일** 자료 기준\n"
                    "- 코스피 시총 상위 **200개** 비금융 기업\n"
                    "- 재무비율은 그중 195개 기업의 연간·상반기 보고서")

st.session_state.setdefault("messages", [])
st.session_state.setdefault("pending", None)
if not st.session_state.messages:
    st.markdown("#### 무엇을 확인하고 싶으세요?")
    st.caption("기업 이름과 공시 유형을 함께 쓰면 해당 기업의 사례부터 볼 수 있어요. ‘유상증자가 뭐야?’처럼 용어도 물어보세요.")
    for i, col in enumerate(st.columns(2)):
        for q in EXAMPLES[i * 2:i * 2 + 2]:
            if col.button(q, width="stretch", key=f"home_{q}"):
                st.session_state.pending = q

with (st.bottom if hasattr(st, "bottom") else st.container()):
    detailed = st.segmented_control("설명 수준", ["간단히", "자세히"], default="간단히",
                                  key="answer_detail", label_visibility="collapsed") == "자세히"
    typed = st.chat_input(f"예: {EXAMPLES[1]}")

for slot, m in enumerate(st.session_state.messages):
    with st.chat_message(m["role"]):
        if m["role"] == "user":
            st.write(m["content"])
        else:
            if m.get("context"):
                st.caption(f"{m['context']} 기준으로 확인했어요.")
            render(m["answer"], slot, detailed=detailed)

prompt = typed or st.session_state.pending
st.session_state.pending = None
if prompt:
    previous = next((m["answer"]["corp_name"] for m in reversed(st.session_state.messages)
                     if m["role"] == "assistant" and m["answer"]["corp_name"]), None)
    target = re.match(r"^(?:그럼\s+)?(?:그|이)\s*(?:회사|기업)(?:의|는|은|이|가)?\s*(.+)$", prompt)
    query = f"{previous} {target[1]}" if previous and target else prompt
    st.session_state.messages.append({"role": "user", "content": prompt})
    with st.chat_message("user"):
        st.write(prompt)
    with st.chat_message("assistant"):
        with st.spinner("관련 공시와 분석 결과를 확인하고 있어요."):
            try:
                a = ask(query)
            except Exception:
                LOG.exception("공시 에이전트 답변 실패")
                a = None
        if a is None:
            st.error("지금은 답변을 불러오기 어려워요. 잠시 후 다시 시도해 주세요.")
        else:
            if query != prompt:
                st.caption(f"{previous} 기준으로 확인했어요.")
            render(a, len(st.session_state.messages), detailed=detailed)
            st.session_state.messages.append({"role": "assistant", "answer": a,
                                              "context": previous if query != prompt else None})
            st.rerun()
