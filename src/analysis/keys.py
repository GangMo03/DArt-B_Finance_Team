"""
조인 키 규약 — 모든 테이블은 `corp_code`로 붙이고, `stock_code`는 주가를 붙일 때만 쓴다 (ADR-013).

이 모듈이 답하는 질문
  - 공시·재무·지분 테이블과 주가 테이블을 무슨 키로 붙이나?
    → `corp_code`(DART 고유번호, 8자리) 하나. 주가 테이블에는 `stock_code`만 있으므로
      `market/market_of.csv`(기업 50사의 corp_code ↔ stock_code 1:1 매핑)로 한 번 변환한다.
  - 같은 테이블에 `stock_code`가 같이 들어 있으면?
    → 읽을 때 버린다(`read_table`의 기본값). 키가 두 개면 사람마다 다른 키로 붙여서
      결과가 어긋나기 때문이다. 필요하면 `keep_stock_code=True`.

왜 `corp_code`가 기준인가
  - 우리 테이블 대부분이 DART에서 왔고 `financials_api`·`majorstock`·`docs_index`에는
    `corp_code`만 있다. `stock_code`만 있는 것은 주가 3종(`prices`·`price_coverage`·`price_issues`)뿐이다.
  - 종목코드는 비상장 자회사에 없고 합병·재상장 때 바뀔 수 있다. `corp_code`는 바뀌지 않는다.

쓰는 법
      import sys; sys.path.insert(0, "src/analysis")
      from paths import data_file
      from keys import read_table, load_code_map, add_stock_code, add_corp_code

      fil = read_table(data_file("meta", "filings_selected.csv"))   # stock_code 열은 빠진다
      fin = read_table(data_file("meta", "financials_api.csv"))
      x = fil.merge(fin, on="corp_code")                              # 조인은 corp_code로

      cmap = load_code_map()                                          # market/market_of.csv
      ev = add_stock_code(fil, cmap)       # 이벤트 스터디(주가) 직전에만 stock_code를 붙인다
      px = add_corp_code(read_table(data_file("market", "prices.csv")), cmap)  # 주가를 corp_code로

  점검:  python src/analysis/keys.py      (실제 데이터로 매핑·테이블 키를 확인한다)

주의
  - 모든 CSV는 `dtype=str`, `encoding="utf-8-sig"`로 읽는다. 그냥 읽으면 `000150`이 `150`이 되고
    BOM 때문에 첫 컬럼명이 깨진다. `read_table`이 둘 다 처리하고 앞자리 0도 복구한다.
  - 매핑에 없는 키는 기본적으로 예외를 낸다. 일부러 버릴 때만 `on_missing="drop"`을 주고,
    버린 개수(`df.attrs["dropped_keys"]`)를 보고서에 적는다.
  - `corp_name`으로는 조인하지 않는다. `summary_counts.csv`의 기업명 5개가 universe와 표기가 다르다.
"""
from __future__ import annotations

import os
import sys

import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from panel import normalize_code  # noqa: E402

# 키 열 이름 → 자릿수. 읽을 때 앞자리 0을 이 자릿수로 복구한다.
KEY_WIDTH = {"corp_code": 8, "stock_code": 6, "rcept_no": 14, "chain_root": 14}
CODE_MAP_PARTS = ("market", "market_of.csv")


def read_table(path, *, keep_stock_code: bool = False, **kw) -> pd.DataFrame:
    """키 규약대로 CSV를 읽는다: 문자열로 읽고, BOM을 떼고, 키 열의 앞자리 0을 복구한다.

    `corp_code`와 `stock_code`가 둘 다 있으면 `stock_code`를 버린다(키는 corp_code 하나).
    주가 테이블처럼 `stock_code`만 있으면 그대로 둔다 — `add_corp_code`로 변환해서 쓴다."""
    df = pd.read_csv(path, dtype=str, encoding="utf-8-sig", **kw)
    for col, width in KEY_WIDTH.items():
        if col in df:
            df[col] = normalize_code(df[col], width, name=col)
    if "corp_code" in df and "stock_code" in df and not keep_stock_code:
        df = df.drop(columns="stock_code")
    return df


def load_code_map(path=None) -> pd.DataFrame:
    """corp_code ↔ stock_code 매핑(열 2개)을 읽고 1:1인지 확인한다.

    기본 경로는 데이터 루트의 `market/market_of.csv`. 1:1이 아니면 예외 — 그 상태로
    붙이면 행이 늘거나 다른 기업 주가가 붙는다."""
    if path is None:
        from paths import data_file
        path = data_file(*CODE_MAP_PARTS)
    m = read_table(path, keep_stock_code=True)
    for need in ("corp_code", "stock_code"):
        if need not in m:
            raise ValueError(f"매핑 파일에 `{need}` 열이 없습니다: {path}")
    m = m[["corp_code", "stock_code"]].dropna().drop_duplicates()
    for a, b in (("corp_code", "stock_code"), ("stock_code", "corp_code")):
        multi = m.groupby(a)[b].nunique()
        multi = multi[multi > 1]
        if len(multi):
            raise ValueError(f"매핑이 1:1이 아닙니다 — {a} 하나에 {b}가 여러 개: "
                             f"{', '.join(multi.index[:5])}")
    return m.reset_index(drop=True)


def _attach(df: pd.DataFrame, cmap: pd.DataFrame, src: str, dst: str, on_missing: str) -> pd.DataFrame:
    if on_missing not in ("raise", "drop"):
        raise ValueError("on_missing은 'raise' 또는 'drop'입니다")
    if src not in df:
        raise ValueError(f"`{src}` 열이 없어 `{dst}`를 붙일 수 없습니다")
    base = df.drop(columns=dst) if dst in df else df
    out = base.merge(cmap[[src, dst]], on=src, how="left", validate="many_to_one")
    miss = out[dst].isna() & out[src].notna()
    missing_keys = sorted(out.loc[miss, src].unique())
    if missing_keys and on_missing == "raise":
        raise ValueError(f"매핑에 없는 {src} {len(missing_keys)}개 ({miss.sum()}행): "
                         f"{', '.join(missing_keys[:5])}{' …' if len(missing_keys) > 5 else ''}\n"
                         f"  유니버스 밖 기업이면 on_missing='drop'으로 버리고 개수를 기록하세요.")
    out = out[~miss].reset_index(drop=True)
    out.attrs["dropped_keys"] = missing_keys
    out.attrs["dropped_rows"] = int(miss.sum())
    return out


def add_stock_code(df: pd.DataFrame, cmap: pd.DataFrame, *, on_missing: str = "raise") -> pd.DataFrame:
    """corp_code 기준 테이블에 stock_code를 붙인다. **주가와 붙이기 직전에만** 쓴다
    (예: `event_study.abnormal_returns`에 넘길 이벤트 테이블)."""
    return _attach(df, cmap, "corp_code", "stock_code", on_missing)


def add_corp_code(df: pd.DataFrame, cmap: pd.DataFrame, *, on_missing: str = "raise") -> pd.DataFrame:
    """stock_code만 있는 주가 테이블에 corp_code를 붙인다. 그 뒤로는 corp_code로 조인한다."""
    return _attach(df, cmap, "stock_code", "corp_code", on_missing)


def describe(root=None) -> str:
    """실제 데이터로 매핑과 테이블별 키를 점검해 사람이 읽는 형태로 돌려준다."""
    from paths import data_dir
    root = data_dir(root)
    cmap = load_code_map(root.joinpath(*CODE_MAP_PARTS))
    lines = [f"키 규약 점검 (데이터: {root})",
             f"  매핑 market_of.csv: {len(cmap)}사, corp_code ↔ stock_code 1:1 확인"]
    corp = set(cmap.corp_code)
    stock = set(cmap.stock_code)
    for sub in ("meta", "market", "parsed"):
        for p in sorted((root / sub).glob("*.csv")):
            df = read_table(p, keep_stock_code=True, nrows=None)
            if "corp_code" in df:
                extra = set(df.corp_code.dropna()) - corp
                key = f"corp_code  유니버스 밖 {len(extra)}사" if extra else "corp_code"
            elif "stock_code" in df:
                extra = set(df.stock_code.dropna()) - stock
                key = (f"stock_code → add_corp_code 필요"
                       + (f", 매핑 밖 {len(extra)}종목" if extra else ""))
            elif "rcept_no" in df:
                key = "rcept_no (공시 단위 — corp_code는 docs_index로)"
            else:
                key = "기업 키 없음" + (" (corp_name만 — 조인 금지)" if "corp_name" in df else "")
            lines.append(f"  {sub + '/' + p.name:<32} {key}")
    return "\n".join(lines)


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    print(describe(sys.argv[1] if len(sys.argv) > 1 else None))
