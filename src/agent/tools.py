"""
에이전트 도구 - 숫자를 가져오는 함수들.

이 모듈이 답하는 질문
  - "이 유형 공시가 나오면 과거에 주가가 어떻게 움직였나?"에 쓸 숫자는 어디서 오나?
  - "그 영향이 얼마나 지속됐나?"에 쓸 숫자는 어디서 오나?

설계 원칙 (철칙 2)
  **여기서 계산하지 않는다. 읽기만 한다.** 비정상수익률·CAR·지속기간은 전부
  `src/analysis/`가 계산해 `car_table.csv`·`duration.json`·`duration_by_category.csv`로
  남긴 값이다. 이 모듈은 그 표를 조회할 뿐이고, 답변은 이 함수가 돌려준 숫자를
  말로 옮기기만 한다. LLM이 계산하면 틀려도 그럴듯해 보여서 아무도 못 잡는다.

쓰는 법
  from tools import event_stats, format_stats
  s = event_stats("공급계약")
  print(format_stats(s))          # 반응 범위 + 지속기간 한 줄

주의
  - 표본이 적으면 `n_small=True`가 붙는다. 답변에서 반드시 경고해야 한다.
    30건 미만의 분포로 "보통 이렇다"고 말하면 안 된다.
  - 장기 창(0,+60)·BHAR은 `obs_max_rel_day >= 60`인 표본만 쓴다. 2026-07 이후 공시는
    사후 60거래일이 없다(CLAUDE.md 분석 기간).
  - 지속기간 산출물이 아직 없으면 **죽지 않고** `duration=None`으로 둔다. 답변은
    "지속기간은 확인되지 않음"이라고 말한다(철칙 3).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "analysis"))

# 표본이 이보다 적으면 "보통 이렇다"고 말하지 않는다
MIN_N = 30
# car_table 결과가 놓이는 위치 (데이터 루트 기준). **앞에 있는 것을 먼저 쓴다.**
# `analysis_market_adj`가 주 결과다 — 시장조정모형. `analysis`(시장모형)는 알파가 장세 전환에
# 오염돼 가짜 사건일 검정에서 편향이 잡혔으므로(ADR-015), 에이전트가 그 숫자를 인용하면
# 주 결과와 다른 값을 말하게 된다. 주 결과가 없을 때만 시장모형으로 내려간다.
CAR_TABLE_DIRS = ("analysis_market_adj", "analysis")
CAR_TABLE_NAME = "car_table.csv"
CAR_TABLE = (CAR_TABLE_DIRS[0], CAR_TABLE_NAME)   # 하위 호환 (옛 호출부가 참조한다)
# 지속기간 산출물 (market-event-analyst 계약, 2026-11-13 합의)
DURATION_DIRS = ("analysis_market_adj", "analysis")
DURATION_JSON = "duration.json"
DURATION_BY_CAT = "duration_by_category.csv"
# 유의성 판정 기준. 분석 쪽과 같은 값을 쓴다
ALPHA = 0.05


def _data_roots() -> list[Path]:
    """데이터 루트 후보. `paths.data_dir()`이 한 단계 위를 돌려줄 수 있어서 내려가며 찾는다.

    로컬에서는 `data/`가 루트로 잡히지만 실제 파일은 `data/DArtB_공시데이터/`에 있다
    (클라우드·Colab은 폴더 자체가 루트다). `run_event_study.py`·`check_parse_quality.py`가
    쓰는 것과 같은 규약이다 — 한 곳만 보면 '파일이 없다'로 조용히 떨어진다."""
    roots: list[Path] = []
    try:
        from paths import data_dir
        r = data_dir(required=False)
        if r:
            roots += [Path(r), Path(r) / "DArtB_공시데이터"]
    except Exception:
        pass
    roots += [Path("data/DArtB_공시데이터"), Path("/opt/dartb/DArtB_공시데이터")]
    seen, out = set(), []
    for r in roots:
        if str(r) not in seen:
            seen.add(str(r))
            out.append(r)
    return out


def _find_analysis_file(name: str, dirs=CAR_TABLE_DIRS) -> Path | None:
    """산출물 파일을 **앞에 적힌 폴더 우선**으로 찾는다 (주 결과 → 강건성)."""
    for d in dirs:
        for root in _data_roots():
            p = root / d / name
            if p.exists():
                return p
    return None


def _load_car_table(path=None):
    """car_table을 읽는다. 경로를 안 주면 **주 결과(시장조정) 폴더를 먼저** 찾는다.

    어느 폴더에서 읽었는지는 반환 테이블의 `attrs["source"]`에 남긴다 — 답변에 쓴 숫자가
    어느 모형에서 나왔는지 추적할 수 있어야 한다(ADR-015: 인용할 때 폴더를 밝힌다)."""
    import pandas as pd
    if path is None:
        path = _find_analysis_file(CAR_TABLE_NAME)
        if path is None:
            from paths import data_file
            path = data_file(*CAR_TABLE)      # 없으면 주 결과 경로로 친절한 에러를 내게 둔다
    df = pd.read_csv(path, dtype={"rcept_no": str, "corp_code": str, "stock_code": str})
    df.attrs["source"] = str(path)
    return df


def _pick(df, *names):
    """열 이름이 조금씩 달라도 찾아 준다 (car_0_1 / CAR(0,1) / car(0,+1))."""
    low = {str(c).lower().replace(" ", ""): c for c in df.columns}
    for n in names:
        k = n.lower().replace(" ", "")
        if k in low:
            return low[k]
    return None


# ---------------------------------------------------------------------------
# 지속기간 - "영향이 얼마나 지속됐나" (연구 질문의 절반)
# ---------------------------------------------------------------------------
def _duration_paths(path=None):
    """`duration.json`·`duration_by_category.csv`를 어디서 찾을지.

    1) car_table과 같은 폴더 (같은 실행의 산출물이므로 가장 믿을 만하다)
    2) 데이터 루트의 `analysis_market_adj/` -> `analysis/`
    """
    cands = []
    if path:
        cands.append(Path(path).parent)
    # _data_roots()로 루트 후보를 모두 본다 — data_dir()이 한 단계 위를 줄 수 있다
    cands += [root / d for d in DURATION_DIRS for root in _data_roots()]
    seen, out = set(), []
    for d in cands:
        if str(d) in seen:
            continue
        seen.add(str(d))
        out.append((d / DURATION_JSON, d / DURATION_BY_CAT))
    return out


def duration_stats(category: str | None = None, *, path=None) -> dict | None:
    """지속기간 산출물을 **읽어서** 돌려준다. 없으면 None (죽지 않는다).

    돌려주는 키 (전체 표본 또는 category 한 줄)
      car_2_5 / car_2_20   {"n","mean","t","p"} — +1일 이후 추가 움직임
      car90_day            최종 CAR의 90%에 도달한 날
      settle_day           비정상수익률이 유의하지 않게 된 날
      vr_normal_day        변동성이 평소 수준으로 복귀한 날
      vr_peak              변동성 최고 배수
      rule                 복귀 판정 규칙(분석 쪽이 적어 준 문구)
      source               어느 파일에서 읽었는지 (근거 표기용)
    """
    for jpath, cpath in _duration_paths(path):
        if category and cpath.exists():
            row = _duration_row(cpath, category)
            if row is not None:
                return row
        if jpath.exists():
            try:
                raw = json.loads(jpath.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            out = _from_duration_json(raw)
            out["source"] = str(jpath)
            out["scope"] = "전체 표본"
            return out
    return None


def _from_duration_json(raw: dict) -> dict:
    """계약 형식과 옛 형식을 모두 받는다.

    계약(2026-11-13): `car_path` / `variance_matched`
    옛 형식: `settle_day` / `variance_ratio` — 같은 값을 다른 이름으로 담고 있어서
    버리지 않고 읽는다. 없는 항목은 None으로 두고 답변에서 "확인되지 않음"으로 말한다.
    """
    cp = raw.get("car_path") or {}
    vm = raw.get("variance_matched") or raw.get("variance_ratio") or {}
    legacy = raw.get("settle_day") or {}
    if isinstance(legacy, dict):
        settle, detected = legacy.get("settle_day"), legacy.get("effect_detected")
        n_total = legacy.get("N")
    else:                                   # settle_day가 숫자로 들어온 경우
        settle, detected, n_total = legacy, None, None
    return {
        # **주 사건창을 반드시 함께 넘긴다.** format_duration이 이 값의 부호와
        # 비교해 drift / reversal을 가른다. 빠뜨리면 base가 None이 되어 유의한
        # 장기 창을 전부 "되돌림"으로 말한다 — ADR-017의 판정(drift)과 어긋난다.
        "car_0_1": cp.get("CAR_0_1") or cp.get("car_0_1"),
        "car_2_5": cp.get("CAR_2_5") or cp.get("car_2_5"),
        "car_2_20": cp.get("CAR_2_20") or cp.get("car_2_20"),
        "car90_day": cp.get("car90_day"),
        "settle_day": cp.get("settle_day", settle),
        "effect_detected": cp.get("effect_detected", detected),
        "vr_normal_day": vm.get("normal_day"),
        "vr_peak": vm.get("peak_ratio"),
        "rule": vm.get("rule"),
        "n": n_total,
    }


def _duration_row(csv_path: Path, category: str) -> dict | None:
    """`duration_by_category.csv`에서 한 유형의 줄. 열 이름은 계약을 따른다."""
    import csv
    try:
        with open(csv_path, encoding="utf-8-sig", newline="") as f:
            for row in csv.DictReader(f):
                if str(row.get("category", "")).strip() != category:
                    continue
                num = lambda k: _maybe_float(row.get(k))
                return {
                    "car_2_5": {"n": num("n"), "mean": num("car_2_5_mean"),
                                "t": None, "p": num("p_car_2_5")},
                    "car_2_20": {"n": num("n"), "mean": num("car_2_20_mean"),
                                 "t": None, "p": num("p_car_2_20")},
                    "car_0_1": {"n": num("n"), "mean": num("car_0_1_mean"),
                                "t": None, "p": num("p_car_0_1")},
                    "car90_day": num("car90_day"),
                    "settle_day": num("settle_day"),
                    "effect_detected": None,
                    "vr_normal_day": num("vr_normal_day"),
                    "vr_peak": num("vr_peak"),
                    "rule": row.get("rule") or None,
                    "n": num("n"),
                    "source": str(csv_path),
                    "scope": f"{category} 유형",
                }
    except (OSError, ValueError):
        return None
    return None


def _maybe_float(x):
    try:
        v = float(str(x).strip())
    except (TypeError, ValueError):
        return None
    return v


def format_duration(d: dict | None, *, car_0_1_mean: float | None = None) -> str:
    """지속기간을 **과거 분포의 서술**로 옮긴다. 예측이 아니다(철칙 4).

    해석 규칙 (2026-11-13 합의)
      - CAR(+2,+5)·CAR(+2,+20)이 유의하지 않음 -> "+1일 이후 추가 움직임은 통계적으로
        확인되지 않았다 = 1~2일 안에 반영이 끝났다"
      - 유의하고 부호가 CAR(0,+1)과 같음 -> "20거래일까지 추세가 이어졌다(drift)"
      - 부호가 반대 -> "되돌림(reversal)이 있었다"
    """
    if not d:
        return ("지속기간: 분석 산출물(duration.json)이 아직 없어 공시에서 확인되지 "
                "않습니다.")
    def sig(w):
        # **유의성은 공시일 군집 보정 p로 본다**(ADR-016). 독립가정 p는 같은 날
        # 몰린 사건의 상관을 무시해 유의성을 부풀린다. 보정값이 없을 때만 내려간다.
        w = w or {}
        p = w.get("p_cl", w.get("p"))
        return (p is not None) and p < ALPHA
    s5, s20 = sig(d.get("car_2_5")), sig(d.get("car_2_20"))
    base = car_0_1_mean
    if base is None:
        base = ((d.get("car_0_1") or {}).get("mean"))
    parts = []
    if not s5 and not s20:
        parts.append("+1일 이후 추가 움직임은 통계적으로 확인되지 않았습니다"
                     "(사건창 1~2일 안에 반영이 끝났다는 뜻)")
    else:
        later = d.get("car_2_20") if s20 else d.get("car_2_5")
        mean = (later or {}).get("mean")
        same = (base is not None and mean is not None and base * mean > 0)
        if same:
            parts.append("20거래일까지 같은 방향의 추세가 이어졌습니다(drift)"
                         if s20 else "5거래일까지 같은 방향의 추세가 이어졌습니다(drift)")
        else:
            parts.append("이후 반대 방향의 되돌림(reversal)이 있었습니다")
        if mean is not None:
            win = "+2~+20거래일" if s20 else "+2~+5거래일"
            parts[-1] += f" — {win} 평균 CAR {mean * 100:+.2f}%"
    if d.get("car90_day") is not None:
        parts.append(f"최종 CAR의 90%에 도달한 날은 {float(d['car90_day']):.0f}거래일")
    if d.get("vr_normal_day") is not None:
        parts.append(f"변동성이 평소 수준으로 돌아온 날은 {float(d['vr_normal_day']):.0f}거래일"
                     + (f" (판정 규칙: {d['rule']})" if d.get("rule") else ""))
    elif d.get("vr_peak") is not None:
        parts.append(f"변동성은 최고 평소의 {float(d['vr_peak']):.2f}배까지 올랐고 "
                     f"복귀일은 확인되지 않았습니다")
    scope = d.get("scope") or "전체 표본"
    return f"지속기간({scope} 기준): " + ", ".join(parts) + "."


# ---------------------------------------------------------------------------
# 유형별 과거 반응
# ---------------------------------------------------------------------------
def car_table_path(root=None) -> Path | None:
    """`car_table.csv`를 **한 곳에서** 찾는다. 진입점마다 다른 숫자를 말하지 않게.

    주 결과는 시장조정모형(`analysis_market_adj/`)이고 시장모형(`analysis/`)은
    강건성이다(ADR-015). 경로를 손으로 적으면 진입점(에이전트 CLI·골든셋 예측·
    Colab 셀)마다 다른 폴더를 읽어 **같은 질문에 다른 CAR을 답한다.**
    실제로 그런 일이 두 번 있었다 — `run_agent_predictions.py`와
    `colab_에이전트실행.py`가 `analysis/`를 하드코딩하고 있었다(2026-11-18 수정).

    `root`를 주면 그 데이터 폴더만 본다(Colab처럼 위치가 고정된 경우).
    못 찾으면 `None` — 호출부는 "이벤트 반응을 답할 수 없다"로 처리하면 된다.
    """
    if root is not None:
        for d in CAR_TABLE_DIRS:
            p = Path(root) / d / CAR_TABLE_NAME
            if p.exists():
                return p
        return None
    return _find_analysis_file(CAR_TABLE_NAME)


def event_stats(category: str, *, size_bucket: str | None = None, path=None,
                window: str = "0_1", min_n: int = MIN_N) -> dict:
    """유형별 과거 반응 범위 + 지속기간. **계산하지 않고 산출물을 읽는다.**

    반환
      n                표본 수
      median_car       중앙값 (평균보다 이상치에 덜 흔들린다)
      mean_car, p10, p90
      settle_day       비정상수익률이 0으로 돌아온 날 (있으면)
      duration         지속기간 산출물 한 줄 (없으면 None)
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
    out["duration"] = duration_stats(category, path=path)
    if n == 0:
        out.update(median_car=None, mean_car=None, p10=None, p90=None, settle_day=None)
        return out
    out.update(median_car=float(vals.median()), mean_car=float(vals.mean()),
               p10=float(vals.quantile(0.10)), p90=float(vals.quantile(0.90)))
    sd = _pick(df, "settle_day", "지속일", "settle")
    out["settle_day"] = (float(sub[sd].astype(float).dropna().median())
                         if sd is not None and sub[sd].notna().any() else None)
    return out


EVENT_PANEL_NAME = "event_panel.csv"
# 비교 범위를 넓히는 순서. **좁은 것부터 보고 MIN_N을 처음 넘는 단계에서 멈춘다.**
# 더 넓히면 표본은 커지지만 "비슷한 사건"에서 멀어진다 — 어디서 멈췄는지 답변에 쓴다.
STAGE_ORDER = ("하위유형×재무위험", "하위유형", "사건 가족")


def _load_event_panel(path=None):
    """`event_panel.csv`를 읽는다. car_table + 하위유형·재무위험 분위·유형 묶음이 붙은 표다.

    없으면 `FileNotFoundError` — 호출부가 car_table만으로 내려가면 된다.
    """
    import pandas as pd
    p = Path(path) if path else _find_analysis_file(EVENT_PANEL_NAME)
    if p is None or not Path(p).exists():
        raise FileNotFoundError(
            f"{EVENT_PANEL_NAME}이 없습니다. python src/analysis/build_event_panel.py 로 만듭니다")
    df = pd.read_csv(p, dtype={"rcept_no": str, "corp_code": str, "stock_code": str})
    df.attrs["source"] = str(p)
    return df


def _blank_to_none(v):
    """NaN·빈칸·문자열 'nan'을 None으로. 패널에서 꺼낸 값을 조건으로 쓸 때 쓴다."""
    if v is None:
        return None
    try:
        import math
        if isinstance(v, float) and math.isnan(v):
            return None
    except Exception:                                   # noqa: BLE001
        pass
    t = str(v).strip()
    return None if t in ("", "nan", "NaN", "None", "<NA>") else t


def staged_stats(category: str, *, subtype: str | None = None, debt_q: str | None = None,
                 window: str = "0_1", min_n: int = MIN_N, path=None,
                 exclude_subsidiary: bool = True) -> dict:
    """**비교 범위를 단계적으로 넓혀** 처음 표본이 차는 단계의 통계를 돌려준다.

    순서: 하위유형×재무위험 → 하위유형 → 사건 가족. `min_n`(기본 30)을 **처음
    넘는 단계에서 멈춘다.** 왜 단계가 필요한가: `유상증자` 같은 하위유형은
    단독 사건이 30건이 안 되는 경우가 많다. 그때 "표본 부족"으로 입을 닫는 대신
    한 단계 넓혀서 답하고 **어느 범위에서 답했는지 밝힌다.**

    반환에 `n_found`(조건에 맞는 사건)와 `n_calc`(그중 CAR을 계산할 수 있는 사건)를
    따로 담는다. 둘이 다른 이유는 추정 기간 부족·사후 관측 미완료다(ADR-001·003).
    유형 수준 통계는 **단독 사건(`n_merged==1`)만** 센다(ADR-016).
    """
    df = _load_event_panel(path)
    # **NaN은 참이다.** 패널에서 바로 꺼낸 subtype·debt_q3은 값이 없을 때 float('nan')인데,
    # `subtype or None`으로는 걸러지지 않아 `astype(str) == 'nan'` 비교로 0건이 되고
    # 비교 범위가 한 단계 더 넓어진다(공급계약이 유형 439건 대신 가족 464건으로 갔다).
    # 호출부마다 막지 말고 여기서 한 번 씻는다.
    subtype, debt_q = _blank_to_none(subtype), _blank_to_none(debt_q)
    car = _pick(df, f"car_{window}", f"car({window})", "car")
    if car is None:
        raise ValueError(f"event_panel에 CAR 열이 없습니다. 열: {list(df.columns)[:12]}")
    import checklists as CL

    base = df
    nm = _pick(df, "n_merged")
    if nm is not None:
        base = base[base[nm].astype("Int64") == 1]      # 복합 사건은 유형을 하나로 말할 수 없다

    # **자회사 공시를 뺀다** (결정 B-3 전까지의 기본값).
    # `유상증자결정(종속회사의주요경영사항)`은 해외·종속회사의 증자를 모회사가 알리는
    # 공시라 모회사 주주에게는 다른 사건이다. 섞어서 평균을 내면 유형이 섞인다.
    # 실측: 유상증자 하위유형 35건 중 27건이 자회사 공시이고, 빼면 중앙값이
    # -1.55% -> -3.20%(n=8)로 바뀐다. 자본조달 묶음은 62%가 자회사 공시다.
    # 뺀 건수를 `n_subsidiary_excluded`로 돌려줘 **답변에 "자회사 공시 N건 제외"를 쓴다.**
    sub_flag = _pick(df, "is_subsidiary", "subsidiary_report")
    base_all = base                                    # 제외 전 — 단계별 제외 건수를 세려고 남긴다
    if exclude_subsidiary and sub_flag is not None:
        base = base[base[sub_flag].astype(str).str.lower() != "true"]

    cat_col = _pick(df, "category")
    sub_col = _pick(df, "subtype")
    risk_col = _pick(df, "debt_q3")
    grp_col = _pick(df, "category_group", "group")
    family = CL.family_of(category)

    def cut(level, frame=None):
        f = base if frame is None else frame
        if level == "하위유형×재무위험":
            if not (subtype and debt_q and sub_col and risk_col):
                return None
            return f[(f[cat_col].astype(str) == category)
                     & (f[sub_col].astype(str) == subtype)
                     & (f[risk_col].astype(str) == debt_q)]
        if level == "하위유형":
            s = f[f[cat_col].astype(str) == category]
            if subtype and sub_col:
                s = s[s[sub_col].astype(str) == subtype]
            return s
        if level == "사건 가족":
            if not (family and grp_col):
                return None
            return f[f[grp_col].astype(str) == family]
        return None

    def excluded_at(level):
        """그 단계의 조건에 맞는 사건 중 자회사 공시로 뺀 건수."""
        if not exclude_subsidiary or sub_flag is None:
            return 0
        a, b = cut(level, base_all), cut(level)
        return 0 if a is None or b is None else int(len(a) - len(b))

    tried = []
    for level in STAGE_ORDER:
        s = cut(level)
        if s is None:
            continue
        vals = s[car].astype(float).dropna()
        tried.append({"level": level, "n_found": int(len(s)), "n_calc": int(len(vals))})
        if len(vals) >= min_n:
            return {"level": level, "category": category, "subtype": subtype,
                    # **비교에 실제로 들어간 사건의 접수번호.** 근거를 추적할 수 있어야
                    # 한다(철칙 3) — 리포트의 "유사 사례 목록"과 평균 경로 그림이
                    # 이 목록을 그대로 쓴다. 통계와 그림이 다른 집단을 보면 안 된다.
                    "members": [str(x) for x in s.loc[vals.index, "rcept_no"]],
                    "debt_q": debt_q, "family": family, "window": window,
                    "n_subsidiary_excluded": excluded_at(level),
                    "n_found": int(len(s)), "n_calc": int(len(vals)), "n": int(len(vals)),
                    "median_car": float(vals.median()), "mean_car": float(vals.mean()),
                    "p10": float(vals.quantile(0.10)), "p90": float(vals.quantile(0.90)),
                    "n_small": False, "min_n": min_n, "stages": tried,
                    "source": df.attrs.get("source", ""),
                    "duration": duration_stats(category, path=path)}

    # 어느 단계에서도 못 채웠다 — 가장 넓은 단계의 수치를 **참고용으로** 돌려준다
    last = tried[-1] if tried else {"level": None, "n_found": 0, "n_calc": 0}
    s = cut(last["level"]) if last["level"] else None
    vals = s[car].astype(float).dropna() if s is not None else []
    out = {"level": last["level"], "category": category, "subtype": subtype,
           "debt_q": debt_q, "family": family, "window": window,
           "n_subsidiary_excluded": excluded_at(last["level"]) if last["level"] else 0,
           "n_found": last["n_found"], "n_calc": last["n_calc"], "n": int(len(vals)),
           "n_small": True, "min_n": min_n, "stages": tried,
           "members": ([str(x) for x in s.loc[vals.index, "rcept_no"]]
                       if s is not None and len(vals) else []),
           "source": df.attrs.get("source", ""),
           "duration": duration_stats(category, path=path)}
    if len(vals):
        out.update(median_car=float(vals.median()), mean_car=float(vals.mean()),
                   p10=float(vals.quantile(0.10)), p90=float(vals.quantile(0.90)))
    else:
        out.update(median_car=None, mean_car=None, p10=None, p90=None)
    return out


def format_staged(s: dict) -> str:
    """단계적 통계를 답변 블록으로. **찾은 건수와 계산 가능 건수를 함께 쓴다.**"""
    if not s or s.get("n_calc", 0) == 0:
        return "[과거 반응 통계]\n  비교할 과거 사건을 찾지 못했습니다."
    scope = s["level"] or "유형"
    if scope == "하위유형" and not s.get("subtype"):
        scope = "유형"          # 하위유형을 못 잡은 경우 — 실제 비교 범위는 유형 전체다
    detail = []
    if s.get("subtype"):
        detail.append(f"하위유형 {s['subtype']}")
    if s.get("debt_q") and s["level"] == "하위유형×재무위험":
        detail.append(f"부채비율 {s['debt_q']}")
    if s["level"] == "사건 가족" and s.get("family"):
        detail.append(f"가족 {s['family']}")
    where = f"{s['category']}" + (f" ({', '.join(detail)})" if detail else "")

    lines = [f"[과거 반응 통계 — 비교 범위: {scope}]",
             f"  대상: {where}",
             f"  찾은 사건 {s['n_found']}건 · 계산 가능 {s['n_calc']}건"
             + ("  ← 표본이 기준(%d건) 미만이라 참고용입니다" % s["min_n"]
                if s.get("n_small") else "")]
    if s.get("median_car") is not None:
        lines.append(f"  CAR({s['window'].replace('_', ',+')}) 중앙값 {s['median_car']:+.2%}, "
                     f"10~90분위 {s['p10']:+.2%} ~ {s['p90']:+.2%}")
    if s.get("n_subsidiary_excluded"):
        lines.append(f"  자회사 공시 {s['n_subsidiary_excluded']}건 제외 "
                     "(종속회사·자회사의 주요경영사항 — 모회사 주주에게는 다른 사건, 결정 B-3 대기)")
    if len(s.get("stages") or []) > 1:
        path = " → ".join(f"{t['level']}({t['n_calc']}건)" for t in s["stages"])
        lines.append(f"  범위 넓힌 순서: {path}")
    d = s.get("duration") or {}
    if d.get("car_path_note"):
        lines.append(f"  지속기간: {d['car_path_note']}")
    elif d:
        lines.append("  지속기간: " + format_duration(d).strip())
    return "\n".join(lines)


def available_categories(path=None) -> list[str]:
    """car_table에 있는 공시 유형 목록. 질문의 유형을 맞출 때 쓴다."""
    df = _load_car_table(path)
    c = _pick(df, "category", "유형", "disclosure_type")
    return sorted(df[c].dropna().astype(str).unique()) if c is not None else []


def format_stats(s: dict) -> str:
    """조회 결과를 사람이 읽는 한 문단으로. **예측이 아니라 과거 분포로 쓴다**(철칙 4).

    지속기간 한 줄은 **항상 들어간다** — 산출물이 없으면 "확인되지 않음"으로 적는다.
    "영향이 얼마나 지속됐는가"가 연구 질문의 절반이기 때문이다.
    """
    if s["n"] == 0:
        return f"'{s['category']}' 유형은 분석 표본에 없습니다."
    pct = lambda x: f"{x * 100:+.2f}%" if x is not None else "-"
    win = s["window"].replace("_", ",+")
    line = (f"과거 '{s['category']}' 공시 {s['n']}건에서 사건창 CAR({win})의 "
            f"중앙값은 {pct(s['median_car'])}, "
            f"10~90분위 범위는 {pct(s['p10'])} ~ {pct(s['p90'])}였습니다.")
    if s.get("settle_day") is not None:
        line += f" 비정상수익률이 0으로 돌아오기까지 중앙 {s['settle_day']:.0f}거래일 걸렸습니다."
    line += "\n" + format_duration(s.get("duration"), car_0_1_mean=s.get("mean_car"))
    if s["n_small"]:
        line += (f"\n[주의] 표본이 {s['n']}건으로 {s['min_n']}건 미만입니다. "
                 f"분포를 일반화해 읽지 마세요.")
    return line
