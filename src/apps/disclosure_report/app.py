"""공시선례 Streamlit 진입점 — 금융 지식이 없는 사람도 바로 읽을 수 있게 (2026-11-23 개편).

이 화면이 답하는 질문
  - "이런 공시가 나왔을 때 주가는 어땠나?"를 전문 용어 없이, 첫 줄에서 바로 답하는가?

화면 원칙
  1. **첫 줄이 답이다.** 질문에 대한 답(코스피보다 앞섰나·뒤처졌나, 몇 %)을 먼저, 주의 문구는 맨 아래 한 줄
  2. **말은 쉽게, 숫자는 그대로.** CAR·%p·시장모형·[0,+1] 같은 말은 '숫자 자세히 보기'에만. 숫자는
     `final_agent`가 돌려준 값을 그대로 쓴다(이 화면은 계산하지 않는다 — 철칙 2)
  3. **색은 뜻이 있을 때만.** 빨강 = 코스피보다 앞섬, 파랑 = 뒤처짐(한국 증시 관례) + ▲▼. 브랜드 색(남보라)은
     버튼·강조에만 쓰고 숫자에는 쓰지 않는다
  4. **판단하지 않는다.** 좋다·나쁘다, 사라·팔라는 말하지 않는다(철칙 4). 첫 화면 예시도 판단을 묻지 않는다

띄우기:  streamlit run src/apps/disclosure_report/app.py   (리포 맨 위에서 — .streamlit/config.toml을 읽는다)
"""
from __future__ import annotations

import logging
import re
import sys
from html import escape
from pathlib import Path

import streamlit as st

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
for d in (REPO / "src" / "agent", REPO / "src" / "analysis"):
    if str(d) not in sys.path:
        sys.path.insert(0, str(d))

import final_agent as A  # noqa: E402

LOG = logging.getLogger(__name__)
DART_URL = "https://dart.fss.or.kr/dsaf001/main.do?rcpNo={rcept_no}"

# ── 이름 — 바꾸려면 이 두 줄만 ───────────────────────────────────────────────────
BRAND = "공시선례"
TAGLINE = "이런 공시가 나왔을 때, 주가는 어땠을까?"
INTRO = ("과거에 같은 종류의 공시가 나온 뒤 주가가 코스피보다 앞섰는지 뒤처졌는지, "
         "실제 공시 원문과 함께 보여 드려요.")
SCOPE = "코스피 200개 기업(금융사 제외) · 2026년 10월 30일까지 공시"
DISCLAIMER = "지난 사례를 정리한 것이에요 · 앞으로의 주가를 알려 주지 않아요 · 투자 권유가 아니에요"

# 첫 화면 — 할 수 있는 일 3가지와 예시. 판단(호재·악재)을 묻는 예시는 두지 않는다
STARTERS = (
    ("📈", "공시 뒤 주가", "같은 종류 공시가 나온 뒤 주가가 어땠는지",
     ("공급계약 공시 뒤 주가가 어땠어?", "현대차 실적 발표 뒤 주가가 어떻게 움직였어?")),
    ("📄", "한 기업의 공시", "공시에 적힌 금액·날짜와 그 뒤 주가",
     ("한화시스템 2026-04-20 공급계약 금액과 종료일 알려줘", "삼성전자 최근 공시 뒤 주가는 어땠어?")),
    ("💬", "어려운 말", "공시·주식 용어를 쉬운 말로",
     ("자사주가 뭐예요?", "유상증자가 뭐예요?")),
)
STEPS = ("공시 찾기", "그 뒤 주가를 코스피와 비교", "과거 비슷한 공시와 견주기")

# 색 — workspace.css의 변수와 같은 값
INK, SUB, UP, DOWN, BRAND_C, LINE = "#191F28", "#4E5968", "#E5383B", "#2563EB", "#4F46E5", "#E5E8EB"
CSS = (HERE / "workspace.css").read_text(encoding="utf-8")

# 거래일 구간 → 쉬운 말. 연구용 표기([0,+1] 등)는 '숫자 자세히 보기'에만 둔다
WIN_WORDS = {"[0,+1]": "공시 당일~다음 날", "[-1,+1]": "공시 전날~다음 날",
             "[0,+5]": "공시 후 일주일", "[-5,+5]": "공시 앞뒤 일주일"}
MAIN_WINDOW = "[0,+1]"
FLAT = 0.005            # 가운데 값이 ±0.5% 안이면 '코스피와 비슷'이라고 말한다(표시 규칙, 계산 아님)


# ── 말 만들기 (표시만 — 숫자는 받은 값 그대로) ────────────────────────────────────
def pct(x, d: int = 1) -> str:
    return "—" if x is None else f"{x * 100:+.{d}f}%"


def tone_of(x) -> str | None:
    if x is None:
        return None
    return "up" if x > 0 else "down" if x < 0 else None


def versus(x) -> str:
    """코스피 대비 값 → '코스피보다 1.1% 앞섰어요' 같은 말."""
    if x is None:
        return "값이 없어요"
    if x == 0:
        return "코스피와 똑같이 움직였어요"
    return f"코스피보다 {abs(x) * 100:.1f}% {'앞섰어요' if x > 0 else '뒤처졌어요'}"


def win_word(w: str | None) -> str:
    return WIN_WORDS.get(w or "", "공시 뒤 며칠")


# ── 화면 조각 ──────────────────────────────────────────────────────────────────
def html(s: str) -> None:
    st.markdown(s, unsafe_allow_html=True)


def headline(text: str) -> None:
    html(f'<div class="gs-answer">{escape(text)}</div>')


def stat(label: str, value: str, sub: str = "", tone: str | None = None) -> str:
    arrow = {"up": "▲ ", "down": "▼ "}.get(tone, "")
    cls = f" {tone}" if tone else ""
    sub_html = f'<div class="sub">{escape(sub)}</div>' if sub else ""
    return (f'<div class="gs-stat{cls}"><div class="lab">{escape(label)}</div>'
            f'<div class="val">{arrow}{escape(value)}</div>{sub_html}</div>')


def stats_row(*items: str) -> None:
    html('<div class="gs-stats">' + "".join(items) + "</div>")


def split_bar(up_share: float) -> None:
    """앞선 비율 대 뒤처진 비율 막대 — 숫자 대신 길이로 먼저 보이게."""
    up = round(up_share * 100)
    html(f'<div class="gs-split" role="img" aria-label="코스피보다 앞섬 {up}%, 뒤처짐 {100 - up}%">'
         f'<div class="u" style="width:{up}%">{up}%</div><div class="d" style="width:{100 - up}%">{100 - up}%</div></div>'
         '<div class="gs-split-lab"><span>▲ 코스피보다 앞섬</span><span>뒤처짐 ▼</span></div>')


def subject(title: str, meta: str = "") -> None:
    html(f'<div class="gs-subject">{escape(title)}</div>' + (f'<div class="gs-meta">{escape(meta)}</div>' if meta else ""))


def dart_link(receipt: str, title: str = "", date: str = "") -> None:
    label = re.sub(r"[\[\]\n|]", " ", title or "공시 원문").strip() + (f" · {date}" if date else "")
    st.markdown(f"📎 공시 원문 보기 · [{label}]({DART_URL.format(rcept_no=receipt)})")


def note(text: str) -> None:
    if text:
        html(f'<div class="gs-note">{escape(text)}</div>')


def color_pct(df, cols):
    def f(v):
        try:
            return f"color: {UP}" if v > 0 else f"color: {DOWN}" if v < 0 else ""
        except TypeError:
            return ""
    return df.style.map(f, subset=cols)


def queue_question(question: str) -> None:
    st.session_state.pending = question


def clear_chat() -> None:
    st.session_state.final_messages = []
    st.session_state.pending = None


# ── 그림 ──────────────────────────────────────────────────────────────────────
def histogram(cars: list, *, median: float | None, label: str, key: str):
    """과거 사례 분포 — 자세히 보기 안에서만. 0보다 크면 빨강, 작으면 파랑."""
    import plotly.graph_objects as go
    vals = [c * 100 for c in cars]
    lo, hi = min(vals), max(vals)
    bins = dict(start=lo, end=hi, size=(hi - lo) / 40 or 1)
    fig = go.Figure()
    for sel, color in (([v for v in vals if v > 0], UP), ([v for v in vals if v <= 0], DOWN)):
        fig.add_histogram(x=sel, xbins=bins, marker_color=color, marker_line_width=0, opacity=.8,
                          hovertemplate="코스피 대비 %{x:.1f}%<br>%{y}건<extra></extra>")
    fig.add_vline(x=0, line_dash="dot", line_width=1, line_color="#8B95A1")
    if median is not None:
        fig.add_vline(x=median * 100, line_width=2, line_color=INK,
                      annotation_text=f"가운데 {median * 100:+.1f}%", annotation_position="top right")
    fig.update_layout(barmode="overlay", height=260, margin=dict(l=8, r=8, t=26, b=8), showlegend=False,
                      xaxis_title="코스피 대비 (%)", yaxis_title="공시 수", bargap=.03,
                      plot_bgcolor="white", font=dict(family="Pretendard, Noto Sans KR", color=SUB))
    st.plotly_chart(fig, width="stretch", key=key, alt=f"{label} 과거 사례 {len(cars)}건의 분포")


def windows_chart(rows: list[dict], key: str):
    """같은 공시를 여러 기간으로 본 값 — 자세히 보기 안에서만."""
    import plotly.graph_objects as go
    fig = go.Figure()
    for col, name, color in (("same", "공시 당일부터 셈", BRAND_C), ("next", "다음 날부터 셈", "#A5B4FC")):
        fig.add_bar(name=name, x=[win_word(r["window"]) for r in rows],
                    y=[None if r[col] is None else r[col] * 100 for r in rows], marker_color=color,
                    hovertemplate="%{y:+.2f}%<extra></extra>", texttemplate="%{y:+.1f}", textposition="outside")
    fig.update_layout(barmode="group", height=250, margin=dict(l=8, r=8, t=8, b=8), plot_bgcolor="white",
                      legend=dict(orientation="h", y=1.15), yaxis_title="코스피 대비 (%)",
                      font=dict(family="Pretendard, Noto Sans KR", color=SUB))
    st.plotly_chart(fig, width="stretch", key=key, alt="같은 공시를 기간별로 본 코스피 대비 반응")


# ── 답변 종류별 ────────────────────────────────────────────────────────────────
def _research(a, *, detailed: bool, slot: int, extra=None) -> None:
    """연구용 원래 표현 — 숫자 자세히 보기. 판정·용어는 여기에만."""
    with st.expander("숫자 자세히 보기 (연구용 표현)", expanded=detailed, icon=":material/query_stats:"):
        if a.summary:
            st.markdown(a.summary)
        if a.note:
            st.caption(a.note)
        if extra:
            extra()


def _distribution(a, result: dict, slot: int, *, detailed: bool) -> None:
    s, label, w = result["stat"], result["label"], result["window"]
    if s["n"] < A.MIN_CASES:
        headline(f"'{label}' 공시는 비교할 과거 사례가 {s['n']}건뿐이라, 보통 어땠다고 말하기 어려워요.")
        note(f"사례가 {A.MIN_CASES}건 이상일 때만 경향을 보여 드려요.")
    else:
        flat = abs(s["median"]) < FLAT
        trend = ("보통은 코스피와 비슷하게 움직였어요" if flat else
                 f"보통은 코스피보다 {abs(s['median']) * 100:.1f}% {'앞섰어요' if s['median'] > 0 else '뒤처졌어요'}")
        headline(f"과거 '{label}' 공시 {s['n']:,}건을 보면, {win_word(w)} 주가는 {trend}.")
        stats_row(stat("코스피보다 앞선 공시", f"{s['positive'] * 100:.0f}%", f"{s['n']:,}건 중", "up"),
                  stat("뒤처진 공시", f"{(1 - s['positive']) * 100:.0f}%", f"{s['n']:,}건 중", "down"),
                  stat("보통(가운데)", pct(s["median"]), "절반은 이보다 높았어요", tone_of(s["median"])))
        split_bar(s["positive"])
        note(f"10건 중 8건은 코스피 대비 {pct(s['lo'])} ~ {pct(s['hi'])} 사이였어요. "
             "같은 종류의 공시라도 결과가 많이 달라요.")

    def extra():
        if s["n"] >= A.MIN_CASES:
            stats_row(stat("CAR 계산 가능", f"{s['n']:,}건", f"선별 공시 {result['total']:,}건 중"),
                      stat("가운데 값", f"{s['median'] * 100:+.2f}%p", "방향을 포함한 시장모형 CAR"),
                      stat("보통 반응 크기", f"{s['magnitude'] * 100:.2f}%p", "방향을 빼고 본 가운데 값"),
                      stat("플러스였던 공시", f"{s['positive']:.1%}", "CAR가 0보다 큰 비율"))
            histogram(result["cars"], median=s["median"], label=label, key=f"hist_{slot}")
        same, nxt = result["paired"]
        if same["n"] >= A.MIN_CASES:
            st.caption(f"사건일을 다음 거래일로 바꾸면 — 두 기준에서 모두 CAR가 있는 같은 공시 {same['n']:,}건")
            st.dataframe([{"사건일 기준": day, "가운데 값 (%p)": round(item["median"] * 100, 2),
                           "플러스 비율 (%)": round(item["positive"] * 100, 1)}
                          for day, item in zip(("접수 당일 또는 이후 첫 거래일", "접수일 다음 거래일"), (same, nxt))],
                         hide_index=True, width="stretch", key=f"timing_{slot}")
        st.caption(f"접수 {result['dates'][0]} ~ {result['dates'][1]} · CAR {w} 거래일")
    _research(a, detailed=detailed, slot=slot, extra=extra)
    with st.expander("최근 사례와 공시 원문", expanded=detailed, icon=":material/list_alt:"):
        _filings_table(result["rows"], slot)


def _filings_table(rows: list[dict], slot: int, *, simple: bool = False) -> None:
    import pandas as pd

    frame = pd.DataFrame(rows)
    if simple and not frame.empty:
        keep = {"접수일": "날짜", "공시": "공시", "당일 기준 CAR (%p)": "코스피 대비 (%)", "원문": "원문"}
        frame = frame[[c for c in keep if c in frame]].rename(columns=keep)
    nums = [c for c in frame if c.endswith("(%p)") or c.endswith("(%)")]
    styled = color_pct(frame, nums) if nums else frame
    st.dataframe(styled, hide_index=True, width="stretch", key=f"filings_{slot}{'_s' if simple else ''}",
                 column_config={"원문": st.column_config.LinkColumn(display_text="열기"),
                                **{c: st.column_config.NumberColumn(format="%+.2f") for c in nums}})


def _filings(a, result: dict, stats: dict, slot: int, *, detailed: bool) -> None:
    rows, focus = result.get("rows") or [], result.get("focus") or []
    first = rows[0] if rows else {}
    corp = stats.get("corp_name") or first.get("기업명") or ""
    main = next((r for r in focus if r["window"] == MAIN_WINDOW), None)
    title, date = first.get("공시", ""), first.get("접수일", "")
    if main and main.get("same") is not None:
        headline(f"{corp}의 {date} '{title}' 공시 뒤, {win_word(MAIN_WINDOW)} 주가는 {versus(main['same'])}")
    else:
        headline(f"{corp}의 공시 {len(rows)}건을 찾았어요." if rows else (a.summary or a.text))
    if focus:
        subject(f"{corp} · {title}", date)
        order = [w for w in ("[-1,+1]", "[0,+1]", "[0,+5]", "[-5,+5]") if any(r["window"] == w for r in focus)]
        by = {r["window"]: r for r in focus}
        stats_row(*(stat(win_word(w), pct(by[w]["same"]), "코스피 대비", tone_of(by[w]["same"])) for w in order))
        others = re.search(r"다른 공시도 (\d+)건", a.note or "")
        if others:
            note(f"그날 {corp}는 공시를 {others[1]}건 더 냈어요. 그래서 이 움직임이 이 공시 하나 때문이라고 보기는 어려워요.")
        src = result.get("focus_source") or {}
        if src.get("rcept_no"):
            dart_link(src["rcept_no"], src.get("report_nm") or title, str(src.get("rcept_dt") or date)[:10])
    if rows:
        html(f'<div class="gs-h4">{escape(corp)}의 다른 공시</div>')
        _filings_table(rows, slot, simple=True)

    def extra():
        if focus:
            windows_chart(focus, key=f"windows_{slot}")
            st.caption("공시 목록 첫 건의 CAR예요. 같은 공시를 두 사건일 기준에서 관측했습니다. "
                       "구간: " + " · ".join(f"{r['window']} {r['same'] * 100 if r['same'] is not None else float('nan'):+.2f}%p"
                                            for r in focus))
        if rows:
            _filings_table(rows, slot)
    _research(a, detailed=detailed, slot=slot, extra=extra)


def _contract_comparison(a, result: dict, slot: int, *, detailed: bool) -> None:
    rows = result["table"]
    if len(rows) == 2:
        small, big = rows
        headline(f"매출에 비해 큰 계약 공시는 {big['플러스 비율 (%)']:.0f}%, 작은 계약 공시는 "
                 f"{small['플러스 비율 (%)']:.0f}%가 공시 뒤 코스피보다 앞섰어요.")
        stats_row(*(stat(f"{name} 계약 ({r['매출 대비 비율 구간']})", f"{r['플러스 비율 (%)']:.0f}%",
                         f"{r['유효 공시']:,}건 중 코스피보다 앞섬 · 보통 {r['CAR 가운데 값 (%p)']:+.1f}%")
                    for name, r in (("작은", small), ("큰", big))))
    else:
        headline(a.summary or a.text)
    note("계약 금액을 그 회사의 최근 매출과 비교해 크고 작음을 나눴어요. 규모가 주가 차이의 원인이라고 단정할 수는 없어요.")
    _research(a, detailed=detailed, slot=slot,
              extra=lambda: st.dataframe(rows, hide_index=True, width="stretch", key=f"contract_stats_{slot}"))


def _parsed_case(case: dict, slot: int, *, detailed: bool, selected: bool) -> None:
    subject(case["title"], " · ".join(x for x in (case["date"], case["group"]) if x))
    dart_link(case["receipt"], case["title"], case["date"])
    if case["label_review"]:
        note("이 공시는 종류 분류를 다시 확인하고 있어요.")
    rows = case["rows"] if selected or detailed else (case["core"] or case["rows"])[:6]
    short = [r for r in rows if r["unit"] or len(r["값"]) <= 80]
    if short:
        html('<div class="gs-facts">' + "".join(
            f'<div><b>{escape(r["항목"])}</b>{escape(r["값"])}'
            + (f' <span>({escape(r["범위"])})</span>' if r["범위"] else "") + "</div>" for r in short) + "</div>")
    elif not rows:
        note("이 공시에서 읽어 낸 항목이 없어요. 원문에서 확인해 주세요.")
    long = [r for r in rows if not r["unit"] and len(r["값"]) > 80]
    if long:
        with st.expander("공시 설명 펼쳐 보기", expanded=selected or detailed):
            for r in long:
                st.caption(" · ".join(filter(None, (r["항목"], r["범위"]))))
                html(f'<div class="gs-excerpt">{escape(r["값"])}</div>')
    if case["termination"]:
        note("계약 해지 공시예요. 표시된 금액은 새 계약이 아니라 해지된 금액이에요.")
    if case["contract"]:
        with st.expander("공급계약 보조 지표", expanded=detailed):
            st.dataframe(case["contract"], hide_index=True, width="stretch", key=f"contract_{slot}")
    if case["rows"]:
        with st.expander("항목별 원문 위치", expanded=detailed):
            evidence = []
            for row in case["rows"]:
                src = row["evidence"]
                where = " · ".join(f"{n} {src[k]}" for k, n in (("table", "표"), ("row", "행"), ("column", "열"))
                                   if src.get(k) not in (None, ""))
                evidence.append({"항목": row["항목"], "값": row["값"], "범위": row["범위"], "원문 위치": where,
                                 "근거 키": src.get("field_key", "")})
            st.dataframe(evidence, hide_index=True, width="stretch", key=f"parsed_sources_{slot}")


def _counts(a, table: list[dict], slot: int, *, detailed: bool) -> None:
    """공시 건수 — 문장을 쉽게, 연도가 여럿이면 막대로."""
    text = re.sub(r"^최종 공시 목록\s*·\s*", "", a.summary or a.text or "")
    m = re.match(r"^(.*?)에서 ([\d,]+)건을 확인했어요\.?$", text)
    headline(f"{m[1]} 공시는 모두 {m[2]}건이에요." if m else text)
    if len(table) > 1 and {"접수 연도", "공시 수"} <= set(table[0]):
        import plotly.graph_objects as go
        fig = go.Figure(go.Bar(x=[str(r["접수 연도"]) for r in table], y=[r["공시 수"] for r in table],
                               marker_color=BRAND_C, text=[f"{r['공시 수']:,}" for r in table], textposition="outside"))
        fig.update_layout(height=230, margin=dict(l=8, r=8, t=18, b=8), plot_bgcolor="white", yaxis_title="공시 수",
                          font=dict(family="Pretendard, Noto Sans KR", color=SUB))
        st.plotly_chart(fig, width="stretch", key=f"counts_chart_{slot}")
    _research(a, detailed=detailed, slot=slot,
              extra=lambda: st.dataframe(table, hide_index=True, width="stretch", key=f"counts_{slot}"))


def _refusal(a, stats: dict, slot: int) -> None:
    html('<div class="gs-refuse"><b>이 질문에는 답하지 않아요</b>'
         f'<div>{escape(a.text or "주가를 예측하거나 사고팔 시점을 말하지 않아요.")}</div></div>')
    corp = stats.get("corp_name")
    ideas = stats.get("followups") or ([f"{corp} 최근 공시 뒤 주가는 어땠어?"] if corp else
                                       ["공급계약 공시 뒤 주가가 어땠어?"])
    note("대신 지난 공시 뒤 주가가 어땠는지는 보여 드릴 수 있어요.")
    for i, q in enumerate(ideas[:2]):
        st.button(f"→ {q}", key=f"refuse_{slot}_{i}", on_click=queue_question, args=(q,))


def render(a, slot: int, *, detailed: bool) -> None:
    stats = a.stats or {}
    result = stats.get("final_result")
    if a.kind == "거절":
        _refusal(a, stats, slot)
        return
    if stats.get("setup_required"):
        headline(a.summary or a.text)
        st.code(A.COMMAND, language="bash")
        return
    if stats.get("term"):
        html(f'<div class="gs-term-title">{escape(stats["term"])}</div>')
    if result and result["kind"] == "distribution":
        _distribution(a, result, slot, detailed=detailed)
    elif result and result["kind"] == "contract_comparison":
        _contract_comparison(a, result, slot, detailed=detailed)
    elif result and result["kind"] == "parsed":
        headline(a.summary or a.text)
        _parsed_case(result["case"], slot, detailed=detailed, selected=True)
        if reaction := result["reaction"]:
            with st.expander("같은 공시의 시장 반응", expanded=True, icon=":material/show_chart:"):
                main = reaction.get("same")
                html(f'<div class="gs-h4">이 공시 뒤 주가: {escape(versus(main))}</div>')
                stats_row(*(stat(lab, pct(reaction[m]) if reaction[m] is not None else "자료 없음",
                                 f"{win_word(reaction['window'])} · 코스피 대비", tone_of(reaction[m]))
                            for lab, m in (("공시 당일부터 셈", "same"), ("다음 날부터 셈", "next"))))
                st.caption("연구용: " + " · ".join(f"{lab} {reaction[m] * 100:+.2f}%p" for lab, m in
                                                  (("당일 기준", "same"), ("다음 거래일 기준", "next")) if reaction[m] is not None)
                           + f" (시장모형 CAR {reaction['window']}). " + A.METHOD_NOTE)
    elif result and result.get("kind") == "filings":
        _filings(a, result, stats, slot, detailed=detailed)
    elif result:
        headline(a.summary or a.text)
        if parsed := stats.get("parsed_case"):
            _parsed_case(parsed, slot, detailed=detailed, selected=False)
        subject(result.get("label", ""))
        if result.get("rows"):
            _filings_table(result["rows"], slot)
    elif stats.get("table"):
        _counts(a, stats["table"], slot, detailed=detailed)
    else:
        headline(a.summary or a.text)
        if a.note:
            note(a.note)
        for source in a.evidence[:3]:
            dart_link(source["rcept_no"], source.get("report_nm", ""), str(source.get("rcept_dt") or "")[:10])
    if stats.get("glossary_examples"):
        with st.expander("예시로 이해하기", expanded=detailed):
            for term, example in stats["glossary_examples"]:
                st.caption(term)
                st.markdown(example)


# ── 화면 ──────────────────────────────────────────────────────────────────────
def _landing() -> None:
    steps = "".join(f'<span><i>{i}</i>{escape(s)}</span>' for i, s in enumerate(STEPS, 1))
    html(f'<div class="gs-hero"><div class="gs-logo">{escape(BRAND)}</div>'
         f'<h1>{escape(TAGLINE)}</h1><p>{escape(INTRO)}</p>'
         f'<div class="gs-steps">{steps}</div><div class="gs-scope">{escape(SCOPE)}</div></div>')


def _starters() -> None:
    html('<div class="gs-h4">이렇게 물어보세요</div>')
    for col, (icon, title, desc, qs) in zip(st.columns(3), STARTERS):
        with col.container(border=True):
            html(f'<div class="gs-cat"><span>{icon}</span><b>{escape(title)}</b><small>{escape(desc)}</small></div>')
            for i, q in enumerate(qs):
                st.button(q, width="stretch", key=f"start_{title}_{i}", on_click=queue_question, args=(q,))


def run() -> None:
    html(f"<style>{CSS}</style>")
    # 브라우저 자동 번역 막기 — Streamlit 페이지는 lang="en"이라 Chrome이 한국어를 '번역'해 문장을 망가뜨렸다
    st.html("<script>const d=document.documentElement;d.lang='ko';d.setAttribute('translate','no');"
            "d.classList.add('notranslate');</script>", unsafe_allow_javascript=True)
    messages = st.session_state.setdefault("final_messages", [])
    st.session_state.setdefault("pending", None)
    with st.sidebar:
        html(f'<div class="gs-side-brand">{escape(BRAND)}</div>')
        detailed = st.segmented_control("답변 보기", ["간단히", "자세히"], default="간단히", key="answer_detail",
                                        help="자세히: 표·원문 목록·연구용 숫자를 펼쳐 보여 줘요. 숫자는 같아요.") == "자세히"

    first_screen = not messages and not st.session_state.pending
    if first_screen:
        _landing()
        with st.container():                     # 컨테이너 안에 두면 입력창이 맨 아래가 아니라 첫 화면 가운데에 온다
            typed = st.chat_input("예: 삼성전자 최근 공시 뒤 주가는 어땠어?")
        html(f'<div class="gs-foot">{DISCLAIMER}</div>')
    else:
        with (st.bottom if hasattr(st, "bottom") else st.container()):
            html(f'<div class="gs-foot">{DISCLAIMER}</div>')
            typed = st.chat_input("궁금한 기업이나 공시를 물어보세요")

    prompt = typed or st.session_state.pending
    st.session_state.pending = None
    if prompt or messages:
        if not first_screen:
            html(f'<div class="gs-brand">{escape(BRAND)}<span>{escape(TAGLINE)}</span></div>')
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
        with st.spinner("공시를 찾고 주가와 비교하고 있어요…"):
            try:
                answer = A.answer(query)
            except Exception:
                LOG.exception("공시 에이전트 답변 실패")
                answer = None
        messages.append({"role": "assistant", "answer": answer, "context": context})
        if first_screen:
            st.rerun()                           # 첫 화면 배너를 걷고 대화 화면으로

    with st.sidebar:
        if messages:
            st.button("새 대화", width="stretch", on_click=clear_chat, icon=":material/add:")
        with st.expander("어떤 자료인가요?"):
            st.markdown("- **2026년 10월 30일**까지 접수된 공시\n"
                        "- 코스피 시가총액 상위 **200개** 기업(은행·보험 등 금융사 제외)\n"
                        "- '코스피 대비'는 같은 기간 코스피 지수와 비교한 주가 움직임이에요\n"
                        f"- [11개 유형 공시 파싱 자료]({A.parsed_source.REPOSITORY})\n"
                        f"- [최종자료들 Google Drive]({A.FOLDER_URL})")

    if not messages:
        error = A.readiness()
        if error:
            st.info(f"{error} 터미널에서 `{A.COMMAND}`를 실행해 주세요.")
        _starters()

    for slot, message in enumerate(messages):
        if message["role"] == "user":
            html(f'<div class="gs-q"><span>{escape(message["content"])}</span></div>')
            continue
        with st.container(border=True):
            if message["answer"] is None:
                st.error("지금은 답변을 불러오기 어려워요. 질문을 조금 바꿔 보거나 잠시 후 다시 시도해 주세요.")
            else:
                if message["context"]:
                    note(f"앞 질문의 {message['context']} 기준으로 확인했어요.")
                render(message["answer"], slot, detailed=detailed)
                trace = (message["answer"].stats or {}).get("think_trace")
                if trace:
                    with st.expander("어떻게 답을 만들었나요?", icon=":material/route:", expanded=False):
                        html('<div class="gs-trace">' + "".join(
                            f'<div><b>{escape(t["단계"])}</b>{escape(t["내용"])}</div>' for t in trace) + "</div>")
                        st.caption("규칙·자료·검사 단계가 남긴 기록이에요. AI가 쓴 문장이 아니라 같은 질문이면 같은 기록이 나와요.")


# 명시적 페이지 등록으로 이전 체크아웃에 남은 pages/도 메뉴에 추가되지 않는다.
st.set_page_config(page_title=BRAND, page_icon="📊", layout="wide")
st.navigation([st.Page(run, title=BRAND, default=True)], position="hidden").run()
