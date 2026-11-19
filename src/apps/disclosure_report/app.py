"""공시 리포트 화면 (P1) — 공시 1건을 골라 섹션 ①~⑧을 화면으로 본다.

이 앱이 답하는 질문
  - 이 공시가 났을 때 주가는 어떻게 반응했고, 과거 유사 공시와 비교하면 어디쯤인가?
  - 그 비교는 **어느 범위**에서 몇 건으로 한 것인가? (표본이 모자라면 모자란다고 보이는가)

설계: `docs/design/공시리포트-설계.md` (P1 = 화면 + ② 원문 수치 + ⑤ 발행조건)

**이 앱은 계산하지 않는다.** 숫자는 전부 아래 모듈이 만든 것을 읽어 보여 준다.
  src/agent/report.py        섹션 ①②③⑤⑦⑧ JSON + 템플릿 문장 + 금지 문장 검사
  src/agent/tools.py         ④ 비교 범위 단계적 확대(staged_stats) · 지속기간
  src/analysis/event_study.py  비교 집단 평균 경로와 신뢰구간(caar_band)
계산을 화면에 적으면 리포트·에이전트·논문 표의 숫자가 갈라진다(철칙 2).

띄우기
  pip install -r src/apps/disclosure_report/requirements.txt
  streamlit run src/apps/disclosure_report/app.py

데이터는 `DARTB_DATA` 또는 `data/DArtB_공시데이터`에서 찾는다(`fetch_data.py --set small`
+ `build_event_panel.py`가 만든 `analysis_market_adj/`가 있어야 한다).
"""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import streamlit as st

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
for d in (REPO / "src" / "agent", REPO / "src" / "analysis"):
    if str(d) not in sys.path:
        sys.path.insert(0, str(d))

import checklists as CL  # noqa: E402
import report as RP  # noqa: E402
import tools as T  # noqa: E402
from event_study import caar_band  # noqa: E402

PRE, POST = -5, 20          # 경로 그림 범위 — 가장 긴 CAR 창 (0,+20)에 사전 5일을 붙인다
DEMOS = [
    ("A. 한미반도체 공급계약 (2024-03-22)", "20240322800090"),
    ("B. 셀트리온 자기주식 취득결정 (2023-06-22)", "20230622000117"),
    ("C. 삼성전기 잠정실적 (2025-10-29)", "20251029800191"),
    ("표본 부족 장면 — 한화에어로 유상증자 (2025-04-18)", "20250418000538"),
    ("B′ 예비. POSCO홀딩스 자기주식 취득결과 (2024-08-01)", "20240801000207"),
]

st.set_page_config(page_title="공시 리포트", page_icon="📄", layout="wide")


# ---------------------------------------------------------------------------
# 데이터 읽기 (계산 없음)
# ---------------------------------------------------------------------------
@st.cache_data(show_spinner=False)
def load_panel() -> pd.DataFrame:
    return T._load_event_panel()


@st.cache_data(show_spinner=False)
def load_ar() -> pd.DataFrame | None:
    return RP._ar_panel()


@st.cache_data(show_spinner=False)
def peer_band(members: tuple[str, ...]):
    """비교 집단의 평균 누적 경로와 95% 구간. 계산은 event_study.caar_band가 한다."""
    ar = load_ar()
    if ar is None or not members:
        return None
    sub = ar[ar["rcept_no"].astype(str).isin(set(members))]
    if sub.empty:
        return None
    return caar_band(sub, start=PRE, end=POST)


@st.cache_data(show_spinner=False)
def one_path(rcept_no: str) -> pd.DataFrame | None:
    """이 공시의 누적 비정상수익률 경로. `report.py`가 창별 CAR과 합이 맞는지 이미 검사한다."""
    ar = load_ar()
    if ar is None:
        return None
    sub = ar[(ar["rcept_no"].astype(str) == str(rcept_no))
             & (ar["rel_day"] >= PRE) & (ar["rel_day"] <= POST)].sort_values("rel_day")
    if sub.empty:
        return None
    out = sub[["rel_day", "date", "ar"]].copy()
    out["cum"] = out["ar"].cumsum()
    return out


@st.cache_data(show_spinner=False)
def build_report(rcept_no: str, min_n: int, exclude_sub: bool) -> dict:
    rep = RP.report_json(rcept_no)
    row = load_panel()
    hit = row[row["rcept_no"].astype(str) == str(rcept_no)]
    if not hit.empty and hit.iloc[0].get("category"):
        r = hit.iloc[0]
        try:
            rep["4_peer_stats"] = T.staged_stats(
                str(r["category"]), subtype=(r.get("subtype") or None),
                debt_q=(r.get("debt_q3") or None), min_n=min_n,
                exclude_subsidiary=exclude_sub)
        except Exception as e:                                   # noqa: BLE001
            rep["4_peer_stats"] = {"error": f"{type(e).__name__}: {e}"}
    return rep


def pct(v, digits=2, signed=True) -> str:
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return "—"
    return f"{v * 100:+.{digits}f}%" if signed else f"{v * 100:.{digits}f}%"


# ---------------------------------------------------------------------------
# 사이드바 — 공시 고르기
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

st.sidebar.caption(f"읽는 산출물: `{Path(panel.attrs.get('source', '')).parent.name or '?'}` "
                   f"· 사건 {len(panel):,}건")

mode = st.sidebar.radio("고르는 방법", ["시연 사례", "기업·유형으로 찾기", "접수번호 직접"],
                        key="mode")
rcept_no = None
if mode == "시연 사례":
    label = st.sidebar.radio("사례", [d[0] for d in DEMOS], key="demo")
    rcept_no = dict((a, b) for a, b in DEMOS)[label]
elif mode == "기업·유형으로 찾기":
    corps = sorted(panel["corp_name"].dropna().astype(str).unique())
    corp = st.sidebar.selectbox("기업", corps, key="corp")
    sub = panel[panel["corp_name"].astype(str) == corp]
    cats = ["(전체)"] + sorted(sub["category"].dropna().astype(str).unique())
    cat = st.sidebar.selectbox("공시 유형", cats, key="cat")
    if cat != "(전체)":
        sub = sub[sub["category"].astype(str) == cat]
    sub = sub.sort_values("event_date", ascending=False)
    opts = {f"{r.event_date} · {str(r.report_nm)[:40]} · {r.rcept_no}": str(r.rcept_no)
            for r in sub.itertuples(index=False)}
    if opts:
        rcept_no = opts[st.sidebar.selectbox(f"공시 ({len(opts)}건)", list(opts), key="pick")]
    else:
        st.sidebar.warning("조건에 맞는 공시가 없습니다")
else:
    rcept_no = st.sidebar.text_input("접수번호 14자리", value="20240322800090",
                                     key="manual").strip()

st.sidebar.divider()
st.sidebar.subheader("비교 범위 설정")
min_n = st.sidebar.number_input("최소 표본 MIN_N", 5, 200, T.MIN_N, step=5, key="min_n",
                                help="이 건수를 처음 넘는 단계에서 비교를 멈춘다")
exclude_sub = st.sidebar.checkbox("자회사 공시 제외", value=True, key="excl",
                                  help="종속회사의 주요경영사항은 모회사 주주에게 다른 사건이다 "
                                       "(결정 B-3 대기)")
band_kind = st.sidebar.radio("신뢰구간", ["공시일 군집 보정 (주 결과)", "독립 가정 (비교용)"],
                             key="band")
st.sidebar.caption("ADR-015 시장조정모형 · ADR-016 군집 보정 t · 단독 사건만 비교")

if not rcept_no:
    st.title("공시 리포트")
    st.info("왼쪽에서 공시를 골라 주세요.")
    st.stop()

# ---------------------------------------------------------------------------
# 리포트 만들기
# ---------------------------------------------------------------------------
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
cond = rep.get("5_condition") or {}

# 금지 문장 검사 — 걸리면 **본문을 보여 주지 않는다** (철칙 4)
md = RP.to_markdown(rep)
hits = RP.check_banned(md)
if hits:
    st.error("금지 문장이 섞여 리포트를 표시하지 않습니다: " + ", ".join(hits))
    st.stop()

st.title(f"{ident['corp_name']} · {ident['report_nm']}")
st.caption(f"① 사건일 {ident['event_date']} (공시일 = 0일) · 접수번호 {ident['rcept_no']} · "
           f"유형 {ident.get('category')}"
           + (f" / {ident.get('subtype')}" if ident.get("subtype") else "")
           + f" · 가족 {rep.get('7_checklist', {}).get('family', '—')}")
chips = []
if ident.get("n_merged", 1) > 1:
    chips.append(f"같은 날 공시 {ident['n_merged']}건이 한 사건으로 묶임")
else:
    chips.append("단독 사건")
if ident.get("is_correction"):
    chips.append("정정공시")
if ident.get("later_corrected"):
    chips.append("나중에 정정됨")
if cond.get("debt_q3"):
    chips.append(f"부채비율 {cond['debt_q3']}")
st.write(" · ".join(chips))

# --- ③ 시장 반응 -----------------------------------------------------------
st.subheader("③ 시장 반응")
w = mkt.get("windows", {})
c1, c2, c3, c4 = st.columns(4)
c1.metric("CAR(0,+1) 주 결과", pct(w.get("CAR_0_1")),
          help="공시 당일과 다음 거래일 누적 비정상수익률 (ADR-004)")
std = (mkt.get("standardized") or {}).get("CAR_0_1")
c2.metric("사건 직전 σ로 표준화", f"{std:+.2f}σ" if std is not None else "—",
          help="사건 직전 [-60,-11] 잔차 표준편차 기준 (ADR-017)")
c3.metric("CAR(−5,−1) 사전", pct(w.get("CAR_-5_-1")), help="공시 전 구간 — 별도 결과로 본다")
c4.metric("CAR(0,+20)", pct(w.get("CAR_0_20")),
          help=f"관측 지평 {mkt.get('obs_max_rel_day')}거래일")

# --- CAR 경로 그래프 --------------------------------------------------------
mine = one_path(str(rcept_no))
members = tuple(peers.get("members") or ())
band = peer_band(members)
if mine is None:
    st.info("AR 패널이 없어 경로 그래프를 그리지 못했습니다 (`ar_panel.csv.gz` 필요).")
else:
    import plotly.graph_objects as go

    fig = go.Figure()
    if band is not None and len(band):
        lo, hi = ("lo_cl", "hi_cl") if band_kind.startswith("공시일") else ("lo", "hi")
        if band[lo].isna().all():            # 군집 열이 없으면 독립 가정으로 떨어진다
            lo, hi = "lo", "hi"
            st.caption("공시일 군집 열이 없어 독립 가정 구간을 그렸습니다.")
        fig.add_trace(go.Scatter(x=band["rel_day"], y=band[hi] * 100, mode="lines",
                                 line=dict(width=0), hoverinfo="skip", showlegend=False))
        fig.add_trace(go.Scatter(x=band["rel_day"], y=band[lo] * 100, mode="lines",
                                 line=dict(width=0), fill="tonexty",
                                 fillcolor="rgba(99,110,250,0.18)",
                                 name="비교 집단 평균의 95% 구간"))
        fig.add_trace(go.Scatter(x=band["rel_day"], y=band["CAAR"] * 100, mode="lines",
                                 line=dict(color="rgba(99,110,250,1)", width=2),
                                 name=f"비교 집단 평균 ({int(band['N'].max())}건)"))
    fig.add_trace(go.Scatter(x=mine["rel_day"], y=mine["cum"] * 100, mode="lines+markers",
                             line=dict(color="#d62728", width=2.5), marker=dict(size=5),
                             name="이 공시", customdata=mine[["date"]],
                             hovertemplate="%{customdata[0]} · %{x}일 · %{y:+.2f}%<extra></extra>"))
    fig.add_vline(x=0, line_dash="dot", line_color="#888")
    fig.add_hline(y=0, line_width=1, line_color="#ccc")
    fig.update_layout(height=430, margin=dict(l=10, r=10, t=30, b=10),
                      xaxis_title=f"공시일 기준 거래일 ({PRE} ~ +{POST})",
                      yaxis_title="누적 비정상수익률 (%)",
                      legend=dict(orientation="h", y=1.12, x=0),
                      hovermode="x unified")
    st.plotly_chart(fig, width="stretch")
    st.caption(f"누적은 {PRE}일부터 시작한다 — 0일 값에 사전 구간이 들어 있어 "
               f"사건창 CAR(0,+1)과 다른 숫자다. 띠는 "
               + ("공시일 군집 보정" if band_kind.startswith("공시일") else "독립 가정")
               + " 95% 구간이고 **평균이 흔들리는 범위**이지 개별 사건의 범위가 아니다.")

# --- ④ 비교 범위 통계 -------------------------------------------------------
st.subheader("④ 과거 유사 공시와 비교")
if peers.get("error"):
    st.warning(f"비교 통계를 만들지 못했습니다 — {peers['error']}")
elif not peers:
    st.info("비교 집단을 만들지 못했습니다 (유형 정보 없음).")
else:
    if peers.get("n_small"):
        st.warning(f"표본이 기준({peers['min_n']}건) 미만입니다 — "
                   f"{peers['n_calc']}건으로 계산한 **참고용** 수치입니다. "
                   "이 유형은 지금 표본으로 '보통 이렇다'를 말할 수 없습니다.")
    p1, p2, p3, p4 = st.columns(4)
    p1.metric("비교 범위", peers.get("level") or "—",
              help="하위유형×재무위험 → 하위유형 → 사건 가족 순으로 넓힌다")
    p2.metric("계산 가능 사건", f"{peers.get('n_calc', 0):,}건",
              delta=(f"찾은 {peers.get('n_found', 0):,}건"
                     if peers.get("n_found") != peers.get("n_calc") else None),
              delta_color="off")
    p3.metric("중앙값 CAR(0,+1)", pct(peers.get("median_car")))
    p4.metric("10~90분위", f"{pct(peers.get('p10'))} ~ {pct(peers.get('p90'))}")
    stages = peers.get("stages") or []
    if stages:
        st.dataframe(pd.DataFrame(stages).rename(
            columns={"level": "단계", "n_found": "찾은 사건", "n_calc": "계산 가능"}),
            hide_index=True, width="stretch")
        st.caption("범위 넓힌 순서 — " + " → ".join(
            f"{s['level']}({s['n_calc']}건)" for s in stages))
    if peers.get("n_subsidiary_excluded"):
        st.caption(f"자회사 공시 {peers['n_subsidiary_excluded']}건 제외 "
                   "(종속회사·자회사의 주요경영사항 — 모회사 주주에게는 다른 사건, 결정 B-3 대기)")

    # 유사 사례 목록
    if members:
        mem = panel[panel["rcept_no"].astype(str).isin(set(members))].copy()
        mem["CAR_0_1"] = pd.to_numeric(mem["CAR_0_1"], errors="coerce")
        mem = mem.sort_values("CAR_0_1", ascending=False)
        show = pd.DataFrame({
            "이 공시": ["★" if str(r) == str(rcept_no) else "" for r in mem["rcept_no"]],
            "기업": mem["corp_name"], "공시일": mem["event_date"],
            "공시명": mem["report_nm"].astype(str).str.slice(0, 44),
            "하위유형": mem.get("subtype"), "부채비율 분위": mem.get("debt_q3"),
            "CAR(0,+1)": (mem["CAR_0_1"] * 100).round(2),
            "접수번호": mem["rcept_no"],
        })
        with st.expander(f"유사 사례 목록 {len(show)}건 (CAR(0,+1) 내림차순)", expanded=True):
            st.dataframe(show, hide_index=True, width="stretch", height=320)
            st.download_button("목록 CSV", show.to_csv(index=False).encode("utf-8-sig"),
                               file_name=f"유사사례_{rcept_no}.csv", mime="text/csv")

# --- ② 공시 원문 수치 / ⑤ 조건 ---------------------------------------------
left, right = st.columns(2)
with left:
    st.subheader("② 공시 원문 수치")
    f = rep["2_facts"]
    if f.get("items"):
        st.dataframe(pd.DataFrame(f["items"]).astype(str), hide_index=True,
                     width="stretch")
    else:
        st.info("이 공시에서 뽑아 둔 수치가 없습니다 — **집계 없음**. "
                "항목 사전(items.py) 범위 밖이거나 표에서 찾지 못했습니다.")
    if f.get("derived"):
        st.dataframe(pd.DataFrame(f["derived"]).astype(str), hide_index=True,
                     width="stretch")
    if f.get("missing"):
        st.caption("빈칸: " + ", ".join(map(str, f["missing"])))
with right:
    st.subheader("⑤ 사건 시점 재무·발행조건")
    def as_text(v):
        # 표 한 칸에 숫자와 문자를 섞으면 Arrow 변환이 깨진다 — 전부 문자로 맞춘다
        if isinstance(v, float):
            return f"{v:,.4f}"
        if isinstance(v, int):
            return f"{v:,}"
        return str(v)

    rows = [("부채비율", cond.get("debt_ratio")), ("부채비율 3분위", cond.get("debt_q3")),
            ("이자보상배율", cond.get("icr")), ("log(자산총계)", cond.get("log_assets"))]
    st.dataframe(pd.DataFrame([{"항목": k, "값": as_text(v)} for k, v in rows if v is not None]),
                 hide_index=True, width="stretch")
    ot = cond.get("offer_terms") or {}
    if ot:
        st.dataframe(pd.DataFrame([{"항목": k, "값": as_text(v)} for k, v in ot.items()
                                   if v is not None]),
                     hide_index=True, width="stretch")
    elif str(ident.get("category")) == "증자감자":
        st.info("발행조건을 뽑지 못했습니다 — **집계 없음** (공시에 기준주가 칸이 없는 경우가 많다)")
    if cond.get("debt_ratio") is None:
        st.caption("사건 시점에 공개된 재무보고서가 없어 재무 조건이 비어 있습니다 "
                   "(ADR-018 한계 — 전체 25건)")

# --- ⑦ 확인할 점 / ⑧ 한계 --------------------------------------------------
cl = rep.get("7_checklist") or {}
if cl.get("lines"):
    st.subheader(f"⑦ 먼저 확인할 것 — {cl['family']}")
    for line in cl["lines"]:
        st.markdown(f"- {line}")
    st.caption("유형별로 미리 적어 둔 정적 체크리스트다 — 이 공시의 숫자가 아니다 "
               f"(checklists.py, 가족 {len(CL.CHECKLISTS)}개)")

st.subheader("⑧ 한계")
lim = rep.get("8_limits") or {}
for line in lim.get("notes", []):
    st.markdown(f"- {line}")
if lim.get("no_advice"):
    st.markdown(f"- {lim['no_advice']}")

with st.expander("리포트 전문 (마크다운) · JSON 내려받기"):
    st.download_button("리포트 .md", md.encode("utf-8"),
                       file_name=f"리포트_{rcept_no}.md", mime="text/markdown")
    import json as _json
    st.download_button("리포트 .json", _json.dumps(rep, ensure_ascii=False, indent=2).encode("utf-8"),
                       file_name=f"리포트_{rcept_no}.json", mime="application/json")
    st.code(md, language="markdown")

st.caption("투자 판단·주가 예측은 제공하지 않습니다. 과거 유사 공시의 반응 범위까지만 말합니다 (철칙 4).")
