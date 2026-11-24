"""공시 EZ Streamlit 진입점 — 금융 지식이 없는 사람도 바로 읽을 수 있게 (2026-11-23 개편).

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

import base64
import os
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


def _fresh_modules() -> None:
    """배포 서버가 새 코드를 받아도 app.py만 다시 읽고 이미 올라간 에이전트 모듈(final_agent 등)은 옛 버전을 쓰는 일이 있다
    (2026-11-24: 'final_agent has no attribute continue_query'). 파일이 메모리의 모듈보다 새로우면 다시 읽는다."""
    import importlib
    agent_dir = REPO / "src" / "agent"
    stale = []
    for name, mod in list(sys.modules.items()):
        path = getattr(mod, "__file__", None)
        if not path or Path(path).parent != agent_dir:
            continue
        loaded = getattr(mod, "_loaded_mtime", None)
        mtime = Path(path).stat().st_mtime
        if loaded is None:
            mod._loaded_mtime = mtime
        elif mtime > loaded:
            stale.append(name)
    if stale or not hasattr(A, "continue_query"):
        for name in [n for n in stale if n != "final_agent"] + ["final_agent"]:
            if name in sys.modules:
                fresh = importlib.reload(sys.modules[name])
                fresh._loaded_mtime = Path(fresh.__file__).stat().st_mtime
        globals()["A"] = sys.modules["final_agent"]


_fresh_modules()

LOG = logging.getLogger(__name__)
DART_URL = "https://dart.fss.or.kr/dsaf001/main.do?rcpNo={rcept_no}"

# ── 이름 — 바꾸려면 이 두 줄만 ───────────────────────────────────────────────────
BRAND = "공시 EZ"
TAGLINE = "어려운 공시, 이지하게 읽다"            # 부제 — 제목보다 작게(.gs-subtitle)
INTRO = ("과거에 같은 종류의 공시가 나온 뒤 주가가 코스피보다 앞섰는지 뒤처졌는지, "
         "실제 공시 원문과 함께 보여 드려요.")
SCOPE = "코스피 200개 기업(금융사 제외) · 2026년 10월 30일까지 공시"
DISCLAIMER = "지난 사례를 정리한 것이에요 · 앞으로의 주가를 알려 주지 않아요 · 투자 권유가 아니에요"

# 첫 화면 — 할 수 있는 일 3가지와 예시. 판단(호재·악재)을 묻는 예시는 두지 않는다
STARTERS = (
    ("📈", "공시 뒤 주가", "같은 종류 공시가 나온 뒤 주가가 어땠는지",
     ("공급계약 공시 뒤 주가가 어땠어?", "공급계약 뒤 주가 반응은 얼마나 오래 갔어?")),
    ("📄", "한 기업의 공시", "공시에 적힌 금액·날짜와 그 뒤 주가",
     ("한화시스템 2026-04-20 공급계약 금액과 종료일 알려줘", "삼성전자 최근 공시 뒤 평소보다 크게 움직였어?")),
    ("💬", "어려운 말", "공시·주식 용어를 쉬운 말로",
     ("자사주가 뭐예요?", "유상증자가 뭐예요?")),
)
STEPS = ("공시 찾기", "그 뒤 주가를 코스피와 비교", "과거 비슷한 공시와 견주기")

# 색 — 라이트·다크 두 벌(2026-11-23 시안). 화면 글자·카드는 CSS 변수, 그래프는 아래 값을 직접 쓴다.
# 그래프 색은 **빨강(코스피보다 앞섬)·파랑(뒤처짐) 두 가지뿐** — 다른 색이 섞이면 뜻이 헷갈린다(사용자 피드백)
PALETTES = {
    "light": {"bg": "#F7F8FA", "surface": "#FFFFFF", "surface2": "#F3F5F8", "line": "#E5E8EC", "ink": "#111827",
              "sub": "#4B5563", "muted": "#9AA3AF", "brand": "#2F9E6E", "brand_soft": "#E7F5EE",
              "up": "#E5484D", "up_soft": "#FDECEC", "down": "#2F6FEB", "down_soft": "#EAF1FE",
              "grid": "#EEF0F3", "dot": "#DDE2E8", "warn_bg": "#FFF7E6", "warn_ink": "#7A4B00"},
    "dark": {"bg": "#0B1120", "surface": "#111A2B", "surface2": "#0F1727", "line": "#1F2A3D", "ink": "#E7ECF3",
             "sub": "#A6B1C2", "muted": "#6B778C", "brand": "#3DBE85", "brand_soft": "rgba(61,190,133,.14)",
             "up": "#F0525F", "up_soft": "rgba(240,82,95,.14)", "down": "#4A8BF5", "down_soft": "rgba(74,139,245,.14)",
             "grid": "#1C2638", "dot": "#162033", "warn_bg": "rgba(255,183,77,.12)", "warn_ink": "#FFCF8A"},
}
CSS = (HERE / "workspace.css").read_text(encoding="utf-8")


def mode() -> str:
    return st.session_state.get("ui_mode") or "light"


def P(key: str) -> str:
    return PALETTES[mode()][key]


def theme_vars(m: str) -> str:
    return ":root{" + "".join(f"--{k.replace('_', '-')}:{v};" for k, v in PALETTES[m].items()) + "}"


# 휴대폰(QR 시연)에서 Plotly 도구 막대(사진·확대 아이콘)가 범례·글자를 덮었다(2026-11-24) — 모든 그래프에서 끈다
PLOT_CONFIG = {"displayModeBar": False}


def style_fig(fig, **layout):
    """그래프 공통 — 배경 투명, 글자·격자는 지금 테마 색."""
    fig.update_layout(paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
                      font=dict(family="Pretendard, Noto Sans KR", color=P("sub")),
                      margin=dict(l=8, r=8, t=18, b=8), **layout)
    fig.update_xaxes(gridcolor=P("grid"), zerolinecolor=P("line"), linecolor=P("line"))
    fig.update_yaxes(gridcolor=P("grid"), zerolinecolor=P("muted"), linecolor=P("line"))
    return fig

# 거래일 구간 → 쉬운 말. 연구용 표기([0,+1] 등)는 '숫자 자세히 보기'에만 둔다
WIN_WORDS = {"[0,+1]": "공시 당일~다음 날", "[-1,+1]": "공시 전날~다음 날",
             "[0,+5]": "공시 후 일주일", "[-5,+5]": "공시 앞뒤 일주일", "[0,+20]": "공시 후 한 달"}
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
    # translate="no" — 브라우저 자동 번역이 한국어 문장을 망가뜨리지 않게(예: '나온 뒤 주가가' → '고장난 뒤에가')
    if s.lstrip().startswith("<style"):
        st.markdown(s, unsafe_allow_html=True)
    else:
        st.markdown(f'<div translate="no" class="notranslate">{s}</div>', unsafe_allow_html=True)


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


# ── 그림(데이터에서 바로) ─────────────────────────────────────────────────────────
# 색은 두 가지뿐: 빨강 = 코스피보다 앞섬, 파랑 = 뒤처짐(검증: dataviz validate_palette, 라이트·다크 모두 통과).
# 그 밖의 선·띠는 글자색·회색(중립). 그림마다 무엇을 읽으면 되는지 한 줄을 붙인다.
def waffle(up_share: float, n: int) -> None:
    """100칸 점 그림 — '같은 공시 100건이라면 몇 건이 코스피보다 앞섰나'. 비율을 가장 직관적으로."""
    up = round(up_share * 100)
    cells = "".join(f'<i class="{"u" if i < up else "d"}"></i>' for i in range(100))
    html(f'<div class="gs-waffle-wrap"><div class="gs-waffle" role="img" aria-label="100건 중 {up}건 앞섬, {100 - up}건 뒤처짐">'
         f'{cells}</div><div class="gs-waffle-txt"><b>같은 공시 100건이라면</b>'
         f'<span class="up">▲ {up}건</span>은 코스피보다 앞섰고<br><span class="down">▼ {100 - up}건</span>은 뒤처졌어요.'
         f'<small>실제 사례 {n:,}건을 100건으로 맞춘 비율이에요.</small></div></div>')


def path_chart(path: list[dict], key: str) -> None:
    """시간이 지나며 — 가운데 값 선과 절반의 공시가 들어간 범위(25~75%) 띠. 반응이 이어졌는지 사라졌는지를 본다."""
    import plotly.graph_objects as go
    x = [p["label"] for p in path]
    med = [p["median"] * 100 for p in path]
    fig = go.Figure()
    fig.add_scatter(x=x, y=[p["q75"] * 100 for p in path], mode="lines", line=dict(width=0), hoverinfo="skip", showlegend=False)
    fig.add_scatter(x=x, y=[p["q25"] * 100 for p in path], mode="lines", line=dict(width=0), fill="tonexty",
                    fillcolor=P("grid") if mode() == "light" else "rgba(166,177,194,.16)", hoverinfo="skip",
                    name="절반의 공시가 들어간 범위")
    fig.add_scatter(x=x, y=med, mode="lines+markers+text", name="가운데 값",
                    line=dict(color=P("ink"), width=2),
                    marker=dict(size=10, color=[P("up") if v > .05 else P("down") if v < -.05 else P("muted") for v in med],
                                line=dict(color=P("surface"), width=2)),
                    text=["" if p["n"] is None else f"{v:+.1f}%" for p, v in zip(path, med)], textposition="top center",
                    textfont=dict(color=P("ink"), size=12),
                    customdata=[[p["n"] or 0, (p.get("positive") or 0) * 100,
                                 p["q25"] * 100, p["q75"] * 100] for p in path],
                    hovertemplate="%{x}<br>가운데 %{y:+.1f}% · 범위 %{customdata[2]:+.1f}~%{customdata[3]:+.1f}%"
                                  "<br>앞선 비율 %{customdata[1]:.0f}% · %{customdata[0]}건<extra></extra>")
    fig.add_hline(y=0, line_dash="dot", line_width=1, line_color=P("muted"))
    style_fig(fig, height=270, showlegend=True, legend=dict(orientation="h", yanchor="bottom", y=1.02, x=0),
              yaxis_title="코스피 대비 (%)", hovermode="x unified")
    fig.update_layout(margin=dict(t=44))
    st.plotly_chart(fig, width="stretch", config=PLOT_CONFIG, key=key, alt="공시 뒤 시간이 지나며 코스피 대비 반응의 가운데 값과 범위")


def year_chart(by_year: list[dict], key: str) -> None:
    """연도별 — 막대 대신 점과 막대기(롤리팝): 해마다 가운데 값이 어느 쪽이었는지, 앞선 비율은 몇 %였는지."""
    import plotly.graph_objects as go
    years = [str(r["year"]) for r in by_year]
    vals = [r["median"] * 100 for r in by_year]
    colors = [P("muted") if abs(v) < .05 else P("up") if v > 0 else P("down") for v in vals]   # ±0.05%p 안은 '거의 0' 회색
    fig = go.Figure()
    for y, v, c in zip(years, vals, colors):
        fig.add_scatter(x=[y, y], y=[0, v], mode="lines", line=dict(color=c, width=3), hoverinfo="skip", showlegend=False)
    fig.add_scatter(x=years, y=vals, mode="markers+text", showlegend=False,
                    marker=dict(size=14, color=colors, line=dict(color=P("surface"), width=2)),
                    text=[f"{(0.0 if abs(v) < .05 else v):+.1f}%" for v in vals], cliponaxis=False,
                    textposition=["top center" if v >= 0 else "bottom center" for v in vals], textfont=dict(color=P("ink")),
                    customdata=[[r["n"], r["positive"] * 100] for r in by_year],
                    hovertemplate="%{x}년 · 가운데 %{y:+.2f}%<br>앞선 비율 %{customdata[1]:.0f}% · %{customdata[0]}건<extra></extra>")
    fig.add_hline(y=0, line_width=1, line_color=P("muted"))
    span = max(abs(v) for v in vals) or 1
    style_fig(fig, height=270, yaxis_title="가운데 값 (%)", yaxis_range=[-span * 1.6, span * 1.6])
    # 앞선 비율·건수는 점 옆이 아니라 연도 아래에 — 휴대폰에서 이웃 연도 글자와 겹치지 않는다
    fig.update_xaxes(tickmode="array", tickvals=years, tickfont=dict(size=11),
                     ticktext=[f"<b>{y}</b><br>앞섬 {r['positive'] * 100:.0f}%<br>{r['n']:,}건" for y, r in zip(years, by_year)])
    st.plotly_chart(fig, width="stretch", config=PLOT_CONFIG, key=key, alt="연도별 같은 공시의 코스피 대비 가운데 값")


def timeline_chart(points: list[dict], corp: str, key: str) -> None:
    """이 기업 공시 뒤 반응의 타임라인 — 점 하나가 공시 하나. 위(빨강) = 코스피보다 앞섬, 아래(파랑) = 뒤처짐."""
    import plotly.graph_objects as go
    ys = [p["car"] * 100 for p in points]
    fig = go.Figure(go.Scatter(
        x=[p["date"] for p in points], y=ys, mode="markers",
        marker=dict(size=[13 if i == len(points) - 1 else 9 for i in range(len(points))],
                    color=[P("up") if v > 0 else P("down") for v in ys], line=dict(color=P("surface"), width=1.5)),
        customdata=[[p["title"], p["label"]] for p in points],
        hovertemplate="%{x}<br>%{customdata[0]}<br>%{customdata[1]} · 코스피 대비 %{y:+.1f}%<extra></extra>"))
    fig.add_hline(y=0, line_width=1, line_color=P("muted"))
    last = points[-1]
    fig.add_annotation(x=last["date"], y=last["car"] * 100, text="가장 최근", showarrow=True, arrowhead=0, ax=0, ay=-28,
                       font=dict(color=P("ink"), size=11), arrowcolor=P("muted"))
    style_fig(fig, height=240, yaxis_title="코스피 대비 (%)", showlegend=False)
    st.plotly_chart(fig, width="stretch", config=PLOT_CONFIG, key=key, alt=f"{corp} 공시 뒤 이틀 반응 타임라인")


def research_box(r: dict | None) -> None:
    """연구 결과(승문 겹침 분리 · 시장조정모형 · BH 보정)와 잇기 — 화면 값은 사례 조회, 통계적 결론은 연구 표."""
    if not r:
        return
    if r["significant"]:
        items = "".join(f'<li><b>{escape(x["name"])}</b> <span class="{"up" if x["effect"] > 0 else "down"}">'
                        f'{x["effect"] * 100:+.2f}%p</span> <small>(겹치지 않은 사건 {x["n"]:,}건 · BH 보정 q={x["q"]:.3f})</small></li>'
                        for x in r["significant"])
        body = f'<b>연구에서 통계적으로 확인된 세부 유형</b><ul>{items}</ul>'
    else:
        body = (f'<b>연구에서는 이 종류의 반응이 통계적으로 확인되지 않았어요</b>'
                f'<div>세부 유형 {r["cells"]}개 모두 여러 번 검정한 것을 보정(BH)하면 유의하지 않았어요. 위 값은 과거 사례의 정리예요.</div>')
    html(f'<div class="gs-research">{body}<small class="src">연구: 같은 날 겹친 공시를 분리하고 시장조정모형으로 계산 · '
         '2022-01 ~ 2026-08 · research/datasets_200/공시유형_주가반응분리</small></div>')


def range_strip(r: dict) -> str:
    """이번 공시가 비슷한 공시들 사이 어디쯤인지 — 회색 띠 = 10건 중 8건의 범위, 세로 눈금 = 가운데, 점 = 이번 공시.
    범위 밖이면 끝에 붙이고 화살표로 표시한다(값은 글자로 그대로)."""
    lo, hi = r["lo"] * 100, r["hi"] * 100
    span_lo, span_hi = min(lo, r["own"] * 100, 0) - 1, max(hi, r["own"] * 100, 0) + 1
    span_lo, span_hi = max(span_lo, lo - (hi - lo) * .6), min(span_hi, hi + (hi - lo) * .6)
    if span_hi - span_lo < 1:                  # 사례 값이 모두 같으면 범위가 0 — 최소 폭 1%p로
        mid = (span_hi + span_lo) / 2
        span_lo, span_hi = mid - .5, mid + .5

    def at(v):
        return max(0.0, min(100.0, (v - span_lo) / (span_hi - span_lo) * 100))
    own = r["own"] * 100
    clipped = "◀ " if own < span_lo else " ▶" if own > span_hi else ""
    tone = "up" if own > 0 else "down"
    return (f'<div class="gs-range" role="img" aria-label="비슷한 공시 {r["n"]}건 중 이번 공시 위치">'
            f'<div class="gs-range-track"><span class="band" style="left:{at(lo):.1f}%;width:{at(hi) - at(lo):.1f}%"></span>'
            f'<span class="zero" style="left:{at(0):.1f}%"></span><span class="med" style="left:{at(r["median"] * 100):.1f}%"></span>'
            f'<span class="dot {tone}" style="left:{at(own):.1f}%"></span></div>'
            f'<div class="gs-range-lab"><span>{lo:+.1f}%</span><span class="own {tone}">이번 공시 {own:+.1f}%{clipped}</span>'
            f'<span>{hi:+.1f}%</span></div>'
            f'<div class="gs-range-cap">회색 띠 = 이 공시 전에 나온 같은 ‘{escape(r["label"])}’ 공시 {r["n"]:,}건 중 10건 중 8건의 범위 · '
            f'세로 눈금 = 가운데 값 · 점선 = 코스피와 같음(0)</div></div>')


def position_bars(latest: list[dict]) -> str:
    """재무비율 6개의 200개 기업 중 위치 — 오른쪽일수록 위험 신호가 낮은 쪽(위험 백분위를 뒤집어 표시)."""
    rows = []
    for x in latest:
        if x.get("risk") is None:
            continue
        safe = 100 - x["risk"]
        rows.append(f'<div class="gs-pos-row"><div class="gs-pos-name">{escape(x["name"])}<small>'
                    f'{"—" if x["value"] is None else format(x["value"], ",.1f") + "%"}</small></div>'
                    f'<div class="gs-pos-track"><span class="mid"></span><span class="dot" style="left:{safe:.0f}%"></span></div>'
                    f'<div class="gs-pos-lv">{escape(x["level"])}</div></div>')
    if not rows:
        return ""
    return ('<div class="gs-pos"><div class="gs-pos-head"><span></span><span>◀ 위험 신호 높은 쪽</span>'
            '<span>200개 기업 중 위치</span><span>위험 신호 낮은 쪽 ▶</span><span></span></div>' + "".join(rows) + "</div>")


def trend_small_multiples(latest: list[dict], key: str) -> None:
    """비율마다 작은 선 그림 — 기간이 지나며 오르내렸는지. 선은 중립색, 마지막 점만 크게.
    그림을 비율마다 따로 그려 st.columns에 넣는다 — 휴대폰(QR 시연)에서는 칸이 세로로 쌓여 제목·기간 글자가 겹치지 않는다."""
    import plotly.graph_objects as go
    items = [x for x in latest if len([v for _, v in x.get("trend") or [] if v is not None]) >= 2]
    for start in range(0, len(items), 3):
        for col, x in zip(st.columns(3), items[start:start + 3]):
            labels = [re.sub(r"^20(\d\d)년\s*", r"'\1 ", lab) for lab, _ in x["trend"]]     # '2026년 상반기' → "'26 상반기"
            vals = [v for _, v in x["trend"]]
            known = [v for v in vals if v is not None]
            pad = (max(known) - min(known)) * .25 or 1
            fig = go.Figure(go.Scatter(
                x=labels, y=vals, mode="lines+markers+text", line=dict(color=P("sub"), width=2), showlegend=False,
                marker=dict(size=[6] * (len(vals) - 1) + [11], color=[P("muted")] * (len(vals) - 1) + [P("ink")]),
                text=[""] * (len(vals) - 1) + [f"{vals[-1]:,.1f}%"], textposition="top center",
                textfont=dict(color=P("ink"), size=11), hovertemplate="%{x} · %{y:,.1f}%<extra>" + x["name"] + "</extra>"))
            style_fig(fig, height=200)
            fig.update_layout(title=dict(text=f"{x['name']} ({x['better']} 좋음)", font=dict(size=13, color=P("ink")), x=0, y=.97),
                              margin=dict(t=34, l=4, r=4, b=4))
            fig.update_xaxes(tickfont=dict(size=10), showgrid=False, tickangle=0)
            fig.update_yaxes(tickfont=dict(size=10), ticksuffix="%", range=[min(known) - pad, max(known) + pad * 1.6])
            with col:
                st.plotly_chart(fig, width="stretch", config=PLOT_CONFIG, key=f"{key}_{start}_{x['name']}",
                                alt=f"{x['name']}의 기간별 추이")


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
            return f"color: {P('up')}" if v > 0 else f"color: {P('down')}" if v < 0 else ""
        except TypeError:
            return ""
    return df.style.map(f, subset=cols)


AI_LIMIT = int(os.environ.get("GONGSI_AI_LIMIT", "40"))   # 세션당 AI 해석 횟수 한도(배포 Secrets로 바꿀 수 있다)


def queue_question(question: str) -> None:
    st.session_state.pending = question


GLOBAL_PREFIX = "전체 기업 기준"


def clear_chat() -> None:
    st.session_state.final_messages = []
    st.session_state.pending = None
    st.session_state.active_corp = None


# ── 그림 ──────────────────────────────────────────────────────────────────────
def histogram(cars: list, *, median: float | None, label: str, key: str):
    """과거 사례 분포 — 자세히 보기 안에서만. 0보다 크면 빨강, 작으면 파랑."""
    import plotly.graph_objects as go
    vals = [c * 100 for c in cars]
    lo, hi = min(vals), max(vals)
    bins = dict(start=lo, end=hi, size=(hi - lo) / 40 or 1)
    fig = go.Figure()
    for sel, color in (([v for v in vals if v > 0], P("up")), ([v for v in vals if v <= 0], P("down"))):
        fig.add_histogram(x=sel, xbins=bins, marker_color=color, marker_line_width=0, opacity=.8,
                          hovertemplate="코스피 대비 %{x:.1f}%<br>%{y}건<extra></extra>")
    fig.add_vline(x=0, line_dash="dot", line_width=1, line_color=P("muted"))
    if median is not None:
        fig.add_vline(x=median * 100, line_width=2, line_color=P("ink"))
        # 가운데 값 글자는 막대와 겹치지 않게 그림 위쪽 여백에
        fig.add_annotation(x=median * 100, y=1.0, yref="paper", yanchor="bottom", showarrow=False,
                           text=f"가운데 {median * 100:+.1f}%", font=dict(color=P("ink"), size=12))
    style_fig(fig, barmode="overlay", height=270, showlegend=False,
              xaxis_title="코스피 대비 (%)", yaxis_title="공시 수", bargap=.03)
    fig.update_layout(margin=dict(t=34))
    st.plotly_chart(fig, width="stretch", config=PLOT_CONFIG, key=key, alt=f"{label} 과거 사례 {len(cars)}건의 분포")


def windows_chart(rows: list[dict], key: str):
    """같은 공시를 여러 기간으로 본 값 — 자세히 보기 안에서만. 막대 색 = 부호(빨강·파랑), 진하기 = 세는 시작일."""
    import plotly.graph_objects as go
    fig = go.Figure()
    # 다음 날부터 센 막대는 옅게 하면 다크 모드에서 바탕에 묻힌다 — 같은 색에 빗금으로 구분
    for col, name, pattern in (("same", "공시 당일부터 셈", ""), ("next", "다음 날부터 셈", "/")):
        ys = [None if r[col] is None else r[col] * 100 for r in rows]
        colors = [P("up") if (y or 0) > 0 else P("down") for y in ys]
        fig.add_bar(name=name, x=[win_word(r["window"]).replace(" ", "<br>", 1).replace("~", "~<br>") for r in rows], y=ys,
                    marker=dict(color=colors if not pattern else [P("up_soft") if (y or 0) > 0 else P("down_soft") for y in ys],
                                line=dict(color=colors, width=1.5),
                                pattern=dict(shape=pattern, fgcolor=colors, size=6, solidity=.45)),
                    hovertemplate=name + " %{y:+.2f}%<extra></extra>", texttemplate="%{y:+.1f}", textposition="outside", textfont=dict(size=10), cliponaxis=False)
    style_fig(fig, barmode="group", height=290, legend=dict(orientation="h", yanchor="bottom", y=1.04, x=0),
              yaxis_title="코스피 대비 (%)")
    fig.update_layout(margin=dict(t=48))
    fig.update_xaxes(tickangle=0, tickfont=dict(size=10))
    st.plotly_chart(fig, width="stretch", config=PLOT_CONFIG, key=key, alt="같은 공시를 기간별로 본 코스피 대비 반응")
    st.caption("꽉 찬 막대 = 공시 당일부터 셈, 빗금 막대 = 다음 날부터 셈 · 빨강 = 코스피보다 앞섬, 파랑 = 뒤처짐")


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
        if (result.get("overall") or {}).get("text"):
            note(result["overall"]["text"])      # 대신 전체 기업의 같은 유형 반응
        research_box(result.get("research"))
    else:
        flat = abs(s["median"]) < FLAT
        trend = ("보통은 코스피와 비슷하게 움직였어요" if flat else
                 f"보통은 코스피보다 {abs(s['median']) * 100:.1f}% {'앞섰어요' if s['median'] > 0 else '뒤처졌어요'}")
        solo_basis = result.get("basis") == "단독"
        headline(f"과거 '{label}' 공시 " + (f"중 같은 날 다른 공시가 없던 {s['n']:,}건" if solo_basis else f"{s['n']:,}건")
                 + f"을 보면, {win_word(w)} 주가는 {trend}.")
        stats_row(stat("코스피보다 앞선 공시", f"{s['positive'] * 100:.0f}%", f"{s['n']:,}건 중", "up"),
                  stat("뒤처진 공시", f"{(1 - s['positive']) * 100:.0f}%", f"{s['n']:,}건 중", "down"),
                  stat("보통(가운데)", pct(s["median"]), "절반은 이보다 높았어요", tone_of(s["median"])))
        waffle(s["positive"], s["n"])
        note(f"10건 중 8건은 코스피 대비 {pct(s['lo'])} ~ {pct(s['hi'])} 사이였어요. "
             "같은 종류의 공시라도 결과가 많이 달라요.")
        solo, every = result.get("solo") or {}, result.get("all_stat") or {}
        if solo_basis and every.get("n"):
            note(f"같은 날 다른 공시와 겹친 날이 {(1 - solo['share']) * 100:.0f}%라, 그날 주가에는 다른 공시의 영향이 섞여요. "
                 f"그래서 겹치지 않은 공시를 기준으로 보여 드려요. 겹친 날까지 넣은 전체 {every['n']:,}건은 가운데 {pct(every['median'])}, "
                 f"코스피보다 앞선 공시 {every['positive'] * 100:.0f}%였어요.")
        elif solo:
            note(f"같은 날 다른 공시가 없던 경우는 {solo.get('n', 0)}건뿐이라 따로 보기 어려워, 겹친 날까지 넣은 값이에요. "
                 "다른 공시의 영향이 섞여 있을 수 있어요.")
        research_box(result.get("research"))
        if len(result.get("path") or []) >= 3:
            html('<div class="gs-h4">시간이 지나면서는 어땠나요?</div>')
            path_chart(result["path"], key=f"path_{slot}")
            last = result["path"][-1]
            st.caption(f"선 = 가운데 값, 회색 띠 = 절반의 공시가 들어간 범위. {last['label']}에는 가운데 {pct(last['median'])}, "
                       f"코스피보다 앞선 공시 {last['positive'] * 100:.0f}%였어요. 시간이 길수록 다른 일도 섞여요.")
        if result.get("by_year"):
            html('<div class="gs-h4">해마다 비슷했나요?</div>')
            year_chart(result["by_year"], key=f"year_{slot}")
            st.caption("점 = 그해 같은 공시들의 가운데 값(위 빨강 = 코스피보다 앞섬, 아래 파랑 = 뒤처짐). 연도 아래 = 코스피보다 앞선 공시 비율과 사례 수. 사례 10건 미만인 해는 뺐어요.")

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


def _filings_table(rows: list[dict], slot: int, *, simple: bool = False, with_firm: bool = False) -> None:
    import pandas as pd

    frame = pd.DataFrame(rows)
    if simple and not frame.empty:
        keep = {"접수일": "날짜", **({"기업명": "기업"} if with_firm else {}), "공시": "공시",
                "평소 대비 반응 (배)": "평소 대비 (배)", "당일 기준 CAR (%p)": "코스피 대비 (%)", "원문": "원문"}
        frame = frame[[c for c in keep if c in frame]].rename(columns=keep)
    nums = [c for c in frame if c.endswith("(%p)") or c.endswith("(%)")]
    styled = color_pct(frame, nums) if nums else frame
    st.dataframe(styled, hide_index=True, width="stretch", key=f"filings_{slot}{'_s' if simple else ''}",
                 column_config={"원문": st.column_config.LinkColumn(display_text="열기"),
                                **{c: st.column_config.NumberColumn(format="%+.2f") for c in nums}})


def _labeled(x: str) -> str:
    """'산업자원 : 해외 성장투자…'처럼 앞에 짧은 이름이 붙은 원문 항목은 이름을 굵게."""
    m = re.match(r"^([^:：]{2,14})\s*[:：]\s*(.+)$", x)
    return f"<b>{escape(m[1].strip())}</b> {escape(m[2])}" if m and not re.search(r"\d$", m[1].strip()) else escape(x)


def _sec(no: str, title: str, plain: str, inner: str) -> str:
    """칸 제목 + 쉬운 말 질문(예: '배경 및 맥락 · 어떤 공시예요?')."""
    return (f'<div class="gs-sec"><div class="gs-sec-h"><span>{no}</span>{title}<em>{plain}</em></div>{inner}</div>'
            if inner else "")


def _bullets(xs, cls: str = "") -> str:
    return (f'<ul class="{cls}">' if cls else "<ul>") + "".join(f"<li>{_labeled(x)}</li>" for x in xs) + "</ul>" if xs else ""


def _more(xs, label: str = "자세히 보기") -> str:
    return f'<details class="gs-sum-raw"><summary>{label}</summary>{_bullets(xs)}</details>' if xs else ""


SHOW = 2   # 원문 카드마다 바로 보이는 항목 수 — 문장은 자르지 않고(끝까지 보여 줌) 개수로 줄인다


def _first_sentence(x: str) -> str:
    m = re.search(r"^.+?요\.", x or "")
    return m.group(0) if m else (x or "")


def summary_card(stats: dict) -> None:
    """이 공시는 무슨 내용인가요? — 네 칸, 칸마다 바로 보이는 건 2~3줄, 나머지는 '자세히 보기'로 접는다.
    ① 배경 및 맥락 ② 핵심 의미 ③ 주가 영향 분석(지난 기록만) ④ 투자자 유의사항. 숫자는 원문·자료 값 그대로."""
    s = stats.get("filing_summary")
    if not s or not (s.get("lead") or s.get("details") or s.get("words") or s.get("note") or s.get("impact_lines")):
        return
    ex = s.get("explained") or {}
    one = ex.get("one") or s.get("polished") or " ".join(filter(None, (_first_sentence(s.get("lead") or ""), s.get("key_line"))))
    top = f'<div class="gs-sum-one">{escape(one)}</div>' if one else ""
    if ex or s.get("polished"):
        top += '<span class="gs-badge">AI가 원문을 쉬운 말로 정리 · 숫자는 원문과 대조 통과</span>'

    # ① 배경 및 맥락
    background = _bullets(s.get("background") or []) + _more(s.get("background_more") or [])

    # ② 핵심 의미 — 숫자 칩 · (AI 핵심) · 원문 소제목별 카드(카드마다 3줄, 한 줄 60자까지) · 원문 전체는 접기
    meaning = ""
    facts = s.get("facts") or [{"label": "", "value": x} for x in s.get("points") or []]
    if facts:
        meaning += '<div class="gs-sum-facts">' + "".join(
            f'<div class="gs-fact"><span>{escape(f["label"] or "내용")}</span><b>{escape(f["value"])}</b></div>'
            for f in facts[:4]) + "</div>"
    groups = s.get("groups") or []
    if ex.get("items"):
        meaning += '<div class="gs-sum-grid">' + "".join(
            f'<div class="gs-sum-block"><div class="gs-sum-bt">{escape(x["title"])}</div>'
            f'<div class="gs-sum-bx">{escape(x["text"])}</div></div>' for x in ex["items"]) + "</div>"
    elif groups:
        meaning += '<div class="gs-sum-grid">'
        for g in groups[:3]:
            head = f'<div class="gs-sum-bt">{escape(g["title"])}</div>' if g["title"] else ""
            meaning += f'<div class="gs-sum-block">{head}{_bullets(g["items"][:SHOW])}</div>'
        meaning += "</div>"
    elif s.get("details"):
        meaning += _bullets(s["details"][:SHOW])
    full = []
    for g in groups:
        full += ([f"[{g['title']}]"] if g["title"] else []) + g["items"]
    full = full or (s.get("details") or [])
    full = list((s.get("key_result") or {}).get("rest") or []) + full
    hidden = (len(groups) > 3 or any(len(g["items"]) > SHOW for g in groups[:3])
              or (not groups and len(s.get("details") or []) > SHOW) or bool(ex.get("items"))
              or bool((s.get("key_result") or {}).get("rest")))
    if hidden:
        meaning += _more(full, "원문 내용 전체 보기")

    # ③ 주가 영향 분석 — 숫자 칸 3개 + 두 줄, 나머지는 접기
    impact = ""
    if s.get("impact_stats"):
        impact += '<div class="gs-stats gs-sum-stats">' + "".join(
            stat(x["label"], pct(x["value"]), "코스피 대비", tone_of(x["value"])) for x in s["impact_stats"]) + "</div>"
    if s.get("impact_range"):
        impact += range_strip(s["impact_range"])
    impact += _bullets(s.get("impact_lines") or []) + _more(s.get("impact_more") or [], "숫자 자세히 보기")

    # ④ 투자자 유의사항
    cautions = _bullets(s.get("cautions") or [], "gs-sum-caution") + _more(s.get("cautions_more") or [])

    body = (top + _sec("1", "배경 및 맥락", "어떤 공시예요?", background)
            + _sec("2", "핵심 의미", "무슨 내용이에요?", meaning)
            + _sec("3", "주가 영향 분석", "그때 주가는 어땠어요?", impact)
            + _sec("4", "투자자 유의사항", "꼭 알아둘 점", cautions))
    html(f'<div class="gs-sum"><div class="gs-sum-h">📄 이 공시, 쉽게 정리하면</div>{body}'
         f'<div class="gs-sum-src">숫자는 공시 원문과 주가 자료 값 그대로예요.</div></div>')


def _event_context(result: dict, slot: int) -> None:
    comparison = result.get("reaction_context", {})
    impact = comparison.get("impact", {})
    if comparison:
        html('<div class="gs-h4">평소보다 크게 움직였나요?</div>')
        if "multiple" in impact:
            stats_row(stat("이틀 움직임 크기", f"{impact['multiple']:.2f}배", "공시 전 이 기업의 평소 변동성 기준"))
            if "at_least" in impact:
                note(f"이전의 비슷한 장세에서 공시가 없던 이틀 구간 {impact['n']}개 중 "
                     f"{impact['at_least']}개가 평소 대비 이만큼 이상 움직였어요. ({' ~ '.join(impact['dates'])})")
            if impact["other_filings"] > 0:
                note(f"이 거래일 전후 비교 구간에 같은 기업의 다른 공시가 {impact['other_filings']}건 있었어요.")
            st.caption("이 비교는 종목 수익률에서 코스피 수익률을 뺀 값으로 계산했어요.")
        note(impact.get("reason") or comparison.get("reason", ""))
    if contract := result.get("contract_context"):
        html('<div class="gs-h4">회사 매출에 견주면 어느 정도인가요?</div>')
        stats_row(stat("공시에 적힌 계약금액 / 최근 매출", f"{contract['ratio']:g}%", "공급계약에 기재된 값"))
        if "at_least" in contract:
            note(f"{contract['before']} 전 공개된 공급계약 {contract['n']:,}건 중 "
                 f"{contract['at_least']:,}건이 이 비율 이상이었어요. 가운데 값은 {contract['median']:g}%였어요.")
        else:
            note(f"비교할 수 있는 앞선 공급계약은 {contract['n']:,}건이에요. 30건부터 분포를 비교해요.")
    if recovery := comparison.get("recovery"):
        with st.expander("평소 범위로 돌아오기까지", icon=":material/timeline:"):
            if "observed" not in recovery:
                st.caption(recovery["reason"])
            else:
                if recovery["recovered"] is not None:
                    st.markdown(f"공시 후 **{recovery['recovered']}거래일째**에 평소 범위가 3거래일 연속 확인됐어요.")
                else:
                    st.markdown(f"공시 후 **{recovery['observed']}거래일까지** 복귀 기준 충족을 확인하지 못했어요.")
                st.caption(f"추적 기록 · {recovery['reason']}. 공시 후 2거래일부터 복귀 기준을 확인했어요.")
            if len(recovery.get("path", [])) > 1:
                import plotly.graph_objects as go
                from plotly.subplots import make_subplots

                path = recovery["path"]
                sigma = recovery["sigma"] * 100
                volume = [p.get("volume_multiple") for p in path]
                show_volume = any(v is not None for v in volume)
                panels = 2 if show_volume else 1
                fig = make_subplots(rows=panels, shared_xaxes=True, row_heights=[.68, .32] if show_volume else [1])
                days = [p["day"] for p in path]
                fig.add_bar(x=days, y=[p["ar"] * 100 for p in path],
                            marker_color=[P("up" if p["ar"] > 0 else "down") for p in path],
                            hovertemplate="공시 후 %{x}거래일 · %{y:+.2f}%p<extra></extra>", row=1, col=1)
                fig.add_hrect(y0=-sigma, y1=sigma, fillcolor=P("muted"), opacity=.22, line_width=0,
                              layer="below", row=1, col=1)
                fig.update_yaxes(title_text="일별 코스피 대비 (%p)", row=1, col=1)
                if show_volume:
                    fig.add_bar(x=days, y=volume, marker_color=P("muted"),
                                hovertemplate="공시 후 %{x}거래일 · 거래량 평소 대비 %{y:.2f}배<extra></extra>", row=2, col=1)
                    fig.add_hline(y=1, line_dash="dot", line_color=P("ink"), row=2, col=1)
                    fig.update_yaxes(title_text="거래량 (배)", row=2, col=1)
                    st.caption("거래량은 공시 전 평소 거래량을 1배로 두고 비교했어요.")
                fig.update_xaxes(title_text="공시 후 거래일", dtick=1, row=panels, col=1)
                style_fig(fig, height=335 if show_volume else 235, showlegend=False)
                st.plotly_chart(fig, width="stretch", config=PLOT_CONFIG, key=f"recovery_path_{slot}",
                                alt="공시 후 일별 코스피 대비 움직임과 평소 범위" + ("와 상대 거래량" if show_volume else ""))
    if finance := result.get("financial_context"):
        with st.expander("공시 전에 공개된 재무비율", expanded=result["kind"] == "financial_context"):
            source = finance["source"]
            st.caption(f"{finance['year']}년 {finance['period']} · {finance['basis']} 기준 · {source['rcept_dt']} 공개")
            st.dataframe([{"항목": name, "비율 (%)": f"{value:,.2f}"} for name, value in finance["ratios"].items()],
                         hide_index=True, width="stretch", key=f"finance_{slot}")
            dart_link(source["rcept_no"], source["report_nm"], source["rcept_dt"])


def _type_recovery(a, result: dict) -> None:
    headline(a.summary or a.text)
    items = [stat(f"{p['day']}거래일 내 복귀", f"{p['rate']:.1%}" if p["rate"] is not None else "자료 부족",
                  f"복귀 확인 {p['confirmed']:,}건 · 그날 추적 중 {p['at_risk']:,}건") for p in result["milestones"]]
    stats_row(*items)
    note(f"2023~2025년 선별 공시 {result['eligible']:,}건 중 추적 시작 조건을 충족한 {result['n']:,}건을 봤어요. "
         f"복귀를 확인하기 전에 추적이 끝난 사례는 {result['unconfirmed']:,}건이에요.")
    st.caption("첫 이틀에 평소 범위를 벗어난 공시가 이후 3거래일 연속으로 범위 안에 들어왔는지 확인해요. "
               "새 공시가 나오면 그 전 거래일까지 추적해요. "
               "새 공시로 추적이 일찍 끝나는 사례가 많으면 추정 비율을 해석할 때 주의가 필요해요.")
    for source in a.evidence:
        dart_link(source["rcept_no"], source["report_nm"], source["rcept_dt"])


def _filings(a, result: dict, stats: dict, slot: int, *, detailed: bool) -> None:
    rows, focus = result.get("rows") or [], result.get("focus") or []
    first = rows[0] if rows else {}
    corp = stats.get("corp_name") or first.get("기업명") or ""
    win = result.get("window") or MAIN_WINDOW
    main = next((r for r in focus if r["window"] == win), None) or next((r for r in focus if r["window"] == MAIN_WINDOW), None)
    title, date = first.get("공시", ""), first.get("접수일", "")
    order = result.get("order") or "최근순"
    if result.get("normalized_rank"):
        value = first["평소 대비 반응 (배)"]
        headline(f"조회 범위에서 첫 번째는 {corp}의 {date} '{title}'이에요. "
                 f"공시 뒤 이틀 반응은 평소 변동성 대비 {abs(value):.2f}배였어요.")
        note("순위는 공시 당일과 다음 거래일의 코스피 대비 움직임을 기업별 평소 변동성으로 나눠 정했어요.")
    elif stats.get("ranked_scope") and main and main.get("same") is not None:
        word = {"반응큰순": "주가가 가장 크게 움직인", "상승큰순": "코스피보다 가장 많이 앞선",
                "하락큰순": "코스피보다 가장 많이 뒤처진"}.get(order, "")
        corp = first.get("기업명", corp)
        headline(f"{stats['ranked_scope']} 중 {word} 공시는 {corp}의 {date} '{title}'이에요. "
                 f"{win_word(main['window'])} 주가는 {versus(main['same'])}")
    elif main and main.get("same") is not None:
        headline(f"{corp}의 {date} '{title}' 공시 뒤, {win_word(main['window'])} 주가는 {versus(main['same'])}")
    else:
        headline(f"{corp}의 공시 {len(rows)}건을 찾았어요." if rows else (a.summary or a.text))
    if (result.get("overall") or {}).get("text"):
        note(result["overall"]["text"])          # 그 기업 사례가 적을 때 — 전체 기업의 같은 유형 반응
    if focus:
        subject(f"{corp} · {title}", date)
        summary_card(stats)
        order = [w for w in ("[-1,+1]", "[0,+1]", "[0,+5]", "[-5,+5]") if any(r["window"] == w for r in focus)]
        by = {r["window"]: r for r in focus}
        card = (stats.get("filing_summary") or {}).get("impact_stats")
        if not card:
            stats_row(*(stat(win_word(w), pct(by[w]["same"]), "코스피 대비", tone_of(by[w]["same"])) for w in order))
        if len(result.get("timeline") or []) >= 5:
            html(f'<div class="gs-h4">{escape(corp)}의 공시 뒤 반응, 한눈에</div>')
            timeline_chart(result["timeline"], corp, key=f"timeline_{slot}")
            ups = sum(p["car"] > 0 for p in result["timeline"])
            st.caption(f"점 하나가 공시 하나(공시 날~다음 날 코스피 대비). {len(result['timeline'])}건 중 {ups}건이 코스피보다 앞섰어요. "
                       "점에 마우스를 올리면 어떤 공시인지 보여요.")
        others = re.search(r"다른 공시도 (\d+)건", a.note or "")
        if others and not card:
            note(f"그날 {corp}는 공시를 {others[1]}건 더 냈어요. 그래서 이 움직임이 이 공시 하나 때문이라고 보기는 어려워요.")
        if main and main["same"] is not None and main["next"] is not None and main["same"] * main["next"] < 0:
            note("다음 거래일부터 세면 움직임의 방향이 달라졌어요.")
        src = result.get("focus_source") or {}
        if src.get("rcept_no"):
            dart_link(src["rcept_no"], src.get("report_nm") or title, str(src.get("rcept_dt") or date)[:10])
    if rows and (result.get("reaction_context") or result.get("contract_context")):
        if not focus:
            subject(f"{corp} · {title}", date)
        _event_context(result, slot)
    if rows:
        ranked = bool(stats.get("ranked_scope"))
        html(f'<div class="gs-h4">{escape(stats["ranked_scope"] + f" 순위 {len(rows)}건" if ranked else corp + "의 다른 공시")}</div>')
        _filings_table(rows, slot, simple=True, with_firm=ranked)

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


def _reviewed_filing(a, result: dict, slot: int, *, detailed: bool) -> None:
    case = result["case"]
    headline(a.summary or a.text)
    subject(case["title"], case["date"])
    if case["quote"]:
        html('<div class="gs-h4">공시 원문 발췌</div>'
             f'<blockquote class="gs-excerpt">{escape(case["quote"])}</blockquote>')
        if case["items"]:
            with st.expander("원문 표에서 읽은 항목", expanded=detailed):
                st.dataframe(case["items"], hide_index=True, width="stretch", key=f"reviewed_{slot}")
    else:
        note("내용은 아래 DART 원문에서 확인할 수 있어요.")
    if reaction := result["reaction"]:
        stats_row(stat(win_word(reaction["window"]), pct(reaction["same"]),
                       "코스피 대비", tone_of(reaction["same"])))
        note(A.METHOD_NOTE)
    elif result["reaction_requested"]:
        note("이 공시에 연결된 시장 반응 수치는 없어요.")
    dart_link(case["receipt"], case["title"], case["date"])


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
                               marker_color=P("down"), text=[f"{r['공시 수']:,}" for r in table], textposition="outside"))
        style_fig(fig, height=230, yaxis_title="공시 수")
        st.plotly_chart(fig, width="stretch", config=PLOT_CONFIG, key=f"counts_chart_{slot}")
    _research(a, detailed=detailed, slot=slot,
              extra=lambda: st.dataframe(table, hide_index=True, width="stretch", key=f"counts_{slot}"))


def _direction(better: str, suffix: str = " 좋음") -> str:
    """좋은 방향 표시 — 높을수록 ▲ 빨강, 낮을수록 ▼ 파랑(사용자 요청)."""
    up = better == "높을수록"
    return f'<b class="gs-dir {"up" if up else "down"}">{"▲" if up else "▼"} {escape(better)}{suffix}</b>'


def _ratios(a, result: dict, slot: int, *, detailed: bool) -> None:
    """재무비율 — 6칸(원래 비율 이름 · 값 · 200개 기업 안 위치) · 상대점수 · 기간별 표. 값은 재무비율 엑셀 그대로.
    좋은 방향은 높을수록=빨강 ▲, 낮을수록=파랑 ▼(2026-11-23 사용자 요청)."""
    headline(a.summary or a.text)
    if result["kind"] == "ratio_rank":
        subject(result.get("label", ""))
        st.dataframe(result["rows"], hide_index=True, width="stretch", key=f"ratio_rank_{slot}")
        note(a.note)
        return
    subject(result.get("label", ""), f"{result.get('period', '')} 기준")
    html('<div class="gs-stats gs-ratio-stats">' + "".join(
        f'<div class="gs-stat"><div class="lab">{escape(x["name"])}</div>'
        f'<div class="val">{"—" if x["value"] is None else f"{x['value']:,.1f}%"}</div>'
        f'<div class="sub">{_direction(x["better"])} · {escape(x["level"])}</div></div>'
        for x in result["latest"]) + "</div>")
    if (bars := position_bars(result["latest"])):
        html('<div class="gs-h4">200개 기업 중 어디쯤인가요?</div>' + bars)
    if any(len(x.get("trend") or []) >= 2 for x in result["latest"]):
        html('<div class="gs-h4">기간마다 어떻게 바뀌었나요?</div>')
        trend_small_multiples(result["latest"], key=f"ratio_trend_{slot}")
    # 재무비율 읽는 법 — 좋은 방향 · 뜻 · 산식(재무비율 엑셀 '읽는 방법과 산식' 시트)
    html('<div class="gs-h4">재무비율 읽는 법</div><div class="gs-ratio-table"><table><thead><tr>'
         '<th>재무비율</th><th>일반적으로 좋은 방향</th><th>의미</th><th>어떻게 계산했나요?</th></tr></thead><tbody>'
         + "".join(f'<tr><td>{escape(x["name"])}</td><td>{_direction(x["better"], suffix="")}</td>'
                   f'<td>{escape(x["meaning"])}</td><td class="gs-formula">{escape(x["formula"])}</td></tr>'
                   for x in result["latest"])
         + "</tbody></table></div>")
    if result.get("formula_note"):
        st.caption(result["formula_note"])
    if result.get("score") is not None:
        note(f"재무위험 상대점수 {result['score']:.1f}점 · 위험 높은 순 {result['rank']}위/{result.get('peers') or 200}곳. "
             + (a.note or ""))
    html('<div class="gs-h4">기간별로 보면</div>')
    st.dataframe(result["rows"], hide_index=True, width="stretch", key=f"ratios_{slot}")
    for e in a.evidence[:1]:
        dart_link(e["rcept_no"], e.get("report_nm") or "근거 보고서", str(e.get("rcept_dt") or "")[:10])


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
    elif result and result["kind"] == "recovery":
        _type_recovery(a, result)
    elif result and result["kind"] == "financial_context":
        headline(a.summary or a.text)
        _event_context(result, slot)
    elif result and result["kind"] == "contract_comparison":
        _contract_comparison(a, result, slot, detailed=detailed)
    elif result and result["kind"] == "reviewed_filing":
        _reviewed_filing(a, result, slot, detailed=detailed)
    elif result and result["kind"] == "parsed":
        headline(a.summary or a.text)
        summary_card(stats)
        _parsed_case(result["case"], slot, detailed=detailed, selected=True)
        if reaction := result["reaction"]:
            card = bool((stats.get("filing_summary") or {}).get("impact_stats"))
            with st.expander("같은 공시의 시장 반응", expanded=not card, icon=":material/show_chart:"):
                main = reaction.get("same")
                html(f'<div class="gs-h4">이 공시 뒤 주가: {escape(versus(main))}</div>')
                stats_row(*(stat(lab, pct(reaction[m]) if reaction[m] is not None else "자료 없음",
                                 f"{win_word(reaction['window'])} · 코스피 대비", tone_of(reaction[m]))
                            for lab, m in (("공시 당일부터 셈", "same"), ("다음 날부터 셈", "next"))))
                st.caption("연구용: " + " · ".join(f"{lab} {reaction[m] * 100:+.2f}%p" for lab, m in
                                                  (("당일 기준", "same"), ("다음 거래일 기준", "next")) if reaction[m] is not None)
                           + f" (시장모형 CAR {reaction['window']}). " + A.METHOD_NOTE)
        _event_context(result, slot)
    elif result and result.get("kind") in ("ratios", "ratio_rank"):
        _ratios(a, result, slot, detailed=detailed)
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
# 로고 — 팀 시안(2026-11-23)의 EZ·화살표 마크만 잘라 배경을 투명하게(assets/logo_mark.png). 글자 '공시 EZ'는 화면 글자로 둔다
LOGO_FILE = HERE / "assets" / "logo_mark.png"
LOGO = (f'<img src="data:image/png;base64,{base64.b64encode(LOGO_FILE.read_bytes()).decode()}" alt="공시 EZ 로고">'
        if LOGO_FILE.exists() else "📊")
STEP_CARDS = (("데이터 출처", "공시와 DART 원문"), ("비교 방법", "코스피와 비교한 주가 반응"), ("패턴 도출", "앞선 사례와 비교"))
CHIPS = ((":material/auto_awesome:", "삼성전자 최근 공시 뒤 주가는 어땠어?"), (":material/help:", "자사주가 뭐예요?"),
         (":material/trending_up:", "공급계약 공시 뒤 주가가 어땠어?"),
         (":material/show_chart:", "현대차 실적 발표 뒤 주가가 어떻게 움직였어?"),
         (":material/tag:", "2025년 전체 공시는 몇 건이야?"), (":material/description:", "한화시스템 2026-04-20 공급계약 금액과 종료일 알려줘"))


def _landing() -> None:
    steps = "".join(f'<div class="gs-stepcard"><i>{i:02d}</i><div><small>{escape(a)}</small><b>{escape(b)}</b></div></div>'
                    for i, (a, b) in enumerate(STEP_CARDS, 1))
    html(f'<div class="gs-hero"><div class="gs-pill"><span></span>{escape(SCOPE)}</div>'
         f'<div class="gs-titlerow"><div class="gs-logo">{LOGO}</div><h1>{escape(BRAND)}</h1></div>'
         f'<div class="gs-subtitle">{escape(TAGLINE)}</div>'
         f'<p>{escape(INTRO)}</p><div class="gs-steps">{steps}</div></div>')


@st.cache_resource(show_spinner="처음 한 번, 공시 자료를 내려받고 있어요(1분 안팎)…")
def _fetch_once() -> str | None:
    """최종 자료가 없으면 fetch_final_data(공개 드라이브)로 한 번 받는다 — 시연용 공개 서버에서 로컬처럼 쓰려고.
    받은 뒤에도 없으면 원래 안내 문구를 돌려준다. 서버가 다시 켜지기 전까지 한 번만 돈다."""
    import os
    if os.environ.get("CI"):                     # GitHub Actions 테스트에서는 내려받지 않는다(테스트는 자체 표본 자료를 쓴다)
        return A.readiness()
    try:
        import fetch_final_data as F
        for item in F.REQUIRED_FILES:
            F.fetch_locked(item, F.DATA_DIR)
    except Exception:                                    # noqa: BLE001
        LOG.exception("최종 자료 자동 내려받기 실패")
    A.load.cache_clear() if hasattr(A.load, "cache_clear") else None
    return A.readiness()


def _starters() -> None:
    html('<div class="gs-chiphead"><span>질문으로 시작하기</span><span>누르면 바로 물어봐요</span></div>')
    with st.container(key="chips"):
        for i, (icon, q) in enumerate(CHIPS):
            st.button(q, key=f"start_{i}", icon=icon, on_click=queue_question, args=(q,))


def _theme_toggle() -> None:
    """라이트·다크 전환 — 화면 맨 위 오른쪽. 처음 값은 브라우저/Streamlit 설정을 따른다."""
    if "ui_mode" not in st.session_state:
        try:
            st.session_state.ui_mode = "dark" if st.context.theme.type == "dark" else "light"
        except Exception:                                # noqa: BLE001
            st.session_state.ui_mode = "light"
    left, right = st.columns([3, 2], vertical_alignment="center")
    left.markdown(f'<div class="gs-topbrand"><span class="gs-logo sm">{LOGO}</span>{escape(BRAND)}</div>',
                  unsafe_allow_html=True)
    with right.container(key="modebox"):
        pick = st.segmented_control("화면 모드", ["☀️ 라이트", "🌙 다크"], key="mode_pick", label_visibility="collapsed",
                                    default="🌙 다크" if st.session_state.ui_mode == "dark" else "☀️ 라이트")
    if pick:
        st.session_state.ui_mode = "dark" if "다크" in pick else "light"


def run() -> None:
    _theme_toggle()
    m = mode()
    try:
        native = st.context.theme.type or "light"
    except Exception:                                    # noqa: BLE001
        native = "light"
    # 표(st.dataframe)는 캔버스라 CSS 색이 안 먹는다 — Streamlit 테마와 고른 모드가 다르면 색을 뒤집어 맞춘다
    flip = "" if native == m else "[data-testid='stDataFrame']{filter:invert(1) hue-rotate(180deg);}"
    html(f"<style>{theme_vars(m)}{CSS}{flip}</style>")
    # 브라우저 자동 번역 막기 — Streamlit 페이지는 lang="en"이라 Chrome이 한국어를 '번역'해 문장을 망가뜨렸다
    # 첫 HTML이 lang="en"이라 '항상 번역' 설정이면 화면이 그려지기 전에 번역이 걸린다 — 문서·head·body 모두에 번역 금지 표시
    st.html("<script>const d=document.documentElement;d.lang='ko';d.setAttribute('translate','no');"
            "d.classList.add('notranslate');document.body.setAttribute('translate','no');"
            "document.body.classList.add('notranslate');"
            "if(!document.querySelector('meta[name=google]')){const m=document.createElement('meta');"
            "m.name='google';m.content='notranslate';document.head.appendChild(m);}</script>",
            unsafe_allow_javascript=True)
    messages = st.session_state.setdefault("final_messages", [])
    st.session_state.setdefault("pending", None)
    with st.sidebar:
        detailed = st.segmented_control("답변 보기", ["간단히", "자세히"], default="간단히", key="answer_detail",
                                        help="자세히: 표·원문 목록·연구용 숫자를 펼쳐 보여 줘요. 숫자는 같아요.") == "자세히"

    first_screen = not messages and not st.session_state.pending
    if first_screen:
        _landing()
    with (st.bottom if hasattr(st, "bottom") else st.container()):
        html(f'<div class="gs-foot">{DISCLAIMER}</div>')
        typed = st.chat_input("기업 이름과 궁금한 공시 내용을 물어보세요")

    prompt = typed or st.session_state.pending
    st.session_state.pending = None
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
        # 같은 대화의 기업 이어 쓰기 — "삼성전자 자기주식 공시 언제 나왔어?" 다음 "반기보고서는?"이면 삼성전자로 답한다.
        # 기업이 적힌 질문을 하면 그 기업으로 바뀐다. '전체·모든·업종' 같은 말이 있으면 이어 쓰지 않는다
        if query == prompt and (ratio_q := A.follow_up(last_answer, prompt)):   # '어느 날짜 기준?' → 날짜만 답한 경우
            query, context = ratio_q, A.company_in(ratio_q)
        if query == prompt and (cont := A.continue_query(last.get("query"), last_answer, prompt)):
            query, context = cont, "주제"                                 # '그럼 SK하이닉스는?', '1달 기준으로는?'처럼 앞 주제를 이어받음
        active = st.session_state.get("active_corp")
        if query == prompt and active and not prompt.startswith(GLOBAL_PREFIX) and A.needs_company(prompt):
            query, context = f"{active} {prompt}", active
        ref = re.match(r"^(?:그럼\s+|그러면\s+)?(?:그|이)\s*(?:공시|계약|건)(?:에서|의|는|은|에)?\s*(.+)$", prompt)
        sources = last_answer.evidence if last_answer else []
        if len(sources) == 1:
            source = sources[0]
            receipt = source["rcept_no"]
            title = source.get("report_nm") or ""
            contract_end = re.fullmatch(r"(?:(?:그럼|그러면)\s+)?(?:언제|며칠에)\s*끝(?:나|나요|났어)\s*[?？.!]?", prompt)
            if "계약" in title and contract_end:
                query = f"{receipt} 계약 종료일 알려줘"
            elif ref:
                tail = f"이 계약 {ref[1]}" if "계약" in title else ref[1]
                query = f"{receipt} {tail}"
            if ref or ("계약" in title and contract_end):
                context = title or receipt
        messages.append({"role": "user", "content": prompt})
        # 요구가 둘 이상이면 나눠서 각각 답한다(뒤 요구에 기업이 없으면 앞 기업을 붙임) — "하나만 답했어요"로 끝내지 않는다
        parts = A.split_asks(query)
        with st.spinner("공시를 찾고 주가와 비교하고 있어요…"):
            for i, part in enumerate(parts):
                # 공개 배포에서 누구나 AI를 쓰므로 한 화면(세션)당 AI 해석 횟수에 한도를 둔다. 넘으면 규칙만으로 답한다
                used = st.session_state.get("ai_calls", 0)
                st.session_state.ai_calls = used + 1
                use_llm = None if used < AI_LIMIT else False
                try:
                    answer = A.answer(part, use_llm=use_llm)
                except Exception:
                    LOG.exception("공시 에이전트 답변 실패")
                    answer = None
                messages.append({"role": "assistant", "answer": answer, "context": context if i == 0 else None,
                                 "prompt": prompt, "query": part,
                                 "part": f"{i + 1}/{len(parts)} · {part}" if len(parts) > 1 else ""})
        if named := A.company_in(parts[-1]) or A.company_in(query):
            st.session_state.active_corp = named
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
            error = _fetch_once()                # 배포 서버(Streamlit Cloud 등)는 처음 켤 때 드라이브에서 최종 자료를 받는다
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
                if message.get("part"):
                    html(f'<div class="gs-part">질문 {escape(message["part"])}</div>')
                if message["context"]:
                    note(f"앞 질문의 {message['context']} 기준으로 확인했어요.")
                    if message.get("prompt") and message["context"] == st.session_state.get("active_corp"):
                        st.button("전체 기업 기준으로 다시 보기", key=f"global_{slot}", icon=":material/public:",
                                  on_click=queue_question, args=(f"{GLOBAL_PREFIX} {message['prompt']}",))
                render(message["answer"], slot, detailed=detailed)
                trace = (message["answer"].stats or {}).get("think_trace")
                if trace:
                    with st.expander("어떻게 답을 만들었나요?", icon=":material/route:", expanded=False):
                        html('<div class="gs-trace">' + "".join(
                            f'<div><b>{escape(t["단계"])}</b>{escape(t["내용"])}</div>' for t in trace) + "</div>")
                        st.caption("규칙·자료·검사 단계가 남긴 기록이에요. AI가 쓴 문장이 아니라 같은 질문이면 같은 기록이 나와요.")


# 명시적 페이지 등록으로 이전 체크아웃에 남은 pages/도 메뉴에 추가되지 않는다.
st.set_page_config(page_title=BRAND, page_icon=str(LOGO_FILE) if LOGO_FILE.exists() else "📊", layout="wide")
st.navigation([st.Page(run, title=BRAND, default=True)], position="hidden").run()
