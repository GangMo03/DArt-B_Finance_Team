"""Run: python -m streamlit run app.py"""
from __future__ import annotations

import hashlib
import json

import pandas as pd
import plotly.express as px
import streamlit as st

from core import (DIMENSIONS, FIELDS, ROOT, aggregate, demo_data, guess_mapping,
                  join_car, make_database, normalize, read_records, timeline, validate_car)

st.set_page_config(page_title="DArt-B · 공시 탐색", page_icon="📊", layout="wide")
px.defaults.template = "plotly_white"
px.defaults.color_discrete_sequence = ["#2563eb", "#0d9488", "#f59e0b", "#8b5cf6", "#ef4444", "#64748b"]
st.markdown("""<style>
.block-container {padding-top:2rem; max-width:1600px;}
[data-testid=stMetric] {border:1px solid #e2e8f0;padding:16px;border-radius:12px;}
h1,h2,h3 {letter-spacing:-.04em;}
</style>""", unsafe_allow_html=True)


def csv_bytes(frame):
    return frame.to_csv(index=False).encode("utf-8-sig")


def chart(fig):
    fig.update_layout(margin=dict(l=10, r=10, t=25, b=10), legend_title_text="", height=420)
    st.plotly_chart(fig, width="stretch")


st.title("DArt-B  /  공시 탐색실")
st.caption("회사 · 섹터 · 날짜 · 공시 유형을 조합해 패턴을 찾고, 공시 한 건까지 내려가 확인합니다.")

with st.sidebar:
    st.header("데이터")
    mode = st.radio("데이터 소스", ["예시 데이터", "내 파일 업로드"])
    uploads = st.file_uploader("공시 CSV / JSON / JSONL · 여러 파일 가능", type=["csv", "json", "jsonl", "ndjson"],
                               accept_multiple_files=True) if mode == "내 파일 업로드" else []
    st.caption("파일은 이 앱을 실행한 서버의 메모리에서 처리합니다. 공유 서버 사용 시 같은 서버로 전송됩니다.")

if mode == "예시 데이터":
    raw = demo_data()
    st.warning("예시 모드 · 가상 기업과 생성 데이터입니다. 실제 시장 인사이트로 해석하지 마세요. CAR은 포함하지 않습니다.")
else:
    if not uploads:
        st.info("왼쪽에서 공시 파일을 올리면 시작합니다. 파싱 담당자에게 받은 파일의 컬럼을 아래 표준 필드에 연결하면 됩니다.")
        st.download_button("공시 CSV 양식 다운로드", (ROOT / "templates/filings.csv").read_bytes(), "filings.csv", "text/csv")
        st.stop()
    tables = []
    for upload in uploads:
        try:
            tables.append(read_records(upload.getvalue(), upload.name))
        except (ValueError, UnicodeDecodeError, pd.errors.ParserError) as exc:
            st.error(f"{upload.name}: {exc}")
            st.stop()
    raw = pd.concat(tables, ignore_index=True)

columns = [column for column in raw if not column.startswith("__")]
defaults = guess_mapping(columns)
with st.expander("원본 구조 확인 · 컬럼 연결", expanded=mode == "내 파일 업로드"):
    st.caption("자동 선택은 후보입니다. 실제 의미를 확인해 연결하세요. event_type에는 분류 컬럼을 연결하고, 제목은 report_name에 연결합니다.")
    st.dataframe(raw[columns].head(8), width="stretch")
    mapping = {}
    options = ["(연결 안 함)"] + columns
    left, right = st.columns(2)
    identity = hashlib.sha256("|".join(columns).encode()).hexdigest()[:12]
    for index, (field, (label, aliases)) in enumerate(FIELDS.items()):
        with [left, right][index % 2]:
            selection = st.selectbox(label, options, index=options.index(defaults[field]) if defaults[field] else 0,
                                     key=f"map_{identity}_{field}")
            mapping[field] = None if selection == "(연결 안 함)" else selection
    st.caption("중첩 객체는 metadata.corp_code처럼 점으로 펼칩니다. 중첩 목록은 자동으로 행을 늘리지 않고 원본에 보존합니다.")
    st.code(raw.iloc[0]["__raw_json"], language="json")

try:
    data, rejected, quality = normalize(raw, mapping)
except (ValueError, KeyError) as exc:
    st.error(str(exc))
    st.stop()

with st.sidebar:
    st.header("공통 필터")
    st.caption("빈 선택 = 결과 없음. 모두 보려면 모든 항목을 선택하세요.")
    if data.empty:
        st.error("유효한 공시가 없습니다. 데이터 점검 탭을 확인하세요.")
    low = data.rcept_date.min().date() if not data.empty else pd.Timestamp("2025-01-01").date()
    high = data.rcept_date.max().date() if not data.empty else low
    date_range = st.date_input("공시 날짜 범위", value=(low, high), min_value=low, max_value=high)
    if len(date_range) != 2:
        st.info("시작일과 종료일을 선택해 주세요.")
        st.stop()
    start, end = date_range
    sector_options = sorted(data.sector.unique())
    sectors = st.multiselect("섹터", sector_options, default=sector_options)
    company_options = data[["corp_code", "corp_name"]].drop_duplicates().sort_values("corp_name")
    company_labels = {row.corp_code: f"{row.corp_name} [{row.corp_code}]" for row in company_options.itertuples()}
    companies = st.multiselect("회사", list(company_labels), default=list(company_labels), format_func=company_labels.get)
    type_options = sorted(data.event_type.unique())
    types = st.multiselect("공시 유형", type_options, default=type_options)
    query = st.text_input("공시 제목 검색", placeholder="문자열 그대로 검색")

selected = data[data.sector.isin(sectors) & data.corp_code.isin(companies) & data.event_type.isin(types)
                & data.rcept_date.between(pd.Timestamp(start), pd.Timestamp(end))]
if query:
    selected = selected[selected.report_name.str.contains(query, case=False, regex=False)]

cards = st.columns(4)
cards[0].metric("선택한 공시", f"{len(selected):,}건")
cards[1].metric("회사", f"{selected.corp_code.nunique():,}개")
cards[2].metric("공시 유형", f"{selected.event_type.nunique():,}개")
cards[3].metric("유형 미분류", f"{selected.event_type.eq('미분류').mean() * 100:.1f}%" if len(selected) else "—")
st.caption(f"전체 유효 공시 {len(data):,}건 중 선택 결과 · 달력 날짜 기준 · 수집 범위가 시장 전체라는 의미는 아닙니다.")

tabs = st.tabs(["자유 집계", "시간 변화", "공시 원문", "CAR 연결", "데이터 점검 · DB"])

with tabs[0]:
    st.subheader("보고 싶은 기준으로 묶기")
    st.caption("네 개의 DB를 만들지 않고, 같은 공시 데이터를 여러 차원으로 GROUP BY합니다.")
    preset = st.radio("빠른 보기", ["회사별", "섹터별", "날짜별", "공시 유형별", "직접 조합"], horizontal=True)
    presets = {"회사별": ["회사", "공시 유형"], "섹터별": ["섹터", "공시 유형"],
               "날짜별": ["날짜", "공시 유형"], "공시 유형별": ["공시 유형"]}
    dims = st.multiselect("GROUP BY 기준", list(DIMENSIONS), default=["섹터", "공시 유형"]) if preset == "직접 조합" else presets[preset]
    grain = st.selectbox("날짜 집계 단위", ["일", "주", "월", "분기"], index=2, key="group_grain")
    if not selected.empty and dims:
        grouped = aggregate(selected, dims, grain)
        top = st.slider("차트에 표시할 상위 그룹 수", 5, 40, 15)
        shown = grouped.head(top).copy()
        # Use all dimensions in the chart label; retain company identifier.
        keys = [column for column in shown if column not in ("공시 건수", "비중(%)")]
        shown["그룹"] = shown[keys].astype(str).agg(" / ".join, axis=1)
        chart(px.bar(shown.sort_values("공시 건수"), y="그룹", x="공시 건수", orientation="h",
                     hover_data=["비중(%)"], color_discrete_sequence=["#2563eb"]))
        st.caption("차트는 상위 그룹만 표시합니다. 아래 표와 다운로드에는 모든 그룹이 포함됩니다. 비중의 분모는 필터 적용 후 전체 공시 수입니다.")
        st.dataframe(grouped, width="stretch", hide_index=True)
        st.download_button("집계 CSV 다운로드", csv_bytes(grouped), "grouped_filings.csv", "text/csv")
        st.subheader("공시 구성 비교")
        axis = st.selectbox("비교할 기준", ["회사", "섹터"], key="heat_axis")
        temp = selected.copy()
        temp["대상"] = temp.corp_name + " [" + temp.corp_code + "]" if axis == "회사" else temp.sector
        matrix = pd.crosstab(temp["대상"], temp.event_type)
        matrix = matrix.loc[matrix.sum(axis=1).sort_values(ascending=False).head(25).index]
        show_share = st.toggle("대상별 구성비(%)로 보기")
        if show_share:
            matrix = matrix.div(matrix.sum(axis=1), axis=0) * 100
        chart(px.imshow(matrix, aspect="auto", color_continuous_scale="Blues",
                        labels={"color": "비중(%)" if show_share else "건수"}))
        st.caption("공시 수 기준 상위 25개 대상입니다. 구성비는 각 대상의 공시 건수를 분모로 계산합니다.")
    else:
        st.info("조건에 맞는 공시가 없거나 집계 기준이 선택되지 않았습니다.")

with tabs[1]:
    st.subheader("언제, 어떤 공시가 늘었을까?")
    left, right = st.columns(2)
    grain = left.selectbox("기간 단위", ["일", "주", "월", "분기"], index=2, key="trend_grain")
    split = right.selectbox("선을 나눌 기준", ["전체", "회사", "섹터", "공시 유형"])
    if not selected.empty:
        trend = timeline(selected, split, grain, start, end)
        rank = trend.groupby("series")["공시 건수"].sum().sort_values(ascending=False).index
        lines = st.multiselect("표시할 선 · 기본 상위 8개", list(rank), default=list(rank[:8]))
        visible = trend[trend.series.isin(lines)]
        if not visible.empty:
            metric = st.radio("Y축", ["공시 건수", "전기 대비 증감(건)", "전기 대비 증감률(%)"], horizontal=True)
            chart(px.line(visible, x="period", y=metric, color="series", markers=True,
                          labels={"period": "공시 기간 시작일", "series": "분류"}))
            st.dataframe(visible, width="stretch", hide_index=True)
        st.caption("주 단위는 월요일 시작. 전기는 바로 앞 달력 구간입니다. 전기 건수가 0이면 증감률은 결측으로 둡니다. 처음·마지막 구간이 일부 기간이면 직접 비교에 주의하세요.")
        st.caption("비어 있는 기간의 0은 입력 자료에서 관측된 공시가 0건이라는 뜻입니다. 수집 누락 여부는 별도로 확인해야 합니다.")
        st.download_button("전체 시계열 CSV 다운로드", csv_bytes(trend), "filing_timeline.csv", "text/csv")
    else:
        st.info("조건에 맞는 공시가 없습니다.")

with tabs[2]:
    st.subheader("공시 한 건까지 확인")
    if not selected.empty:
        displayed = selected.sort_values("rcept_date", ascending=False)
        st.dataframe(displayed.drop(columns=["raw_json"]), width="stretch", hide_index=True)
        labels = {row.rcept_no: f"{row.rcept_date:%Y-%m-%d} · {row.corp_name} · {row.report_name} [{row.rcept_no}]"
                  for row in displayed.itertuples()}
        receipt = st.selectbox("원본을 확인할 공시", list(labels), format_func=labels.get)
        record = displayed[displayed.rcept_no == receipt].iloc[0]
        st.json(json.loads(record.raw_json))
        st.caption("원본 = 업로드된 레코드. DART 본문 전체가 포함되어 있는지는 파싱 결과에 따라 다릅니다.")
        st.download_button("선택 공시 데이터 CSV 다운로드", csv_bytes(displayed), "filtered_filings.csv", "text/csv")
    else:
        st.info("조건에 맞는 공시가 없습니다.")

with tabs[3]:
    st.subheader("같은 공시번호로 CAR 붙이기")
    st.caption("이 화면은 계산된 CAR을 연결합니다. 주가 수집·기대수익률 추정·CAR 계산은 수행하지 않습니다.")
    st.download_button("CAR CSV 양식 다운로드", (ROOT / "templates/car_results.csv").read_bytes(), "car_results.csv", "text/csv")
    car_file = st.file_uploader("CAR 결과 파일", type=["csv", "json", "jsonl"], key="car_upload")
    units = st.radio("파일 속 CAR 단위", ["소수 · 0.03 = 3%", "퍼센트 · 3 = 3%"], horizontal=True)
    if car_file:
        try:
            car = validate_car(read_records(car_file.getvalue(), car_file.name), units.startswith("퍼센트"))
            if car.empty:
                raise ValueError("CAR 파일에 데이터 행이 없습니다.")
            run = st.selectbox("분석 설정 ID · 같은 ID는 같은 모델/설정이어야 함", sorted(car.analysis_id.unique()))
            window_options = sorted(set(zip(car.loc[car.analysis_id == run, "window_start"], car.loc[car.analysis_id == run, "window_end"])))
            window = st.selectbox("분석 구간 · 공시 기준 거래일", window_options, format_func=lambda x: f"[{x[0]:+d}, {x[1]:+d}]")
            merged = join_car(selected, car, run, *window)
            matched = merged[merged["_merge"] == "both"].copy()
            unknown = car.loc[~car.rcept_no.isin(data.rcept_no), "rcept_no"].nunique()
            st.write(f"선택한 공시 {len(selected):,}건 중 CAR 연결 {len(matched):,}건 · 전체 공시에서 찾을 수 없는 CAR 공시번호 {unknown:,}개")
            if unknown:
                st.warning("찾을 수 없는 공시번호는 결과에서 제외됩니다. 공시 데이터 범위와 ID를 확인하세요.")
            if len(matched):
                matched["CAR(%)"] = matched.car * 100
                by = st.selectbox("CAR 비교 기준", ["공시 유형", "섹터", "회사"])
                col = DIMENSIONS[by]
                if by == "회사":
                    matched["company_label"] = matched.corp_name + " [" + matched.corp_code + "]"
                    col = "company_label"
                chart(px.box(matched, x=col, y="CAR(%)", points="all", hover_data=["rcept_no", "corp_name", "rcept_date"]))
                summary = matched.groupby(col)["CAR(%)"].agg(표본수="count", 평균="mean", 중앙값="median", 표준편차="std").reset_index()
                st.dataframe(summary, width="stretch", hide_index=True)
                scatter = matched.sort_values("rcept_date")
                chart(px.scatter(scatter, x="rcept_date", y="CAR(%)", color="event_type",
                                 hover_data=["rcept_no", "corp_name"], labels={"rcept_date": "공시 날짜"}))
                st.download_button("공시 + CAR 연결 결과 다운로드", csv_bytes(merged.drop(columns="_merge")), "filings_with_car.csv", "text/csv")
            else:
                st.info("선택 조건과 분석 설정에 연결되는 CAR이 없습니다.")
            st.caption("분포와 평균은 탐색용 기술통계입니다. 사건 중복·표본 편중·수집 범위를 확인한 뒤 해석하세요. 서로 다른 공시의 CAR을 선으로 연결하지 않습니다.")
        except (ValueError, KeyError, UnicodeDecodeError, pd.errors.MergeError, pd.errors.ParserError) as exc:
            st.error(str(exc))
    else:
        st.info("CAR이 없어도 공시 빈도와 구성을 먼저 탐색할 수 있습니다. 실제 CAR 파일이 오면 공시번호로 연결하세요.")

with tabs[4]:
    st.subheader("원본에서 집계까지 확인")
    stats = {"입력 행": quality["input_rows"], "유효 공시": quality["valid_rows"],
             "거절 행": quality["rejected_rows"], "동일 내용 중복 제거": quality["exact_duplicates"],
             "내용 충돌 공시번호": quality["conflicting_ids"]}
    st.dataframe(pd.DataFrame([stats]), hide_index=True, width="stretch")
    st.caption("공시번호 중복은 건수를 부풀리지 않도록 처리합니다. 같은 번호의 내용이 다르면 임의로 고르지 않고 모두 거절합니다.")
    if len(rejected):
        st.dataframe(rejected.drop(columns=["__raw_json"], errors="ignore"), width="stretch")
        st.download_button("거절 행 CSV 다운로드", csv_bytes(rejected), "rejected_rows.csv", "text/csv")
    if quality["master_conflicts"]:
        st.warning("같은 기업코드의 회사명·섹터·종목코드가 충돌합니다. SQLite 내보내기 전 기업 기준표를 확정하세요.")
        st.write(quality["master_conflicts"])
    if not data.empty:
        st.write("기간 범위:", f"{data.rcept_date.min():%Y-%m-%d} ~ {data.rcept_date.max():%Y-%m-%d}")
        st.write("섹터 미분류:", f"{data.sector.eq('미분류').sum():,}건")
        st.write("유형 미분류:", f"{data.event_type.eq('미분류').sum():,}건")
        fingerprint = hashlib.sha256(csv_bytes(data)).hexdigest()
        if st.button("전체 유효 공시로 SQLite DB 만들기", disabled=bool(quality["master_conflicts"])):
            st.session_state["db_export"] = (fingerprint, make_database(data, quality))
        saved = st.session_state.get("db_export")
        if saved and saved[0] == fingerprint:
            st.download_button("SQLite DB 다운로드", saved[1], "disclosures.sqlite", "application/vnd.sqlite3")
        st.caption("DB 내보내기는 모든 유효 공시를 저장합니다. 화면 필터는 적용하지 않습니다. 이 버전에서 업로드한 CAR은 연결 CSV로만 내보내며 DB의 CAR·주가 테이블은 비어 있습니다.")
        st.download_button("전체 표준화 공시 CSV 다운로드", csv_bytes(data), "normalized_filings.csv", "text/csv")
    with st.expander("DB 스키마 · 수정할 SQL"):
        st.code((ROOT / "schema.sql").read_text(encoding="utf-8"), language="sql")
    with st.expander("GROUP BY 쿼리 예시"):
        st.code((ROOT / "queries.sql").read_text(encoding="utf-8"), language="sql")
    st.info("지금은 대표 공시 유형 1개를 사용하는 임시 계약입니다. 파싱 담당자와 정정공시, 복수 사건, 유형별 숫자·단위·분류 기준을 합의한 뒤 확장하세요.")
