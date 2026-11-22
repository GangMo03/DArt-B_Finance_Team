"""0단계 — 팀 최종 공시 데이터셋(DART_Final_Filing_Provenance.xlsx)이 바뀌면 분석 입력 공시 목록을 갱신한다.

이 스크립트가 답하는 질문
  - 팀이 최종 공시 목록에 공시를 추가·제외하면, 분리 파이프라인 입력(입력/공시목록_200.csv)에 어떻게 반영하나?
  - 반영하다가 조용히 빠지는 공시(유형표에 없는 서식, 유니버스 밖 기업 등)는 없나?

입력
  1) 최종 공시 데이터셋 xlsx — 시트 '공시 목록'(접수번호·선정 구분·공시 제목·공시 서식·기업 고유번호 …)
     선정 구분: 포함 → R9(분석 대상) / 엑셀 서식 미일치 → X(통제만) / 대표공시 보존 → R2(지분보고 대표, 통제)
  2) 현재 입력/공시목록_200.csv — 77,270건. 최종 데이터셋 15,058건 + 통제용 공시(정정·정기보고서·지분보고 등 R1~R8)
  3) market/market_of.csv(기업 코드), 유형분류/공시유형표_v3_200.csv(서식 → 유형)

하는 일 (결과를 보기 전에 정한 규칙을 그대로 따른다 — 사전고정_규칙_200기업.md 2절)
  - 최종 데이터셋에 새로 나온 접수번호 → 공시목록에 추가(규칙은 선정 구분으로)
  - 이미 있는 접수번호인데 선정 구분이 바뀜 → 규칙만 바꿈 (예: 통제 R5 → 포함 R9)
  - 예전엔 R9·X였는데 최종 데이터셋에서 빠짐 → X(통제만)로 내린다. 주가에는 영향을 줬을 수 있어 겹침 통제에는 남긴다
  - 기존 R2 대량보유 2만여 건은 최종 데이터셋에 대표 34건만 있으므로 빠져도 건드리지 않는다
  - 본문으로 방향을 정해야 하는 공시 목록(입력/본문필요_목록_200.csv)을 다시 만든다 → 1단계가 새 공시 본문만 받는다

멈추는 경우 (조용히 틀리지 않도록 — 고친 뒤 다시 실행)
  - 접수번호가 14자리 숫자가 아니거나 중복
  - 기업 고유번호가 200개 기업 밖
  - 처음 보는 '선정 구분' 값
  - 포함(R9) 공시의 서식이 유형표에 없음 → 그대로 두면 분석에서 빠진다. 유형표에 서식을 추가(기열·혁진 판단)하거나
    --unmapped-to-control 로 통제(X)로 돌린다

출력
  입력/공시목록_200.csv (갱신, 이전 판은 입력/_이전판/에 시각을 붙여 보관)
  입력/본문필요_목록_200.csv (갱신)
  입력/공시목록_변경기록.csv (추가·규칙변경·제외 — 누적)
  종료 코드 0 = 반영 완료(변경 0건 포함), 2 = 멈춤(메시지 확인)

사용
  python update_filings.py <최종공시.xlsx> [--dry-run] [--unmapped-to-control]
"""
from __future__ import annotations

import argparse
import re
import shutil
import sys
import time
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
LIST = ROOT / "입력" / "공시목록_200.csv"
NEED = ROOT / "입력" / "본문필요_목록_200.csv"
LOG = ROOT / "입력" / "공시목록_변경기록.csv"
MOF = ROOT / "market" / "market_of.csv"
TYPES = ROOT / "유형분류" / "공시유형표_v3_200.csv"
BODY_CUTOFF = "2026-09-30"          # prepare_200.py와 같음: 이 날 이후 공시는 본문을 받지 않는다(분석 끝 2026-08-31 + 사건창)
SEL2RULE = {"포함": "R9", "엑셀 서식 미일치": "X", "대표공시 보존": "R2"}
COLS = ["접수번호", "접수일", "기업", "서식", "공시 제목", "규칙", "자회사 공시", "corp_code"]


def stop(msg: str) -> None:
    print(f"\n[멈춤] {msg}\n", file=sys.stderr)
    sys.exit(2)


def form_map(t: pd.DataFrame) -> dict[str, str]:
    f2b = {}
    for _, r in t.iterrows():
        for f in filter(None, (x.strip() for x in str(r["서식"]).split(";"))):
            f2b[f] = r["기본유형"]
    return f2b


def norm_form(s: pd.Series) -> pd.Series:
    return s.fillna("").str.replace(r"\s*\(자율공시\)\s*$", "", regex=True).str.strip()


def body_list(L: pd.DataFrame, t: pd.DataFrame) -> pd.DataFrame:
    """prepare_200.py와 같은 규칙: 유형표에서 방향 판정이 '본문'인 기본유형의 R9 본인 공시."""
    body_bases = set(t.loc[t["방향판정"].str.startswith("본문"), "기본유형"]) | {"RUMOR", "INQUIRY"}
    base = norm_form(L["서식"]).map(form_map(t))
    m = L["규칙"].eq("R9") & L["자회사 공시"].eq("False") & base.isin(body_bases) & (L["접수일"] <= BODY_CUTOFF)
    out = L[m].assign(base=base[m])
    return out.rename(columns={"접수번호": "rcept_no", "기업": "firm", "접수일": "date", "서식": "form"})[
        ["rcept_no", "firm", "date", "form", "base"]]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("xlsx", type=Path)
    ap.add_argument("--dry-run", action="store_true", help="파일을 쓰지 않고 바뀔 내용만 보여 준다")
    ap.add_argument("--unmapped-to-control", action="store_true",
                    help="유형표에 없는 서식의 포함 공시를 멈추지 않고 통제(X)로 돌린다")
    a = ap.parse_args()

    P = pd.read_excel(a.xlsx, sheet_name="공시 목록", dtype=str)
    need_cols = {"접수번호", "선정 구분", "공시 제목", "공시 서식", "기업 고유번호"}
    if not need_cols <= set(P.columns):
        stop(f"'공시 목록' 시트에 열이 없음: {sorted(need_cols - set(P.columns))}")
    P = P.dropna(subset=["접수번호"]).copy()
    for c in P.columns:
        P[c] = P[c].astype(str).str.strip().replace({"nan": ""})
    bad = P[~P["접수번호"].str.fullmatch(r"\d{14}")]
    if len(bad):
        stop(f"접수번호 형식 오류 {len(bad)}건: {bad['접수번호'].head(10).tolist()}")
    dup = P[P["접수번호"].duplicated(keep=False)]
    if len(dup):
        stop(f"접수번호 중복 {dup['접수번호'].nunique()}개: {dup['접수번호'].unique()[:10].tolist()}")
    P["기업 고유번호"] = P["기업 고유번호"].str.zfill(8)
    unk = sorted(set(P["선정 구분"]) - set(SEL2RULE))
    if unk:
        stop(f"처음 보는 '선정 구분' 값 {unk} — 규칙(R코드)을 정해 SEL2RULE에 추가한 뒤 다시 실행")

    mo = pd.read_csv(MOF, dtype=str)
    corp2name = dict(zip(mo["corp_code"], mo["name"]))
    out_corp = P[~P["기업 고유번호"].isin(corp2name)]
    if len(out_corp):
        stop(f"200개 기업 밖 기업 고유번호 {out_corp['기업 고유번호'].nunique()}개 "
             f"({out_corp[['기업', '기업 고유번호']].drop_duplicates().head(10).to_dict('records')}) — 유니버스 확인 필요")

    L = pd.read_csv(LIST, dtype=str)
    t = pd.read_csv(TYPES, dtype=str).fillna("")
    f2b = form_map(t)
    P["규칙_new"] = P["선정 구분"].map(SEL2RULE)
    now = time.strftime("%Y-%m-%d %H:%M")
    logs: list[pd.DataFrame] = []

    def rec(df, what, before, after):
        return pd.DataFrame({"시각": now, "접수번호": df["접수번호"].values, "기업": df["기업"].values,
                             "변경": what, "이전": before if isinstance(before, str) else before.values,
                             "이후": after if isinstance(after, str) else after.values,
                             "공시 제목": df["공시 제목"].values})

    # 1) 새 공시
    new = P[~P["접수번호"].isin(L["접수번호"])]
    title = new["공시 제목"]
    form = new["공시 서식"].where(new["공시 서식"].ne(""),
                              title.str.replace(r"\(.*?\)", "", regex=True).str.replace(r"\s", "", regex=True))
    add = pd.DataFrame({
        "접수번호": new["접수번호"],
        "접수일": pd.to_datetime(new["접수번호"].str[:8], format="%Y%m%d").dt.strftime("%Y-%m-%d"),
        "기업": new["기업 고유번호"].map(corp2name),
        "서식": form, "공시 제목": title, "규칙": new["규칙_new"],
        "자회사 공시": title.str.contains("자회사의 주요경영사항|자회사의주요경영사항").map({True: "True", False: "False"}),
        "corp_code": new["기업 고유번호"]})[COLS]
    logs.append(rec(add, "추가", "", add["규칙"]))

    # 2) 선정 구분이 바뀐 기존 공시
    cur = L.set_index("접수번호")["규칙"]
    old = P[P["접수번호"].isin(L["접수번호"])]
    chg = old[old["규칙_new"].ne(old["접수번호"].map(cur))]
    logs.append(rec(chg.assign(기업=chg["기업 고유번호"].map(corp2name)), "규칙 변경",
                    chg["접수번호"].map(cur), chg["규칙_new"]))
    L2 = L.copy()
    L2.loc[L2["접수번호"].isin(chg["접수번호"]), "규칙"] = L2["접수번호"].map(dict(zip(chg["접수번호"], chg["규칙_new"])))

    # 3) 최종 데이터셋에서 빠진 포함(R9)·미일치(X) 공시 → X(통제만)
    gone = L2[L2["규칙"].eq("R9") & ~L2["접수번호"].isin(P["접수번호"])]
    logs.append(rec(gone, "최종 데이터셋에서 빠짐 → 통제(X)", "R9", "X"))
    L2.loc[L2["접수번호"].isin(gone["접수번호"]), "규칙"] = "X"

    L2 = pd.concat([L2, add], ignore_index=True)

    # 4) 유형표에 없는 서식의 포함 공시 — 그대로 두면 분석에서 조용히 빠진다
    r9 = L2["규칙"].eq("R9") & L2["자회사 공시"].eq("False")
    unm = L2[r9 & norm_form(L2["서식"]).map(f2b).isna()]
    if len(unm):
        msg = (f"포함(R9) 공시 {len(unm)}건의 서식이 유형표에 없음: "
               f"{norm_form(unm['서식']).value_counts().head(15).to_dict()}")
        if not a.unmapped_to_control:
            stop(msg + "\n  → 유형분류/공시유형표_v3_200.csv '서식' 열에 추가(유형 판단은 기열·혁진)하거나 "
                       "--unmapped-to-control 로 통제(X)로 돌린 뒤 다시 실행")
        print("[경고] " + msg + " → 통제(X)로 돌림")
        logs.append(rec(unm, "유형표에 없는 서식 → 통제(X)", "R9", "X"))
        L2.loc[unm.index, "규칙"] = "X"

    assert L2["접수번호"].is_unique and L2["기업"].notna().all()
    L2 = L2.sort_values(["기업", "접수일", "접수번호"]).reset_index(drop=True)
    need = body_list(L2, t)
    need_old = pd.read_csv(NEED, dtype=str) if NEED.exists() else pd.DataFrame(columns=["rcept_no"])
    new_body = set(need["rcept_no"]) - set(need_old["rcept_no"])

    print(f"최종 데이터셋 {len(P):,}건 · 선정 구분 {P['선정 구분'].value_counts().to_dict()}")
    print(f"공시목록 {len(L):,} → {len(L2):,}건 · 추가 {len(add)} · 규칙 변경 {len(chg)} · 통제로 내림 {len(gone)}"
          f" · 유형표 밖 {len(unm)}")
    print(f"규칙 {L2['규칙'].value_counts().to_dict()}")
    print(f"본문 필요 {len(need):,}건 (새로 받을 본문 {len(new_body)}건)")
    lg = pd.concat(logs, ignore_index=True) if logs else pd.DataFrame()
    if len(lg):
        print(lg.head(30).to_string(index=False))
    if a.dry_run:
        print("\n(--dry-run: 파일을 쓰지 않았다)")
        return
    if not len(lg):
        print("변경 없음 — 파일을 그대로 둔다")
        return
    bk = ROOT / "입력" / "_이전판"
    bk.mkdir(exist_ok=True)
    stamp = time.strftime("%Y%m%d_%H%M%S")
    shutil.copy(LIST, bk / f"공시목록_200_{stamp}.csv")
    if NEED.exists():
        shutil.copy(NEED, bk / f"본문필요_목록_200_{stamp}.csv")
    L2.to_csv(LIST, index=False, encoding="utf-8-sig")
    need.to_csv(NEED, index=False, encoding="utf-8-sig")
    lg.to_csv(LOG, mode="a", header=not LOG.exists(), index=False, encoding="utf-8-sig")
    print(f"\n반영 완료 — 이전 판: 입력/_이전판/*_{stamp}.csv · 변경기록: 입력/공시목록_변경기록.csv")


if __name__ == "__main__":
    main()
