"""공시 리포트 화면 — 공시 1건을 골라 "무슨 일이 있었고 주가가 어떻게 반응했나"를 본다.

이 앱이 답하는 질문
  - 이 공시가 났을 때 주가는 시장 대비 얼마나 움직였고, 그게 **큰 편인가 작은 편인가**?
  - 그 판단은 **무슨 기준**으로, **몇 건과 비교해서** 한 것인가?

설계: `docs/design/공시리포트-설계.md` · 판정 기준: `plain.py` 머리말(사전 고정)

**이 앱은 계산하지 않는다.** 숫자는 전부 아래가 만든 것을 읽어 온다(철칙 2).
  src/agent/report.py            섹션 ①②③⑤⑦⑧ + 템플릿 문장 + 금지 문장 검사
  src/agent/tools.py             ④ 비교 범위 단계적 확대 · 지속기간
  src/analysis/event_study.py    비교 집단 평균 경로(caar_band) · 10~90% 범위(caar_quantile_band)
화면이 하는 일은 **고르기·배치·쉬운 말로 옮기기**뿐이다.

띄우기
  pip install -r src/apps/disclosure_report/requirements.txt
  streamlit run src/apps/disclosure_report/app.py
"""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import streamlit as st

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
for d in (HERE, REPO / "src" / "agent", REPO / "src" / "analysis",
          REPO / "src" / "analysis" / "advanced"):
    if str(d) not in sys.path:
        sys.path.insert(0, str(d))

import checklists as CL  # noqa: E402
import plain as P  # noqa: E402
import report as RP  # noqa: E402
import tools as T  # noqa: E402
from event_study import caar_band, caar_quantile_band  # noqa: E402

PRE, POST, BASE = -5, 20, -1      # 그림 범위와 기준일 (공시 전날 = 0)
INK, FAINT = "#222222", "#B9BDC6"  # 이 공시(진한 회색) / 비교 집단(연한 회색)
FOOTER = "과거 사례를 정리해 보여 줍니다 · 미래 수익을 보장하지 않습니다 · 투자 권유가 아닙니다"

# 화면에 보이는 이름은 **내부 표시(A·B′·시연 사례) 없이** 공시 자체로만 적는다
CASES = [
    ("한화시스템 · 공급계약 (2024-06-18)", "20240618800106"),
    ("셀트리온 · 자기주식 취득 결정 (2023-06-22)", "20230622000117"),
    ("삼성전기 · 분기 실적 (2025-10-29)", "20251029800191"),
    ("한화에어로스페이스 · 유상증자 (2025-04-18)", "20250418000538"),
    ("한미반도체 · 공급계약 (2024-03-22)", "20240322800090"),
]

st.set_page_config(page_title="공시 리포트", page_icon="📄", layout="wide")


# ---------------------------------------------------------------------------
# 읽기 (계산 없음)
# ---------------------------------------------------------------------------
@st.cache_data(show_spinner=False)
def load_panel() -> pd.DataFrame:
    return T._load_event_panel()


@st.cache_data(show_spinner=False)
def load_ar() -> pd.DataFrame | None:
    return RP._ar_panel()


@st.cache_data(show_spinner=False)
def peer_bands(members: tuple[str, ...]):
    """비교 집단의 10~90% 범위와 평균 95% 구간. 둘 다 공시 전날을 0으로 맞춘다."""
    ar = load_ar()
    if ar is None or not members:
        return None, None
    sub = ar[ar["rcept_no"].astype(str).isin(set(members))]
    if sub.empty:
        return None, None
    return (caar_quantile_band(sub, start=PRE, end=POST, rebase_at=BASE),
            caar_band(sub, start=PRE, end=POST, rebase_at=BASE))


@st.cache_data(show_spinner=False)
def one_path(rcept_no: str) -> pd.DataFrame | None:
    """이 공시의 누적 경로(공시 전날 = 0). report.py가 창별 CAR과 합이 맞는지 이미 검사한다."""
    ar = load_ar()
    if ar is None:
        return None
    sub = ar[(ar["rcept_no"].astype(str) == str(rcept_no))
             & (ar["rel_day"] >= PRE) & (ar["rel_day"] <= POST)].sort_values("rel_day")
    if sub.empty:
        return None
    out = sub[["rel_day", "date", "ar"]].copy()
    out["cum"] = out["ar"].cumsum()
    base = out.loc[out["rel_day"] == BASE, "cum"]
    if len(base):
        out["cum"] = out["cum"] - float(base.iloc[0])
    return out


@st.cache_data(show_spinner=False)
@st.cache_data(show_spinner=False)
def _filing_terms(rcept_no: str) -> dict | None:
    """`meta/filing_terms.csv`에서 이 공시의 세부 조건 행 하나. 없으면 None (F4-2)."""
    import csv
    for root in T._data_roots():
        q = Path(root) / "meta" / "filing_terms.csv"
        if q.exists():
            with open(q, encoding="utf-8-sig") as f:
                for r in csv.DictReader(f):
                    if r.get("rcept_no") == str(rcept_no):
                        out = dict(r)
                        for k in ("할인율",):
                            try:
                                out[k] = float(out[k]) if out.get(k) else None
                            except ValueError:
                                out[k] = None
                        return out
            return None
    return None


def build_report(rcept_no: str, min_n: int, exclude_sub: bool) -> dict:
    rep = RP.report_json(rcept_no)
    df = load_panel()
    hit = df[df["rcept_no"].astype(str) == str(rcept_no)]
    if not hit.empty and hit.iloc[0].get("category"):
        r = hit.iloc[0]
        kw = dict(subtype=(r.get("subtype") or None), debt_q=(r.get("debt_q3") or None),
                  min_n=min_n, exclude_subsidiary=exclude_sub)
        try:
            rep["4_peer_stats"] = T.staged_stats(str(r["category"]), **kw)
        except Exception as e:                                   # noqa: BLE001
            rep["4_peer_stats"] = {"error": f"{type(e).__name__}: {e}"}
        try:
            # 20일 창은 **범위 밖인지 보는 보조 지표**다. 이게 없다고(열이 없거나
            # 관측이 모자라) 비교 통계 전체를 버리면 안 된다 — 실제로 그렇게 됐었다.
            rep["4_peer_stats_20"] = T.staged_stats(str(r["category"]), window="0_20", **kw)
        except Exception:                                        # noqa: BLE001
            rep["4_peer_stats_20"] = {}
    return rep


def term(key: str) -> str:
    """원래 용어 설명 — 툴팁에 넣는다."""
    return P.TERMS.get(key, ("", ""))[1]


# ---------------------------------------------------------------------------
# 공시 고르기
# ---------------------------------------------------------------------------
st.sidebar.header("공시 고르기")
try:
    panel = load_panel()
except FileNotFoundError as e:
    st.title("공시 리포트")
    st.info(f"데이터가 없습니다 — {e}\n\n"
            "`python src/pipeline/fetch_data.py --set small` 다음 "
            "`python src/analysis/build_event_panel.py`를 돌린 뒤 다시 띄워 주세요.")
    st.stop()

mode = st.sidebar.radio("고르는 방법", ["예시에서 고르기", "기업·유형으로 찾기", "접수번호 직접"],
                        key="mode")
rcept_no = None
if mode == "예시에서 고르기":
    label = st.sidebar.radio("공시", [c[0] for c in CASES], key="demo")
    rcept_no = dict(CASES)[label]
elif mode == "기업·유형으로 찾기":
    corps = sorted(panel["corp_name"].dropna().astype(str).unique())
    corp = st.sidebar.selectbox("기업", corps, key="corp")
    sub = panel[panel["corp_name"].astype(str) == corp]
    cats = ["(전체)"] + sorted(sub["category"].dropna().astype(str).unique())
    cat = st.sidebar.selectbox("공시 종류", cats, key="cat")
    if cat != "(전체)":
        sub = sub[sub["category"].astype(str) == cat]
    sub = sub.sort_values("event_date", ascending=False)
    opts = {f"{r.event_date} · {str(r.report_nm)[:40]}": str(r.rcept_no)
            for r in sub.itertuples(index=False)}
    if opts:
        rcept_no = opts[st.sidebar.selectbox(f"공시 ({len(opts)}건)", list(opts), key="pick")]
    else:
        st.sidebar.warning("조건에 맞는 공시가 없습니다")
else:
    rcept_no = st.sidebar.text_input("접수번호 14자리", value="20240618800106",
                                     key="manual").strip()

with st.sidebar.expander("고급 설정", expanded=False):
    min_n = st.number_input("최소 비교 표본", 5, 200, T.MIN_N, step=5, key="min_n",
                            help="이 건수를 처음 넘는 단계에서 비교를 멈춘다 (기본 30건)")
    exclude_sub = st.checkbox("자회사 공시 제외", value=True, key="excl",
                              help="종속회사의 주요경영사항은 모회사 주주에게 다른 사건이다 "
                                   "(결정 B-3 대기)")
    band_kind = st.radio("그래프 띠", ["비슷한 공시 10건 중 8건 범위", "평균의 95% 구간"],
                         key="band", help=term("10~90% 범위") + " / " + term("95% 구간"))
    st.caption(f"읽는 산출물: `{Path(panel.attrs.get('source', '')).parent.name or '?'}` · "
               f"사건 {len(panel):,}건 · ADR-015 시장조정모형 · ADR-016 공시일 군집 보정")

if not rcept_no:
    st.title("공시 리포트")
    st.info("왼쪽에서 공시를 골라 주세요.")
    st.stop()

try:
    rep = build_report(str(rcept_no), int(min_n), bool(exclude_sub))
except RP.ReportError as e:
    st.title("공시 리포트")
    st.error(str(e))
    st.stop()
except Exception as e:                                           # noqa: BLE001
    st.title("공시 리포트")
    st.error(f"리포트를 만들지 못했습니다 — {type(e).__name__}: {e}")
    st.stop()

ident, mkt = rep["1_identity"], rep["3_market_reaction"]
peers = rep.get("4_peer_stats") or {}
peers20 = rep.get("4_peer_stats_20") or {}
cond = rep.get("5_condition") or {}
facts = rep.get("2_facts") or {}
w = mkt.get("windows", {})
car01, car20 = w.get("CAR_0_1"), w.get("CAR_0_20")
z = (mkt.get("standardized") or {}).get("CAR_0_1")

md = RP.to_markdown(rep)
if RP.check_banned(md):
    st.error("금지 문장이 섞여 리포트를 표시하지 않습니다: " + ", ".join(RP.check_banned(md)))
    st.stop()

# --- 순위 (비교 집단 CAR 값에서 **세기만** 한다) ------------------------------
members = tuple(peers.get("members") or ())
mem = panel[panel["rcept_no"].astype(str).isin(set(members))].copy() if members else pd.DataFrame()
pct_rank = n_above = None
if len(mem) and car01 is not None:
    mem["CAR_0_1"] = pd.to_numeric(mem["CAR_0_1"], errors="coerce")
    vals = mem["CAR_0_1"].dropna()
    if len(vals):
        pct_rank = float((vals < car01).mean())
        n_above = int((vals > car01).sum())
small = bool(peers.get("n_small")) or not peers.get("n_calc")
car20_in = None
if car20 is not None and peers20.get("p10") is not None:
    car20_in = bool(peers20["p10"] <= car20 <= peers20["p90"])

# ---------------------------------------------------------------------------
# ① 무슨 공시인가 + 쉬운 요약
# ---------------------------------------------------------------------------
st.title(f"{ident['corp_name']} · {ident['report_nm']}")
bits = [f"공시일 {ident['event_date']}", f"접수번호 {ident['rcept_no']}",
        P.plain_category(ident.get("category"))]
if ident.get("n_merged", 1) > 1:
    bits.append(f"같은 날 공시 {ident['n_merged']}건이 함께 묶임")
if P.plain_debt_q(cond.get("debt_q3")):
    bits.append(P.plain_debt_q(cond.get("debt_q3")))
st.caption(" · ".join(bits))

lines = P.summary_lines(corp=ident["corp_name"], event_date=ident["event_date"],
                        category=ident.get("category"), items=facts.get("items") or [],
                        car_0_1=car01, z=z, n_calc=peers.get("n_calc"),
                        pct_rank=pct_rank, small_sample=small,
                        car_0_20=car20, car20_in_range=car20_in)
bad = RP.check_banned(" ".join(lines))
if bad:
    st.error("요약 문장에 금지 표현이 섞였습니다: " + ", ".join(bad))
else:
    st.info("**한눈에 보기**\n\n" + "\n\n".join(f"{i}. {t}" for i, t in enumerate(lines, 1)))

if car20_in is False:
    st.warning("**다른 요인이 섞였을 수 있습니다** — 20거래일 뒤 값이 비슷한 공시 "
               "10건 중 8건이 들어오는 범위를 벗어났습니다. 이 기간의 움직임을 "
               "이 공시 하나로 설명하지 않습니다.")

# --- ② 공시에 적힌 수치 (① 바로 아래) ---------------------------------------
st.subheader("공시에 적힌 수치")
if facts.get("items"):
    rows = []
    for it in facts["items"]:
        v, unit = it.get("값"), str(it.get("단위", ""))
        shown = P.money(v) if unit == "원" else (f"{v}%" if unit == "%" else
                                                 (f"{v:,}{unit}" if isinstance(v, (int, float)) else f"{v}{unit}"))
        rows.append({"항목": it.get("항목"), "값": shown,
                     "공시 원문 표기": str(it.get("원문표기") or it.get("행제목") or "")})
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
    if facts.get("derived"):
        st.dataframe(pd.DataFrame(facts["derived"]).astype(str), hide_index=True, width="stretch")
elif facts.get("원문미제공"):
    # DART가 원문 문서를 주지 않은 공시(no_doc). "아직 추출 대상이 아님"과 사유가 다르다 —
    # 섞어 쓰면 "곧 넣으면 된다"로 읽혀 사실과 어긋난다 (E1 깔때기 분석, 수집분 32건).
    st.warning("**이 공시는 DART가 원문 문서를 제공하지 않습니다**(원문 미제공). "
               "뽑을 원문 자체가 없어 비어 있습니다 — 항목 사전 문제가 아닙니다. "
               "주가 반응(③)은 원문 없이도 계산되므로 아래 내용은 그대로 유효합니다.")
else:
    st.info("이 공시에서 뽑아 둔 수치가 없습니다 — **집계 없음**. "
            "항목 사전에 없는 항목이거나 표에서 찾지 못했습니다.")
if facts.get("missing"):
    st.caption("못 뽑은 항목: " + ", ".join(
        f"{m.get('항목')}({m.get('상태')})" for m in facts["missing"][:6]))

# ---------------------------------------------------------------------------
# ③ 주가가 어떻게 움직였나
# ---------------------------------------------------------------------------
st.subheader("주가가 어떻게 움직였나")
c1, c2, c3 = st.columns(3)
c1.metric("공시 다음 날까지, 시장 대비", P.pct(car01), help=term("CAR"))
c2.metric("평소 변동폭 대비", f"{z:+.2f}배" if z is not None else "—", help=term("sigma"))
c3.metric("공시 전 5거래일, 시장 대비", P.pct(w.get("CAR_-5_-1")),
          help="공시 전 구간입니다. 미리 알려졌는지 보는 보조 지표로, 주 결과와 따로 봅니다")
if n_above is not None and not small:
    st.caption(P.rank_text(int(peers.get("n_calc") or 0), n_above))

mine = one_path(str(rcept_no))
qband, cband = peer_bands(members)
if mine is None:
    st.info("경로 그래프를 그릴 자료가 없습니다 (`ar_panel.csv.gz` 필요).")
else:
    import plotly.graph_objects as go

    use_q = band_kind.startswith("비슷한")
    band, lo, hi, band_name = ((qband, "q10", "q90", "비슷한 공시 10건 중 8건이 지나간 범위")
                               if use_q else
                               (cband, "lo_cl", "hi_cl", "비슷한 공시 평균의 95% 구간"))
    fig = go.Figure()
    if band is not None and len(band) and lo in band:
        fig.add_trace(go.Scatter(x=band["rel_day"], y=band[hi] * 100, mode="lines",
                                 line=dict(width=0), hoverinfo="skip", showlegend=False))
        fig.add_trace(go.Scatter(x=band["rel_day"], y=band[lo] * 100, mode="lines",
                                 line=dict(width=0), fill="tonexty",
                                 fillcolor="rgba(185,189,198,0.35)", name=band_name))
        mid = "q50" if use_q else "CAAR"
        if mid in band:
            fig.add_trace(go.Scatter(x=band["rel_day"], y=band[mid] * 100, mode="lines",
                                     line=dict(color=FAINT, width=2, dash="dash"),
                                     name=f"비슷한 공시 {'가운데값' if use_q else '평균'}"
                                          f" ({int(band['N'].max()):,}건)"))
    fig.add_trace(go.Scatter(x=mine["rel_day"], y=mine["cum"] * 100, mode="lines+markers",
                             line=dict(color=INK, width=3), marker=dict(size=5, color=INK),
                             name="이 공시", customdata=mine[["date"]],
                             hovertemplate="%{customdata[0]} · %{x}일 · %{y:+.2f}%<extra></extra>"))
    fig.add_vline(x=0, line_dash="dot", line_color="#999")
    fig.add_hline(y=0, line_width=1, line_color="#DDD")
    fig.update_layout(height=430, margin=dict(l=10, r=10, t=30, b=10), plot_bgcolor="white",
                      xaxis_title="공시일 기준 거래일 (공시 전날 = 0)",
                      yaxis_title="시장 대비 누적 수익률 (%)",
                      legend=dict(orientation="h", y=1.12, x=0), hovermode="x unified")
    fig.update_xaxes(gridcolor="#F0F0F0", zeroline=False)
    fig.update_yaxes(gridcolor="#F0F0F0", zeroline=False)
    st.plotly_chart(fig, width="stretch")
    st.caption("**공시 전날을 0으로 맞춘 그림입니다.** 0일 이후 선이 올라가면 시장보다 "
               "더 오른 것입니다. 띠는 " + band_name + "이고, 회색 점선은 비슷한 공시들의 "
               "가운데 경로입니다.")

# ---------------------------------------------------------------------------
# ④ 과거 비슷한 공시와 비교
# ---------------------------------------------------------------------------
st.subheader("과거 비슷한 공시와 비교")
if peers.get("error"):
    st.warning(f"비교 통계를 만들지 못했습니다 — {peers['error']}")
elif not peers:
    st.info("비교할 과거 공시를 찾지 못했습니다.")
else:
    if small:
        st.warning(f"비슷한 공시가 {peers.get('n_calc', 0)}건뿐입니다 "
                   f"(기준 {peers.get('min_n')}건) — **{P.SMALL_SAMPLE}**. "
                   "이 종류는 지금 자료로 '보통 이렇다'를 말할 수 없습니다.")
    p1, p2, p3 = st.columns(3)
    p1.metric("비교한 공시", f"{peers.get('n_calc', 0):,}건",
              help="하위유형 → 유형 → 비슷한 성격 묶음 순으로 넓혀 30건을 처음 넘는 데서 멈춘다")
    p2.metric("비교 범위", P.plain_level(peers.get("level")))
    p3.metric("그 공시들의 가운데값", P.pct(peers.get("median_car")),
              help="중앙값입니다. 평균은 몇 건의 큰 값에 끌려가 가운데값을 씁니다")
    if peers.get("p10") is not None:
        st.caption(f"비슷한 공시 10건 중 8건은 {P.pct(peers['p10'])} ~ {P.pct(peers['p90'])} "
                   f"사이였습니다.")
    if peers.get("n_subsidiary_excluded"):
        st.caption(f"자회사가 낸 공시 {peers['n_subsidiary_excluded']}건은 뺐습니다 — "
                   "모회사 주주에게는 다른 사건입니다.")

    if len(mem):
        show = pd.DataFrame({
            "이 공시": ["★" if str(r) == str(rcept_no) else "" for r in mem["rcept_no"]],
            "기업": mem["corp_name"], "공시일": mem["event_date"],
            "공시명": mem["report_nm"].astype(str).str.slice(0, 44),
            "시장 대비 (%)": (mem["CAR_0_1"] * 100).round(2), "접수번호": mem["rcept_no"],
        }).sort_values("시장 대비 (%)", ascending=False)
        with st.expander(f"비교에 쓴 공시 {len(show)}건 보기"):
            st.dataframe(show, hide_index=True, width="stretch", height=320)
            st.download_button("목록 CSV", show.to_csv(index=False).encode("utf-8-sig"),
                               file_name=f"비교공시_{rcept_no}.csv", mime="text/csv")

# --- 같은 기간 이 기업의 다른 공시 -------------------------------------------
near = pd.DataFrame()
if ident.get("corp_code"):
    same = panel[panel["corp_code"].astype(str) == str(ident["corp_code"])].copy()
    same["event_date"] = pd.to_datetime(same["event_date"], errors="coerce")
    d0 = pd.to_datetime(ident["event_date"])
    near = same[(same["rcept_no"].astype(str) != str(rcept_no))
                & ((same["event_date"] - d0).abs() <= pd.Timedelta(days=30))]
overlap = str(panel.loc[panel["rcept_no"].astype(str) == str(rcept_no), "overlap_20"]
              .astype(str).iloc[0]).lower() == "true" if "overlap_20" in panel else False
if len(near) or overlap:
    with st.expander(f"같은 기간 이 기업의 다른 공시 {len(near)}건 — 함께 읽어야 합니다",
                     expanded=False):
        st.caption("공시 전후 20거래일 안에 같은 기업의 다른 공시가 있으면 주가 움직임을 "
                   "한 공시의 효과로 가를 수 없습니다(겹침 플래그 `overlap_20`).")
        if len(near):
            n2 = near.assign(날짜=near["event_date"].dt.strftime("%Y-%m-%d"))
            st.dataframe(pd.DataFrame({"공시일": n2["날짜"], "공시명": n2["report_nm"].astype(str).str.slice(0, 50),
                                       "종류": n2["category"]}).sort_values("공시일"),
                         hide_index=True, width="stretch")

# ---------------------------------------------------------------------------
# 조건 · 확인할 점 · 지속기간 · 한계
# ---------------------------------------------------------------------------
left, right = st.columns(2)
with left:
    st.subheader("이 회사의 재무 상태")
    if cond.get("debt_ratio") is None:
        st.info("사건 시점에 공개된 재무보고서가 없어 비어 있습니다 (ADR-018 한계 — 전체 25건)")
    else:
        st.write(f"- 빚 부담: **{P.plain_debt_q(cond.get('debt_q3')) or '—'}** "
                 f"(부채비율 {cond['debt_ratio']:.2f}배)")
        if cond.get("icr") is not None:
            st.write(f"- 이자 갚을 여력: 영업이익이 이자비용의 **{cond['icr']:,.1f}배**")
        st.caption(term("부채비율"))
    ot = cond.get("offer_terms") or {}
    if ot:
        st.dataframe(pd.DataFrame([{"항목": k, "값": str(v)} for k, v in ot.items()
                                   if v is not None]), hide_index=True, width="stretch")
with right:
    cl = rep.get("7_checklist") or {}
    if cl.get("lines"):
        st.subheader("먼저 확인할 것")
        for line in cl["lines"]:
            st.markdown(f"- {line}")
        st.caption(f"'{cl['family']}' 묶음에 미리 적어 둔 확인 목록입니다 — "
                   "이 공시의 숫자가 아닙니다")

dur = peers.get("duration") or {}
st.subheader("반응이 얼마나 갔나")
whole = T.duration_stats(None)
if whole:
    c90 = whole.get("car90_day")
    st.write("- **전체 공시 기준**: 공시 뒤 움직임의 90%가 "
             + (f"**{int(c90)}거래일** 안에 나타났습니다." if c90 is not None else "집계되지 않았습니다.")
             + (f" 변동성은 최고 **{whole['vr_peak']:.2f}배**까지 커졌습니다."
                if whole.get("vr_peak") else ""))
st.caption("같은 종류(하위유형)·비슷한 성격 묶음 단위의 지속기간은 **집계 없음**입니다 — "
           "유형 단위 값은 '자세히 보기'에 있습니다 (ADR-017).")

st.subheader("이 수치를 읽을 때 주의할 점")
lim = rep.get("8_limits") or {}
for line in lim.get("notes", []):
    st.markdown(f"- {line}")
if lim.get("no_advice"):
    st.markdown(f"- {lim['no_advice']}")

# ---------------------------------------------------------------------------
# 자세히 보기 (원래 용어·원 수치)
# ---------------------------------------------------------------------------
with st.expander("자세히 보기 — 원래 용어와 원 수치"):
    st.markdown("**창별 누적 비정상수익률(CAR)**")
    st.dataframe(pd.DataFrame([{"창": k, "값": P.pct(v)} for k, v in w.items()]
                              + [{"창": k, "값": P.pct(v)} for k, v in (mkt.get("bhar") or {}).items()]),
                 hide_index=True, width="stretch")
    st.caption(f"사건 직전 σ(sigma_pre) {mkt.get('sigma_pre'):.4f} · "
               f"관측 지평 {mkt.get('obs_max_rel_day')}거래일 · 모형 {rep.get('model')} "
               f"({rep.get('source_dir')})" if mkt.get("sigma_pre") else "")
    # 조건부 반응 한 줄 (E8 / ADR-020 9절). 조회표가 없으면 조용히 건너뛴다 —
    # 이 화면은 e8_agent_line.py를 돌리지 않은 환경에서도 떠야 한다.
    try:
        import json as _json0

        import e8_agent_line as E8
        _tbl = E8.load_table()
        _fam = ident.get("category_group") or peers.get("category")
        _line = E8.conditional_line(_tbl, _fam, cond.get("debt_ratio"))
        # ADR-026 P3 — **3층 분리 출력**. 사실 / 모형의 말 / 경고를 섞지 않는다.
        _tl = E8.three_layer(_tbl, _fam, cond.get("debt_ratio"))
        st.markdown("**① 관찰된 과거 사실**")
        st.markdown(f"- {_tl['1층']}")
        if _tl.get("주의수준"):
            st.caption(f"종합 주의 수준: **{_tl['주의수준']}** "
                       "(분산도·기업영향력·추정안정성 3축, ADR-026)")
        if _tl.get("2층"):
            st.markdown("**② 통계모형 기반 조건부 추정**")
            st.markdown(f"- {_tl['2층']}")
        if _tl.get("꼬리경고"):
            st.markdown("**③ 꼬리위험 경고**")
            st.error(_tl["꼬리경고"])
        if _tl.get("3층"):
            st.markdown("**④ 판단 유보와 근거**")
            st.warning(f"⚠ {_tl['3층']}")
            for _r in _tl.get("근거", []):
                st.markdown(f"  - {_r}")
        # 재무위험 수준별 비교 (상/중/하 칸을 나란히) — 같은 공시라도 재무 상태에 따라
        # 과거 분포가 달랐는지 보여 준다. 평균이 아니라 중앙값·사분위다.
        _rows = []
        for _q in ("하(낮은위험)", "중", "상(높은위험)"):
            _c = _tbl["칸"].get(f"{_fam}|{_q}")
            if _c and _c.get("표본충분"):
                _rows.append({"재무위험": _q, "n": _c["n"], "기업": _c["기업수"],
                              "N_eff": round(_c.get("N_eff", float(_c["기업수"])), 1),
                              "중앙값": P.pct(_c["중앙값"]),
                              "25~75%": f"{_c['p25'] * 100:+.2f} ~ {_c['p75'] * 100:+.2f}%",
                              "하위10%": P.pct(_c["p10"])})
        if len(_rows) > 1:
            st.caption("재무위험 수준별 과거 반응 (같은 공시 묶음)")
            st.dataframe(pd.DataFrame(_rows), hide_index=True, width="stretch")
        st.caption(f"창 {_tbl['창']} · {_tbl['구간']} · 표본 {_tbl['표본']} · "
                   f"판정 보류 기준 {_tbl['판정보류_조건']['최소_표본']}건·"
                   f"{_tbl['판정보류_조건']['최소_기업수']}기업·BH q="
                   f"{_tbl['판정보류_조건']['BH_q']} (ADR-020). "
                   "과거 분포를 말할 뿐 **앞으로를 예측하지 않습니다**.")
        # F4-2: 이 공시의 세부 조건 + 같은 조건 과거 사례의 25~75% 사분위 범위.
        # 평균이 아니라 사분위를 쓰는 이유는 E3에서 어떤 칸도 평균이 0과 구분되지
        # 않았기 때문이다 — 사분위 범위는 비유의해도 참인 기술 통계다.
        try:
            _det = _json0.loads((Path(_tbl_dir := E8.C.advanced_dir(E8.C.find_root()))
                                 / E8.DETAIL_NAME).read_text(encoding="utf-8"))
            _terms = _filing_terms(str(rcept_no))
            _dl = E8.detail_line(_det, _terms, _fam, cond.get("debt_ratio"))
            if _dl.get("조건요약"):
                st.markdown(f"- 이 공시의 조건: **{_dl['조건요약']}**")
            if _dl.get("범위문장"):
                st.markdown(f"- {_dl['범위문장']}")
        except (FileNotFoundError, SystemExit):
            pass
        except Exception as _ex2:
            st.caption(f"세부 조건 비교를 불러오지 못했습니다: {type(_ex2).__name__}")
    except (FileNotFoundError, SystemExit):
        # SystemExit: 데이터 폴더를 못 찾았을 때 find_root()가 던진다. BaseException이라
        # `except Exception`으로는 안 잡히고 화면 전체가 죽는다 — 합성 데이터로 도는
        # 테스트 환경이 정확히 이 경우다.
        st.caption("조건부 반응 조회표가 없습니다 — "
                   "`python src/analysis/advanced/e8_agent_line.py`로 만듭니다.")
    except Exception as _ex:                       # 조회 실패가 화면 전체를 죽이지 않게
        st.caption(f"조건부 반응을 불러오지 못했습니다: {type(_ex).__name__}")

    st.markdown("**비교 범위를 넓힌 순서**")
    if peers.get("stages"):
        st.dataframe(pd.DataFrame(peers["stages"]).rename(
            columns={"level": "단계", "n_found": "찾은 사건", "n_calc": "계산 가능"}),
            hide_index=True, width="stretch")
    if dur:
        st.markdown(f"**지속기간 — 유형 단위 ({peers.get('category')})**")
        st.dataframe(pd.DataFrame([{"항목": k, "값": str(v)} for k, v in dur.items()
                                   if k in ("car_0_1", "car_2_5", "car_2_20", "car90_day",
                                            "settle_day", "vr_peak", "vr_normal_day", "scope")]),
                     hide_index=True, width="stretch")
    st.markdown("**용어**")
    for short, (word, desc) in P.TERMS.items():
        st.markdown(f"- **{word}** ({short}) — {desc}")
    st.markdown("**판정 기준 (사전 고정)**")
    st.markdown(f"- 반응 크기: 비교 집단 안 순위 하위 {P.SIZE_BINS[0]:.0%} `{P.SIZE_LABELS[0]}` / "
                f"{P.SIZE_BINS[0]:.0%}~{P.SIZE_BINS[1]:.0%} `{P.SIZE_LABELS[1]}` / "
                f"상위 {1 - P.SIZE_BINS[1]:.0%} `{P.SIZE_LABELS[2]}`")
    st.markdown(f"- 평소 변동폭 대비: |z| < {P.Z_BINS[0]:g} `{P.Z_LABELS[0]}` / "
                f"{P.Z_BINS[0]:g}~{P.Z_BINS[1]:g} `{P.Z_LABELS[1]}` / "
                f"{P.Z_BINS[1]:g} 이상 `{P.Z_LABELS[2]}`")
    st.markdown(f"- 비교 표본이 {peers.get('min_n', T.MIN_N)}건 미만이면 **판정하지 않습니다** "
                f"(`{P.SMALL_SAMPLE}`)")
    import json as _json
    st.download_button("리포트 .md", md.encode("utf-8"), file_name=f"리포트_{rcept_no}.md",
                       mime="text/markdown")
    st.download_button("리포트 .json",
                       _json.dumps(rep, ensure_ascii=False, indent=2).encode("utf-8"),
                       file_name=f"리포트_{rcept_no}.json", mime="application/json")

st.divider()
st.caption(FOOTER)
