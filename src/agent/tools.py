"""
에이전트 도구 - 숫자를 가져오는 함수들.

이 모듈이 답하는 질문
  - "이 유형 공시가 나오면 과거에 주가가 어떻게 움직였나?"에 쓸 숫자는 어디서 오나?

설계 원칙 (철칙 2)
  **여기서 계산하지 않는다. 읽기만 한다.** 비정상수익률·CAR·지속기간은 전부
  `src/analysis/event_study.py`가 계산해 `car_table` CSV로 남긴 값이다. 이 모듈은
  그 표를 조회할 뿐이고, LLM은 이 함수가 돌려준 숫자를 말로 옮기기만 한다.
  LLM이 계산하면 틀려도 그럴듯해 보여서 아무도 못 잡는다.

쓰는 법
  from tools import event_stats
  s = event_stats("공급계약")
  print(s["n"], s["median_car_0_1"], s["p10"], s["p90"])

주의
  - 표본이 적으면 `n_small=True`가 붙는다. 답변에서 반드시 경고해야 한다.
    30건 미만의 분포로 "보통 이렇다"고 말하면 안 된다.
  - 장기 창(0,+60)·BHAR은 `obs_max_rel_day >= 60`인 표본만 쓴다. 2026-07 이후 공시는
    사후 60거래일이 없다(CLAUDE.md 분석 기간).
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "analysis"))

# 표본이 이보다 적으면 "보통 이렇다"고 말하지 않는다
MIN_N = 30
# car_table 결과가 놓이는 기본 위치 (데이터 루트 기준)
CAR_TABLE = ("analysis", "car_table.csv")


def _load_car_table(path=None):
    import pandas as pd
    if path is None:
        from paths import data_file
        path = data_file(*CAR_TABLE)
    return pd.read_csv(path, dtype={"rcept_no": str, "corp_code": str, "stock_code": str})


def _pick(df, *names):
    """열 이름이 조금씩 달라도 찾아 준다 (car_0_1 / CAR(0,1) / car(0,+1))."""
    low = {str(c).lower().replace(" ", ""): c for c in df.columns}
    for n in names:
        k = n.lower().replace(" ", "")
        if k in low:
            return low[k]
    return None


def event_stats(category: str, *, size_bucket: str | None = None, path=None,
                window: str = "0_1", min_n: int = MIN_N) -> dict:
    """유형별 과거 반응 범위. **계산하지 않고 car_table을 읽는다.**

    반환
      n                표본 수
      median_car       중앙값 (평균보다 이상치에 덜 흔들린다)
      mean_car, p10, p90
      settle_day       비정상수익률이 0으로 돌아온 날 (있으면)
      n_small          표본이 min_n 미만인가 - True면 답변에서 경고한다
      window           어느 사건창인지
    """
    df = _load_car_table(path)
    cat_col = _pick(df, "category", "유형", "disclosure_type")
    if cat_col is None:
        raise ValueError(f"car_table에 유형 열이 없습니다. 열: {list(df.columns)[:10]}")
    sub = df[df[cat_col].astype(str) == category]
    if size_bucket is not None:
        sz = _pick(df, "size_bucket", "규모", "size")
        if sz is not None:
            sub = sub[sub[sz].astype(str) == size_bucket]

    car_col = _pick(df, f"car_{window}", f"car({window})", f"car_{window.replace('_', '')}", "car")
    if car_col is None:
        raise ValueError(f"car_table에 CAR 열이 없습니다. 열: {list(df.columns)[:10]}")

    vals = sub[car_col].astype(float).dropna()
    n = int(len(vals))
    out = {"category": category, "size_bucket": size_bucket, "window": window,
           "n": n, "n_small": n < min_n, "min_n": min_n}
    if n == 0:
        out.update(median_car=None, mean_car=None, p10=None, p90=None, settle_day=None)
        return out
    out.update(median_car=float(vals.median()), mean_car=float(vals.mean()),
               p10=float(vals.quantile(0.10)), p90=float(vals.quantile(0.90)))
    sd = _pick(df, "settle_day", "지속일", "settle")
    out["settle_day"] = (float(sub[sd].astype(float).dropna().median())
                         if sd is not None and sub[sd].notna().any() else None)
    return out


def available_categories(path=None) -> list[str]:
    """car_table에 있는 공시 유형 목록. 질문의 유형을 맞출 때 쓴다."""
    df = _load_car_table(path)
    c = _pick(df, "category", "유형", "disclosure_type")
    return sorted(df[c].dropna().astype(str).unique()) if c is not None else []


def format_stats(s: dict) -> str:
    """조회 결과를 사람이 읽는 한 문단으로. **예측이 아니라 과거 분포로 쓴다**(철칙 4)."""
    if s["n"] == 0:
        return f"'{s['category']}' 유형은 분석 표본에 없습니다."
    pct = lambda x: f"{x * 100:+.2f}%" if x is not None else "-"
    win = s["window"].replace("_", ",+")
    line = (f"과거 '{s['category']}' 공시 {s['n']}건에서 사건창 CAR({win})의 "
            f"중앙값은 {pct(s['median_car'])}, "
            f"10~90분위 범위는 {pct(s['p10'])} ~ {pct(s['p90'])}였습니다.")
    if s.get("settle_day") is not None:
        line += f" 비정상수익률이 0으로 돌아오기까지 중앙 {s['settle_day']:.0f}거래일 걸렸습니다."
    if s["n_small"]:
        line += (f"\n[주의] 표본이 {s['n']}건으로 {s['min_n']}건 미만입니다. "
                 f"분포를 일반화해 읽지 마세요.")
    return line
