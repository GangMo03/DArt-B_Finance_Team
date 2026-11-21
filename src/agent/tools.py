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

# ---------------------------------------------------------------------------
# 표본 정의 — **한 곳에서만 정한다**
# ---------------------------------------------------------------------------
# 왜 한 곳인가: 같은 질문에 모듈마다 다른 건수가 나왔다. `staged_stats`는 자회사
# 공시를 빼는데 `explain.peer_cases`는 빼지 않아서, 답변의 통계는 439건 기준이고
# 그 아래 "과거 사례"는 588건에서 고른 것이었다. 사례 하나가 통계 모집단에 없는
# 사건일 수 있다는 뜻이다. 그래서 두 모듈이 **이 함수 하나**를 쓴다.
#
# 세 가지를 거른다.
#   1. 복합 사건(`n_merged > 1`)  같은 날 여러 공시가 묶인 사건은 반응을 한 공시
#      탓으로 돌릴 수 없다 (ADR-016)
#   2. 자회사 공시                `...(자회사의 주요경영사항)`은 종속회사 사건을
#      모회사가 알리는 공시라 모회사 주주에게는 다른 사건이다
#   3. 계약 해지                  `공급계약해지`는 체결과 **부호가 반대인 사건**이다.
#      섞으면 평균이 상쇄된다. 기본값은 체결만 본다
CONTRACT_ACTIONS = ("체결", "해지")
# 체결/해지를 가르는 유형. **공급계약만이다.**
# 왜 전 유형에 걸지 않나: `자기주식 신탁계약 체결 결정`·`신탁계약 해지 결정`처럼 다른
# 유형의 공시명에도 '체결'·'해지'가 들어 있다. 전부에 걸면 자기주식 표본이 조용히
# 줄어들고 이미 발표한 숫자와 어긋난다. 유형을 늘릴 때는 그 유형의 공시명을 먼저 센다.
ACTION_CATEGORIES = ("공급계약",)
AUTO = "auto"                     # action 기본값 — 유형을 보고 정한다
SAMPLE_RULE_TEXT = ("단독 사건만(같은 날 공시가 묶인 사건 제외) · 자회사 공시 제외 · "
                    "공급계약은 체결만(해지 제외)")


def default_action(category: str | None) -> str | None:
    """그 유형에 체결/해지를 갈라야 하나. 갈라야 하면 `체결`, 아니면 None."""
    return "체결" if str(category or "") in ACTION_CATEGORIES else None


def contract_action(report_nm: str | None) -> str | None:
    """공시명 -> `체결` / `해지` / None.

    `subtype` 열로는 가를 수 없다 — `event_panel.csv`의 공급계약 675건은 `subtype`이
    전부 비어 있다(2026-11-21 확인). 공시명에 '해지'가 들어가는 14건이 해지다.
    하위유형 산출물(`advanced/m0_labeled.csv`의 `공급계약-해지`)과 같은 기준이다.
    """
    t = str(report_nm or "")
    if not t:
        return None
    if "해지" in t:
        return "해지"
    if "체결" in t:
        return "체결"
    return None


def event_sample(df, *, category: str | None = None, corp_name: str | None = None,
                 subtype: str | None = None, group: str | None = None,
                 action: str | None = AUTO, singles_only: bool = True,
                 exclude_subsidiary: bool = True):
    """**사건 표본을 거르는 단 하나의 함수.** 돌려주는 것은 `(걸러진 표, 제외 내역)`.

    `action`의 기본값 `AUTO`는 `category`를 보고 정한다 — `ACTION_CATEGORIES`에 든
    유형(공급계약)만 체결/해지를 가르고 나머지는 섞어서 본다. `category`를 안 주면
    가르지 않는다. 공시명에서 체결·해지를 못 읽는 행(정기보고서 등)은 그대로 통과한다.

    제외 내역(`dropped`)은 **답변에 적으려고** 돌려준다. "439건"만 보여 주면 588건에서
    어떻게 439건이 됐는지 사용자가 알 수 없고, 다른 모듈이 588건으로 말하면 어느 쪽이
    맞는지 가릴 수 없다.
    """
    import pandas as pd
    if action == AUTO:
        action = default_action(category)
    out = df
    dropped = {}

    def drop(key, mask):
        """`mask`가 참인 행을 버리고 버린 개수를 적는다."""
        nonlocal out
        n = int(mask.sum())
        if n:
            dropped[key] = n
            out = out[~mask]

    cat_col = _pick(out, "category")
    if category and cat_col is not None:
        out = out[out[cat_col].astype(str) == str(category)]
    grp_col = _pick(out, "category_group", "group")
    if group and grp_col is not None:
        out = out[out[grp_col].astype(str) == str(group)]
    name_col = _pick(out, "corp_name")
    if corp_name and name_col is not None:
        out = out[out[name_col].astype(str) == str(corp_name)]
    sub_col = _pick(out, "subtype")
    if subtype and sub_col is not None:
        out = out[out[sub_col].astype(str) == str(subtype)]

    nm = _pick(out, "n_merged")
    if singles_only and nm is not None:
        drop("복합사건", pd.to_numeric(out[nm], errors="coerce").fillna(1) != 1)
    flag = _pick(out, "is_subsidiary", "subsidiary_report")
    if exclude_subsidiary and flag is not None:
        drop("자회사공시", out[flag].astype(str).str.lower() == "true")
    rn = _pick(out, "report_nm")
    if action and rn is not None:
        acts = out[rn].map(contract_action)
        # **읽을 수 있는 행만 거른다.** 공시명에서 체결·해지를 못 읽는 유형(`None`)은
        # 남긴다 — 정기보고서까지 떨어뜨리면 표본이 사라진다.
        drop(f"{'해지' if action == '체결' else '체결'}공시",
             acts.notna() & (acts != action))
    return out, dropped


def _dropped_text(dropped: dict) -> str:
    """제외 내역 -> 사람이 읽는 한 줄. 비면 빈 문자열."""
    label = {"복합사건": "같은 날 다른 공시와 겹친 사건", "자회사공시": "자회사 공시",
             "해지공시": "계약 해지 공시", "체결공시": "계약 체결 공시"}
    bits = [f"{label.get(k, k)} {v}건" for k, v in dropped.items() if v]
    return ("제외: " + " · ".join(bits)) if bits else ""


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
                 exclude_subsidiary: bool = True, action: str | None = AUTO,
                 corp_name: str | None = None) -> dict:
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
    if action == AUTO:
        action = default_action(category)

    cat_col = _pick(df, "category")
    sub_col = _pick(df, "subtype")
    risk_col = _pick(df, "debt_q3")
    grp_col = _pick(df, "category_group", "group")
    family = CL.family_of(category)

    def rows_at(level):
        """그 단계의 **조건에만** 맞는 행 (표본 규칙은 아직 안 걸었다)."""
        if level == "하위유형×재무위험":
            if not (subtype and debt_q and sub_col and risk_col):
                return None
            return df[(df[cat_col].astype(str) == category)
                      & (df[sub_col].astype(str) == subtype)
                      & (df[risk_col].astype(str) == debt_q)]
        if level == "하위유형":
            s = df[df[cat_col].astype(str) == category]
            if subtype and sub_col:
                s = s[s[sub_col].astype(str) == subtype]
            return s
        if level == "사건 가족":
            if not (family and grp_col):
                return None
            return df[df[grp_col].astype(str) == family]
        return None

    def cut(level):
        """조건 + **표본 규칙**(`event_sample`)을 다 건 행과 제외 내역.

        표본 규칙을 여기서 직접 적지 않고 `event_sample`에 맡기는 이유는
        `explain.peer_cases`가 같은 함수를 쓰기 때문이다 — 통계와 과거 사례가 같은
        집단에서 나와야 한다(결정: 표본 정의는 한 곳).
        """
        raw = rows_at(level)
        if raw is None:
            return None, {}
        return event_sample(raw, corp_name=corp_name, action=action, singles_only=True,
                            exclude_subsidiary=exclude_subsidiary)

    def pack(level, s, dropped, tried, small):
        vals = s[car].astype(float).dropna()
        members = [str(x) for x in s.loc[vals.index, "rcept_no"]]
        out = {"level": level, "category": category, "subtype": subtype,
               "corp_name": corp_name,
               # **비교에 실제로 들어간 사건의 접수번호.** 근거를 추적할 수 있어야
               # 한다(철칙 3) — 리포트의 "유사 사례 목록"과 평균 경로 그림이
               # 이 목록을 그대로 쓴다. 통계와 그림이 다른 집단을 보면 안 된다.
               "members": members,
               "debt_q": debt_q, "family": family, "window": window,
               "dropped": dropped, "dropped_text": _dropped_text(dropped),
               "n_subsidiary_excluded": dropped.get("자회사공시", 0),
               "n_found": int(len(s)), "n_calc": int(len(vals)), "n": int(len(vals)),
               "n_small": bool(small), "min_n": min_n, "stages": tried,
               "sample_rule": SAMPLE_RULE_TEXT,
               "source": df.attrs.get("source", ""),
               "duration": duration_stats(category, path=path)}
        if len(vals):
            out.update(median_car=float(vals.median()), mean_car=float(vals.mean()),
                       p10=float(vals.quantile(0.10)), p90=float(vals.quantile(0.90)),
                       q25=float(vals.quantile(0.25)), q75=float(vals.quantile(0.75)),
                       # **오른 비율** — "중앙값 +0.40%"만 보면 거의 다 올랐다고 읽힌다.
                       # 실제로는 절반 조금 넘는다(공급계약 54%). 분포의 폭과 함께
                       # 이 비율을 보여 주는 것이 과장을 막는다.
                       pos_ratio=float((vals > 0).mean()),
                       # 대표 사례 — 분포를 대표하게 5건(아래·1사분위·중앙·3사분위·위).
                       # 근거 블록에 접수번호로 싣는다(철칙 3).
                       representative=_representative(s, vals))
        else:
            out.update(median_car=None, mean_car=None, p10=None, p90=None,
                       q25=None, q75=None, pos_ratio=None, representative=[])
        return out

    tried = []
    last_level, last_s, last_dropped = None, None, {}
    for level in STAGE_ORDER:
        s, dropped = cut(level)
        if s is None:
            continue
        vals = s[car].astype(float).dropna()
        tried.append({"level": level, "n_found": int(len(s)), "n_calc": int(len(vals))})
        last_level, last_s, last_dropped = level, s, dropped
        if len(vals) >= min_n:
            return pack(level, s, dropped, tried, small=False)

    # 어느 단계에서도 못 채웠다 — 가장 넓은 단계의 수치를 **참고용으로** 돌려준다
    if last_s is None:
        return {"level": None, "category": category, "subtype": subtype,
                "corp_name": corp_name, "debt_q": debt_q,
                "family": family, "window": window, "dropped": {}, "dropped_text": "",
                "n_subsidiary_excluded": 0, "n_found": 0, "n_calc": 0, "n": 0,
                "n_small": True, "min_n": min_n, "stages": tried, "members": [],
                "sample_rule": SAMPLE_RULE_TEXT, "source": df.attrs.get("source", ""),
                "median_car": None, "mean_car": None, "p10": None, "p90": None,
                "q25": None, "q75": None, "pos_ratio": None, "representative": [],
                "duration": duration_stats(category, path=path)}
    return pack(last_level, last_s, last_dropped, tried, small=True)


def _representative(s, vals, limit: int = 5) -> list:
    """분포를 대표하는 사례 `limit`건. 아래·1사분위·중앙·3사분위·위에서 고른다.

    한쪽만 보여 주지 않으려고 분위로 고른다 — 가장 많이 오른 5건을 보여 주면
    "이런 공시는 오른다"로 읽힌다. `explain.peer_cases`와 **같은 고르는 법**이다.
    """
    order = vals.sort_values()
    n = len(order)
    if n == 0:
        return []
    picks = sorted({0, n // 4, n // 2, (3 * n) // 4, n - 1})[:limit]
    out = []
    for i in picks:
        idx = order.index[i]
        row = s.loc[idx]
        out.append({"corp_name": str(row.get("corp_name", "")),
                    "event_date": str(row.get("event_date", ""))[:10],
                    "rcept_no": str(row.get("rcept_no", "")),
                    "report_nm": " ".join(str(row.get("report_nm", "")).split()),
                    "car_pct": round(float(order.iloc[i]) * 100, 2)})
    return out


def firm_cases(corp_name: str, category: str | None = None, *, window: str = "0_1",
               limit: int = 5, path=None, min_n: int = MIN_N,
               action: str | None = AUTO, exclude_subsidiary: bool = True) -> dict:
    """**그 기업의 그 유형 공시 사례.** 기업을 지정한 질문에 먼저 보여 줄 표다.

    왜 필요한가: `현대차 공급계약 공시가 나오면...`에 유형 전체(439건) 통계만 답하면
    사용자는 그것이 현대차 사례인 줄 안다. 실제로 현대자동차는 분석 표본에 공급계약
    사건이 **0건**이다(2026-11-21 확인). 기업 사례 수를 먼저 말하고, 적으면 유형으로
    대신한다는 것을 **명시**해야 한다.

    표본 규칙은 `event_sample` 하나에서 온다 — 유형 통계와 같은 집단이다.

    반환
      n_found / n_calc   조건에 맞는 사건 / 그중 CAR을 계산할 수 있는 사건
      enough             `n_calc >= min_n`인가. False면 호출부가 유형 통계로 대신한다
      cases              최근 순 `limit`건 (공시일·공시명·접수번호·CAR)
      median_car ...     사례가 있을 때만. **적으면 "보통"이라고 말하지 않는다**
      dropped_text       제외 내역 한 줄
    """
    out = {"corp_name": corp_name, "category": category, "window": window,
           "n_found": 0, "n_calc": 0, "enough": False, "min_n": min_n,
           "cases": [], "median_car": None, "mean_car": None, "pos_ratio": None,
           "p10": None, "p90": None, "dropped": {}, "dropped_text": "",
           "sample_rule": SAMPLE_RULE_TEXT, "source": ""}
    try:
        df = _load_event_panel(path)
    except FileNotFoundError:
        return out
    car = _pick(df, f"car_{window}", f"car({window})", "car")
    if car is None:
        return out
    sel, dropped = event_sample(df, category=category, corp_name=corp_name,
                                action=action, singles_only=True,
                                exclude_subsidiary=exclude_subsidiary)
    vals = sel[car].astype(float).dropna()
    out.update(n_found=int(len(sel)), n_calc=int(len(vals)), dropped=dropped,
               dropped_text=_dropped_text(dropped),
               source=df.attrs.get("source", ""),
               enough=bool(len(vals) >= min_n))
    if not len(vals):
        return out
    # 사례 표는 **최근 순**이다. 통계용 대표 사례(`_representative`)는 분위로 고르지만,
    # 기업 사례는 "그 회사가 최근에 무엇을 공시했나"가 궁금한 것이라 날짜 순이 맞다.
    rows = sel.loc[vals.index].copy()
    rows["_car"] = vals
    rows = rows.sort_values("event_date", ascending=False)
    for _, r in rows.head(limit).iterrows():
        out["cases"].append({"event_date": str(r.get("event_date", ""))[:10],
                             "rcept_no": str(r.get("rcept_no", "")),
                             "report_nm": " ".join(str(r.get("report_nm", "")).split()),
                             "car_pct": round(float(r["_car"]) * 100, 2)})
    out.update(median_car=float(vals.median()), mean_car=float(vals.mean()),
               pos_ratio=float((vals > 0).mean()),
               p10=float(vals.quantile(0.10)), p90=float(vals.quantile(0.90)))
    return out


def format_firm_cases(f: dict) -> str:
    """기업 사례 블록. **건수가 적으면 "유형 전체로 대신한다"를 적는다.**"""
    who = f.get("corp_name") or "이 기업"
    what = f.get("category") or "해당 유형"
    win = str(f.get("window", "0_1")).replace("_", ",+")
    head = f"[{who}의 {what} 공시 사례]"
    if f["n_calc"] == 0:
        extra = ""
        if f.get("n_found"):
            extra = f" (조건에 맞는 공시 {f['n_found']}건이 있으나 주가 반응을 계산할 수 없습니다)"
        elif f.get("dropped_text"):
            extra = f" ({f['dropped_text']})"
        return (f"{head}\n  분석 표본에 {who}의 {what} 사건이 **0건**입니다{extra}.\n"
                f"  → 아래 통계는 {who}가 아니라 **{what} 유형 전체**의 과거 반응입니다.")
    lines = [head, f"  사건 {f['n_calc']}건" + (f" · {f['dropped_text']}"
                                              if f.get("dropped_text") else "")]
    for c in f["cases"]:
        lines.append(f"    {c['event_date']}  CAR({win}) {c['car_pct']:+.2f}%  "
                     f"{c['report_nm']}  (접수번호 {c['rcept_no']})")
    if f["enough"]:
        lines.append(f"  중앙값 {f['median_car']:+.2%} · 오른 사례 {f['pos_ratio']:.0%}")
    else:
        lines.append(f"  → 이 기업 사례가 {f['n_calc']}건으로 {f['min_n']}건보다 적어 "
                     f"\"보통 이렇다\"고 말할 수 없습니다. "
                     f"아래 통계는 **{what} 유형 전체**로 대신합니다.")
    return "\n".join(lines)


def duration_headline(s: dict) -> str:
    """지속기간을 **한 문장으로**. 길게 적힌 산출물 문장은 접어 둔다(`format_staged`).

    왜 한 문장인가: 기존 출력은 `지속기간: 지속기간(공급계약 유형 기준): +1일 이후
    추가 움직임은 통계적으로 확인되지 않았습니다(사건창 1~2일 안에 반영이 끝났다는
    뜻), 최종 CAR의 90%에 도달한 날은 10거래일, 변동성은 ...`처럼 라벨이 두 번 나오고
    세 가지 이야기가 한 줄에 붙어 있었다. 먼저 결론 한 문장, 세부는 아래로 내린다.
    """
    d = (s or {}).get("duration") or {}
    if not d:
        return "반응이 얼마나 이어졌는지는 확인되지 않았습니다(지속기간 산출물 없음)."

    def sig(w):
        """`format_duration`과 **같은 기준**으로 본다 — 공시일 군집 보정 p(ADR-016)."""
        w = w or {}
        p = w.get("p_cl", w.get("p"))
        return (p is not None) and p < ALPHA

    s5, s20 = sig(d.get("car_2_5")), sig(d.get("car_2_20"))
    if not s5 and not s20:
        return "반응은 공시 당일~다음날(1~2거래일) 안에 끝났습니다 — 그 뒤 추가 움직임은 확인되지 않았습니다."
    later = d.get("car_2_20") if s20 else d.get("car_2_5")
    mean = (later or {}).get("mean")
    base = (d.get("car_0_1") or {}).get("mean")
    win = "2~20거래일" if s20 else "2~5거래일"
    if base is not None and mean is not None and base * mean < 0:
        return f"반응이 공시 뒤 {win}에 반대 방향으로 되돌아왔습니다(평균 {mean * 100:+.2f}%)."
    if mean is not None:
        return f"반응이 공시 뒤 {win}까지 같은 방향으로 더 이어졌습니다(평균 {mean * 100:+.2f}%)."
    return f"반응이 공시 뒤 {win}에도 이어졌습니다."


def duration_details(s: dict) -> list:
    """지속기간 세부 — 접어 둘 줄들. 숫자가 있는 것만 나온다."""
    d = (s or {}).get("duration") or {}
    out = []
    if not d:
        return out
    if d.get("car90_day") is not None:
        out.append(f"최종 누적 반응의 90%에 도달한 날: 공시 후 {_maybe_float(d['car90_day']):.0f}거래일")
    vp = _maybe_float(d.get("vr_peak"))
    if vp is not None:
        line = f"주가 흔들림(변동성)은 평소의 최대 {vp:.2f}배까지 올랐습니다"
        back = d.get("vr_normal_day")
        bf = _maybe_float(back)
        line += (f" — 평소 수준으로 돌아온 날은 공시 후 {bf:.0f}거래일"
                 if bf is not None else " — 평소 수준으로 돌아온 날은 확인되지 않았습니다")
        out.append(line)
    if d.get("n_long"):
        out.append(f"장기 구간을 볼 수 있었던 사건: {d['n_long']}건 "
                   f"(2026-07 이후 공시는 사후 60거래일이 아직 없습니다)")
    return out


def format_staged(s: dict, *, show_details: bool = False) -> str:
    """단계적 통계를 답변 블록으로. **찾은 건수와 계산 가능 건수를 함께 쓴다.**

    `show_details=False`면 지속기간 세부와 범위 확장 경로를 "자세히" 한 줄로 접는다 —
    처음 보는 사람에게는 결론 문장이 먼저 와야 한다.
    """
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
    # **기업으로 좁힌 통계면 제목에 적는다.** 적지 않으면 유형 전체 분포로 읽힌다.
    who = s.get("corp_name")
    if who:
        scope = f"{who} 한 기업"
        where = f"{who}의 {where}"
    win = s["window"].replace("_", ",+")

    lines = [f"[과거 반응 통계 — 비교 범위: {scope}]",
             f"  대상: {where}",
             f"  사건 {s['n_calc']}건"
             + (f" (조건에 맞는 {s['n_found']}건 중 주가 반응을 계산할 수 있는 건수)"
                if s["n_found"] != s["n_calc"] else "")
             + ("  ← 기준(%d건) 미만이라 참고용입니다" % s["min_n"]
                if s.get("n_small") else "")]
    if s.get("median_car") is not None:
        lines.append(f"  공시 당일~다음날 누적 반응(CAR({win})) 중앙값 {s['median_car']:+.2%}"
                     + (f" · 오른 사례 {s['pos_ratio']:.0%}"
                        if s.get("pos_ratio") is not None else ""))
        # **"10~90분위"를 풀어 쓴다.** 분위라는 말을 모르면 범위의 뜻이 전달되지 않는다.
        lines.append(f"  사례 10건 중 8건이 {s['p10']:+.2%} ~ {s['p90']:+.2%} 사이였습니다"
                     + (f" (가운데 절반은 {s['q25']:+.2%} ~ {s['q75']:+.2%})"
                        if s.get("q25") is not None else ""))
    # 표본 규칙은 **내부 용어 없이** 한 줄로. 어느 결정으로 그랬는지는 사용자 화면에
    # 쓰지 않는다 — 문서(`docs/`)와 ADR이 그 기록을 들고 있다.
    if s.get("dropped_text"):
        # 이유는 **실제로 뺀 것만** 적는다. 자회사 공시를 0건 뺀 답변에 "자회사 공시는
        # 반응을 돌릴 수 없어 뺐습니다"가 붙으면 없는 제외를 설명하는 말이 된다.
        why = {"복합사건": "같은 날 여러 공시가 겹치면 반응을 이 공시 탓으로 돌릴 수 없습니다",
               "자회사공시": "자회사가 주체인 공시는 모회사 주주에게는 다른 사건입니다",
               "해지공시": "계약 해지는 체결과 반대 방향의 사건입니다"}
        got = [why[k] for k in s["dropped"] if k in why and s["dropped"][k]]
        tail = (" — " + " / ".join(got)) if got else ""
        lines.append(f"  {s['dropped_text']}{tail}")
    lines.append("  " + duration_headline(s))
    det = duration_details(s)
    if len(s.get("stages") or []) > 1:
        det.append("비교 범위를 넓힌 순서: " + " → ".join(
            f"{t['level']} {t['n_calc']}건" for t in s["stages"]))
    if det:
        if show_details:
            lines += ["    · " + x for x in det]
        else:
            lines.append(f"  (자세히 {len(det)}줄 — --details 로 펼칩니다)")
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
