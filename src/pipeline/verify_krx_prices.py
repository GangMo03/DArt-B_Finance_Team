"""
KRX 정규장 교체 패널(`market/prices_krx.csv`) 독립 검증 — 파일을 쓰지 않고 결과만 출력한다.

이 모듈이 답하는 질문
  - 기업 50개와 티커가 universe·DART·KRX 자료에서 서로 맞는가?
  - 원본 `prices.csv`와 교체본의 차이는 정확히 어디이고, `prices_krx_changes.csv` 목록과 같은가?
  - 바뀐 값은 KRX 원본과 원 단위까지 같은가? 바꾸지 않은 기간·열은 그대로인가?

왜 따로 두나
  `krx_fix_prices.py`가 스스로 하는 검증과 **코드를 공유하지 않는다.** 같은 코드로 만들고
  같은 코드로 확인하면 같은 실수를 놓친다. 이 스크립트는 KRX 원본 JSON·universe·prices.csv에서
  처음부터 다시 계산한다(수정계수 공식만 KRX 정의라 같다).

쓰는 법
  python src/pipeline/verify_krx_prices.py        # 실패 항목이 있으면 종료 코드 1

  필요한 파일(데이터 폴더): meta/universe.csv · meta/universe_candidates.csv · meta/corp_codes.csv ·
  market/market_of.csv · market/prices.csv · market/prices_krx.csv · market/prices_krx_changes.csv ·
  market/krx_raw/*.json (`krx_fix_prices.py fetch`로 받은 KRX 원본)
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "analysis"))
from paths import data_file  # noqa: E402

START = "2026-09-14"
BASE_DAY = "2026-10-30"      # 유니버스 기준일 (CLAUDE.md 데이터 범위)
KEY = ["date", "stock_code"]
OHLC = {"open": "TDD_OPNPRC", "high": "TDD_HGPRC", "low": "TDD_LWPRC", "close": "TDD_CLSPRC"}

results: list[tuple[str, bool]] = []


def check(name: str, cond, detail: str = "") -> None:
    results.append((name, bool(cond)))
    print(f"  [{'O' if cond else 'X'}] {name}" + (f" — {detail}" if detail else ""))


def norm(s) -> str:
    return re.sub(r"\s|\(주\)|㈜", "", str(s)).upper()


def read(*parts, **kw) -> pd.DataFrame:
    return pd.read_csv(data_file(*parts), encoding="utf-8-sig", **kw)


def load_krx() -> dict[str, pd.DataFrame]:
    out = {}
    for f in sorted(data_file("market", "krx_raw").glob("*.json")):
        d = f"{f.stem[:4]}-{f.stem[4:6]}-{f.stem[6:]}"
        out[d] = pd.DataFrame(json.loads(f.read_text(encoding="utf-8"))["OutBlock_1"])
    if not out:
        raise SystemExit("KRX 원본이 없습니다. 먼저 `python src/pipeline/krx_fix_prices.py fetch`")
    return out


def main() -> int:
    U = read("meta", "universe.csv", dtype=str)
    C = read("meta", "universe_candidates.csv", dtype=str)
    CC = read("meta", "corp_codes.csv", dtype=str)
    MO = read("market", "market_of.csv", dtype=str)
    OLD = read("market", "prices.csv", dtype={"stock_code": str, "date": str})
    NEW = read("market", "prices_krx.csv", dtype={"stock_code": str, "date": str})
    CH = read("market", "prices_krx_changes.csv", dtype={"stock_code": str, "date": str})
    K = load_krx()
    codes = set(U.stock_code)

    # ------------------------------------------------------------------ 1
    print("\n=== 1. 기업 50개 ===")
    check("universe.csv: 50행, 티커·corp_code 중복 없음, 전부 include·KOSPI",
          len(U) == 50 and U.stock_code.is_unique and U.corp_code.is_unique
          and (U.decision == "include").all() and (U.market == "KOSPI").all())
    for name, df in (("prices.csv", OLD), ("prices_krx.csv", NEW), ("market_of.csv", MO)):
        check(f"{name} 종목 집합 = universe 50개", set(df.stock_code) == codes, f"{df.stock_code.nunique()}종목")
    if BASE_DAY in K:
        k = K[BASE_DAY].copy()
        k = k[k.MKT_NM == "KOSPI"].assign(mc=lambda x: x.MKTCAP.astype(float)).sort_values("mc", ascending=False).reset_index(drop=True)
        excl = set(C.loc[C.decision == "exclude", "stock_code"])       # 우선주·금융 (universe_candidates 판정)
        pref = k.ISU_NM.str.contains(r"우$|우B$|\d우")
        pick = k[~k.ISU_CD.isin(excl) & ~pref].head(50)
        a, b = set(pick.ISU_CD) - codes, codes - set(pick.ISU_CD)
        check(f"KRX {BASE_DAY} 시가총액 순위로 선정 재현 (우선주·금융 제외 상위 50 = universe)", not a and not b,
              f"KRX에만 {sorted(a)} / universe에만 {sorted(b)}" if (a or b)
              else f"50번째 {pick.iloc[-1].ISU_NM} = KOSPI 전체 {pick.index[-1] + 1}위")
    else:
        check(f"KRX {BASE_DAY} 원본 있음 (선정 재현용)", False)

    # ------------------------------------------------------------------ 2
    print("\n=== 2. 티커 ↔ 이름 ↔ 고유번호 ===")
    m = U.merge(MO, on="stock_code", suffixes=("", "_mo"))
    check("universe ↔ market_of: 이름·corp_code 50/50", len(m) == 50
          and (m.name.map(norm) == m.name_mo.map(norm)).all() and (m.corp_code == m.corp_code_mo).all())
    dart = CC.dropna(subset=["stock_code"]).drop_duplicates("stock_code").set_index("stock_code").reindex(U.stock_code)
    alias = [f"{s} {a}/{b}" for s, a, b in zip(U.stock_code, U.name, dart.corp_name) if norm(a) != norm(b)]
    check("universe ↔ DART 고유번호 목록: 티커→corp_code 50/50", (U.corp_code.values == dart.corp_code.values).all(),
          f"약칭·정식명 표기 차이 {len(alias)}건(같은 회사): {', '.join(alias)}")
    bad = [(d, int(v.ISU_CD.isin(codes).sum())) for d, v in K.items() if v.ISU_CD.isin(codes).sum() != 50]
    check(f"KRX 원본 {len(K)}일 모두 50종목 있음", not bad, str(bad[:3]))
    nonkospi = [(d, int((v[v.ISU_CD.isin(codes)].MKT_NM != "KOSPI").sum())) for d, v in K.items()]
    check("KRX 원본에서 50종목 모두 KOSPI", all(n == 0 for _, n in nonkospi))
    last = max(K)
    kn = K[last].set_index("ISU_CD").loc[U.stock_code]
    diff = [f"{c} {a}↔{b}" for c, a, b in zip(U.stock_code, U.name, kn.ISU_NM) if norm(a) != norm(b)]
    check(f"universe 이름 ↔ KRX 종목명 ({last}) 50/50", not diff, "; ".join(diff))

    # ------------------------------------------------------------------ 3
    print("\n=== 3. 원본 prices.csv ↔ 교체본 ===")
    check("행 수·(날짜, 종목) 키·순서 같음", len(OLD) == len(NEW) and OLD[KEY].equals(NEW[KEY]),
          f"{len(NEW):,}행 · {NEW.date.nunique()}거래일 · {NEW.date.min()}~{NEW.date.max()}")
    check("열 같음", list(OLD.columns) == list(NEW.columns), str(list(NEW.columns)))
    O, N = OLD.set_index(KEY), NEW.set_index(KEY)
    rows = []
    for c in ["open", "high", "low", "close", "volume"]:
        d = O[c] != N[c]
        rows += [(i[0], i[1], c, O.at[i, c], N.at[i, c]) for i in d[d].index]
    D = pd.DataFrame(rows, columns=["date", "stock_code", "column", "old", "new"])
    print(f"  바뀐 칸 {len(D):,}개 · {D.date.min()} ~ {D.date.max()} · {D.stock_code.nunique()}종목")
    tab = D.assign(월=D.date.str[:7]).pivot_table(index="column", columns="월", values="new", aggfunc="size", fill_value=0)
    tab["합계"] = tab.sum(axis=1)
    print("  " + tab.to_string().replace("\n", "\n  "))
    pct = (D.old / D.new - 1).abs() * 100
    for c in ["close", "high", "low"]:
        x = pct[D.column == c]
        print(f"  {c:5s} |원본÷교체−1| 중앙값 {x.median():.2f}% · 90% {x.quantile(.9):.2f}% · 최대 {x.max():.2f}% · "
              f"교체가 원본보다 큼 {int(((D.column == c) & (D.new > D.old)).sum())} / 작음 {int(((D.column == c) & (D.new < D.old)).sum())}")
    check(f"바뀐 칸은 전부 {START} 이후", (D.date >= START).all())
    check(f"{START} 이전 모든 칸 그대로", (OLD[OLD.date < START].values == NEW[NEW.date < START].values).all())
    check("시가·거래량 전 기간 한 칸도 안 바뀜", not D.column.isin(["open", "volume"]).any())
    j = CH.merge(D, on=["date", "stock_code", "column"], how="outer", indicator=True)
    check("실제 바뀐 칸 = prices_krx_changes.csv (빠짐·남음 없음)", (j._merge == "both").all() and len(CH) == len(D),
          f"실제 {len(D):,} / 목록 {len(CH):,}")
    check("변경 목록의 old·new 값 = 실제 파일 값", ((j.old_x == j.old_y) & (j.new_x == j.new_y)).all())

    # ------------------------------------------------------------------ 4
    print("\n=== 4. KRX 원본과 대조 (독립 재계산) ===")
    raw = pd.concat([v.assign(date=d) for d, v in K.items()])
    raw = raw[raw.ISU_CD.isin(codes)].rename(columns={"ISU_CD": "stock_code"})
    for c, kc in OHLC.items():
        raw[f"k_{c}"] = raw[kc].str.replace(",", "").astype(float)
    raw["chg"] = raw.CMPPREVDD_PRC.str.replace(",", "").astype(float)
    raw = raw.sort_values(KEY).reset_index(drop=True)
    raw["prev"] = raw.groupby("stock_code").k_close.shift(1)
    f = ((raw.k_close - raw.chg) / raw.prev).where(raw.prev.notna() & (raw.k_close > 0), 1.0)
    raw["f"] = f.where((f - 1).abs() > 1e-4, 1.0)
    raw["cum"] = raw.groupby("stock_code").f.transform(lambda s: s[::-1].cumprod()[::-1].shift(-1).fillna(1.0))
    ev = raw[raw.f != 1.0]
    print("  KRX에서 찾은 수정 사건(기준가 ≠ 전일 종가):", [f"{r.stock_code} {r.date} 계수 {r.f:.6f}" for r in ev.itertuples()] or "없음")
    z = raw[raw.date >= START].merge(NEW, on=KEY).merge(OLD, on=KEY, suffixes=("", "_old"))
    halted = z.k_close == 0
    check("구간 거래정지일(KRX 가격 0) 없음 — 있으면 비교에서 빼야 한다", not halted.any(), f"{int(halted.sum())}행")
    exact = {}
    for c in OHLC:
        exp = np.floor(z[f"k_{c}"] * z.cum + 0.5)
        z[f"exp_{c}"] = exp
        exact[c] = int((z[c] == exp).sum())
        rel = (z[c] / (z[f"k_{c}"] * z.cum) - 1).abs()
        print(f"  {c:5s} 교체본 = KRX 환산(원 단위) {exact[c]:,}/{len(z):,} · 0.05% 이내 {int((rel <= 5e-4).sum()):,} · "
              f"최대 차이 {rel.max() * 100:.4f}% · (원본은 원 단위 일치 {int((z[c + '_old'] == exp).sum()):,})")
    check(f"교체한 3열(고가·저가·종가) {len(z):,}행 전부 KRX 환산값과 원 단위까지 같음",
          all(exact[c] == len(z) for c in ("high", "low", "close")))

    plain, adj = z[z.cum == 1.0], z[z.cum != 1.0]
    check("수정계수 1인 행: 교체본 종가 = KRX 화면 종가(원시값) 그대로", (plain.close == plain.k_close).all(), f"{len(plain):,}행")
    print(f"\n  ▸ 수정계수가 곱해진 행 {len(adj)}개 (KRX 화면 값과 숫자가 다른 게 정상)")
    for r in adj.itertuples():
        print(f"    {r.stock_code} {r.date}  KRX 종가 {r.k_close:>11,.0f} × {r.cum:.6f} = {r.k_close * r.cum:>13,.2f} → 교체본 {r.close:>11,}  (원본 {r.close_old:,})")
    if len(ev):
        e = ev.iloc[0]
        check(f"수정계수 = KRX 기준가 ÷ 전일 종가 ({e.stock_code} {e.date}: ({e.k_close:,.0f} − {e.chg:,.0f}) ÷ {e.prev:,.0f})",
              abs(e.f - (e.k_close - e.chg) / e.prev) < 1e-12 and (adj.cum.round(10) == round(e.f, 10)).all())

    # 시가는 교체하지 않은 열이다. 합격 기준은 팀 공통 '일치' 정의(0.05%, KRX-전수대조-20261117.md 3-2절).
    # 원 단위 차이는 진단으로만 출력한다: 원본 패널(FDR·네이버)은 207940의 10-02 이전 수정가를
    # 0~1원 낮게(버림 쪽) 기록하고 있고, 교체하지 않은 09-11 이전 기록에서도 같은 차이가 확인된다
    # (KRX-정규장-교체-제안-20261120.md 3-3절). 처음 이 진단을 '≤1원' 합격 기준으로 걸었을 때
    # 2원 행 2개로 실패했고, 원인을 확인한 뒤 진단으로 돌렸다 — 보고서에 그대로 적었다.
    orel = (z.open / (z.k_open * z.cum) - 1).abs()
    check("시가(교체 안 한 열) 전부 KRX 환산과 0.05% 이내", (orel <= 5e-4).all(), f"최대 {orel.max() * 100:.5f}%")
    off = z[z.open != z.exp_open]
    print(f"\n  ▸ [진단] 시가가 원 단위로 다른 행 {len(off)}개 — 전부 수정계수 곱해진 207940 행인가: "
          f"{'예' if off.index.isin(adj.index).all() else '아니오'}")
    for r in off.itertuples():
        print(f"    {r.stock_code} {r.date}  패널 시가 {r.open:>11,} · KRX 환산 {r.k_open * r.cum:>13,.2f} (반올림 {r.exp_open:,.0f}) · 차이 {r.open - r.exp_open:+,.0f}원")

    a = raw[raw.date < START].merge(OLD, on=KEY)
    check(f"구간 앞날({a.date.max()}) 원본 OHLC = KRX 환산 0.05% 이내 (교체 경계가 이어짐)",
          all(((a[c] / (a[f'k_{c}'] * a.cum) - 1).abs() <= 5e-4).all() for c in OHLC), f"{len(a)}행")

    # ------------------------------------------------------------------ 5
    print("\n=== 5. 가격 논리 ===")
    zn = NEW[NEW.date >= START]
    bad = zn[~((zn.low <= zn.open) & (zn.open <= zn.high) & (zn.low <= zn.close) & (zn.close <= zn.high))]
    check("교체 구간: 저가 ≤ 시가·종가 ≤ 고가", bad.empty, f"위반 {len(bad)}행")
    zo = OLD[OLD.date >= START]
    print(f"  참고: 원본 같은 구간 위반 {int((~((zo.low <= zo.open) & (zo.open <= zo.high) & (zo.low <= zo.close) & (zo.close <= zo.high))).sum())}행")
    r = NEW.pivot(index="date", columns="stock_code", values="close").sort_index().pct_change(fill_method=None)
    over = r.stack()[lambda s: s.abs().round(6) > 0.30]
    lim = r.stack()[lambda s: s.abs().round(6) == 0.30]
    check("일간 수익률 ±30%(가격제한폭) 초과 없음 — 소수 6자리 반올림 비교", over.empty,
          f"정확히 ±30%(상·하한가) {len(lim)}건: " + ", ".join(f"{d} {c}" for (d, c) in lim.index))

    n_ok = sum(ok for _, ok in results)
    print(f"\n결과: {len(results)}개 중 통과 {n_ok}개" + ("" if n_ok == len(results) else " — 실패 항목 확인 필요"))
    return 0 if n_ok == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
