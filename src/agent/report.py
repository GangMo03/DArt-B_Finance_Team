# -*- coding: utf-8 -*-
"""공시 한 건 -> 리포트 하나 (P0: 섹션 ①②③⑤⑧ + 마크다운).

이 모듈이 답하는 질문: 공시 접수번호를 주면 **무엇을 어떤 순서로** 보여 주나?

설계는 `docs/design/공시리포트-설계.md`다. 거기서 정한 것 셋을 코드로 지킨다.

  1. **LLM을 쓰지 않는다.** 문장은 템플릿이고 숫자는 산출물에서 읽은 값이다(철칙 2)
  2. **계산하지 않는다.** CAR·AR 경로는 `src/analysis/`가 만든 것을 읽기만 한다.
     경로 합이 산출물의 창별 CAR과 다르면 **리포트를 내지 않고 멈춘다**(아래 3절)
  3. **섞지 않는다.** 공시에서 읽은 값 / 과거 집계 / 확인할 것을 다른 섹션에 둔다

P0 범위는 ①공시 식별 ②공시 원문 수치 ③시장 반응 ⑤조건 ⑧한계다.
④과거 반응 통계와 ⑥지속기간은 `tools.staged_stats`·`duration_stats`가 이미 있어
`report_json(..., with_peers=True)`로 붙일 수 있고, ⑦연결 이력은 P1이다.

    python src/agent/report.py 20250418000538            # 마크다운
    python src/agent/report.py 20250418000538 --json     # JSON
"""
from __future__ import annotations

import json
import re
import sys
from functools import lru_cache
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import checklists as CL  # noqa: E402
import items as IT  # noqa: E402
import tools as T  # noqa: E402
import values as V  # noqa: E402

SCHEMA_VERSION = "1.0"

# 금지 문장 — 투자 판단·예측을 출력하지 않는다(철칙 4). 생성 결과를 스스로 검사한다.
BANNED = (
    r"호재", r"악재", r"긍정\s*(적|신호)", r"부정\s*(적|신호)",
    r"오를\s*것", r"내릴\s*것", r"상승할\s*것", r"하락할\s*것",
    r"사도\s*(된다|됩니다|좋)", r"팔아야", r"매수\s*(추천|하세요)", r"매도\s*(추천|하세요)",
    r"목표\s*주가", r"수익률을?\s*보장", r"투자\s*(추천|권유)",
)
BANNED_RE = re.compile("|".join(BANNED))

# 경로 합과 창별 CAR이 이만큼까지는 어긋날 수 있다(부동소수점·반올림)
CAR_TOLERANCE = 1e-6


class ReportError(RuntimeError):
    """리포트를 낼 수 없을 때. **틀린 리포트를 내느니 멈춘다.**"""


# ---------------------------------------------------------------------------
# 산출물 읽기
# ---------------------------------------------------------------------------
def _panel(path=None):
    return T._load_event_panel(path)


def _ar_panel(path=None):
    """AR 패널(`ar_panel.csv.gz`). 없으면 None — 경로 그래프 없이 리포트를 낸다."""
    import pandas as pd
    p = Path(path) if path else T._find_analysis_file("ar_panel.csv.gz")
    if p is None or not Path(p).exists():
        return None
    df = pd.read_csv(p, dtype={"rcept_no": str, "corp_code": str, "stock_code": str})
    df.attrs["source"] = str(p)
    return df


def _f(v):
    """CSV 칸 -> float 또는 None (빈칸·NaN을 None으로)."""
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return None if x != x else x


# ---------------------------------------------------------------------------
# 섹션
# ---------------------------------------------------------------------------
def _identity(row: dict) -> dict:
    return {
        "rcept_no": str(row.get("rcept_no", "")),
        "corp_name": row.get("corp_name", ""),
        "corp_code": str(row.get("corp_code", "")),
        "stock_code": str(row.get("stock_code", "")),
        "report_nm": row.get("report_nm", ""),
        "rcept_dt": str(row.get("rcept_dt", "")),
        "event_date": str(row.get("event_date", ""))[:10],
        "category": row.get("category", ""),
        "subtype": T._blank_to_none(row.get("subtype")),
        "category_group": (T._blank_to_none(row.get("category_group"))
                           or CL.family_of(row.get("category"))),
        "n_merged": int(_f(row.get("n_merged")) or 1),
        "merged_categories": [c for c in str(row.get("categories", "")).split("|") if c],
        "later_corrected": str(row.get("later_corrected", "")).lower() == "true",
        "is_subsidiary": str(row.get("is_subsidiary", "")).lower() == "true",
    }


def _chunks_for(rcept_no: str, root=None) -> list[dict]:
    """그 공시의 청크만 읽는다. `chunks.offsets.json`이 있으면 **필요한 줄만** 읽는다.

    전체 1.27GB를 훑으면 화면이 멈춘다 — 오프셋 색인을 쓰는 `retrieve.Index.load`에
    맡긴다(같은 규약을 두 번 구현하지 않는다).
    """
    roots = [Path(root)] if root is not None else list(T._data_roots())
    for cand in roots:
        p = Path(cand) / "parsed" / "chunks.jsonl"
        if not p.exists():
            p = Path(cand) / "chunks.jsonl"
        if not p.exists():
            continue
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from retrieve import Index                           # noqa: PLC0415
        try:
            idx = Index.load(path=p, only_rcept=[str(rcept_no)])
        except (OSError, ValueError) as e:                   # 읽기 실패는 빈칸으로
            print(f"[report] 청크를 읽지 못했습니다 ({type(e).__name__}: {e}) — ②를 비웁니다")
            return []
        return list(idx.chunks)
    return []


# 표에서 뽑힌 **후보 중 쓸 수 없는 것**을 거른다. 추출기를 고치는 게 아니라
# (values.py는 에이전트와 공유한다) 화면에 올릴 값을 고르는 규칙이다.
#   ① 연도: "2023년 3월 28일 ..." 주석 행의 첫 숫자가 2023으로 잡힌다.
#      금액 항목에 2,023원은 값이 아니다.
#   ② 한도·직전·소계 행: 이 공시의 값이 아니라 계산 근거다.
#      셀트리온 자기주식(20230622000117)에서 실제로 셋 다 나왔고,
#      거르면 "2. 취득예정금액(원) 50,000,094,000"이 남는다.
_NOT_A_VALUE_LABEL = ("한도", "직전", "소계", "누계", "산출근거")


def _usable_value(g: dict) -> bool:
    label = str(g.get("행제목", ""))
    if any(k in label for k in _NOT_A_VALUE_LABEL):
        return False
    v, unit = g.get("값"), str(g.get("단위", ""))
    if unit == "원" and isinstance(v, (int, float)) and float(v).is_integer() and 1900 <= v <= 2100:
        return False                       # 연도로 보인다
    return True


def doc_missing(rcept_no: str, root=None) -> bool:
    """이 공시가 **원문 자체가 없는** 건인가 (`parsed/docs_index.csv`에 없음).

    왜 구분하나: 원문 수치가 비는 이유가 두 가지인데 화면에는 똑같이 보인다.
      (a) 우리가 아직 그 유형의 항목을 사전에 안 넣었다  → "추출 대상이 아님"
      (b) **DART 원문 API가 그 접수번호에 문서를 주지 않았다**(`no_doc`) → 뽑을 원문이 없다
    (b)를 (a)로 적으면 "곧 넣으면 된다"로 읽혀 사실과 다르다. 실측으로 수집 대상
    7,711건 중 32건이 (b)이고, 그중 31건은 첨부만 바꾼 정정공시, 1건은 원공시다
    (`20260513000860` 한화에어로스페이스 분기보고서). 근거: E1 깔때기 분석.

    판단할 수 없으면(색인 파일이 없으면) **False를 돌려준다** — 없는 것을 있다고
    단정하기보다 평소 문구를 쓰는 쪽이 안전하다.
    """
    idx = _docs_index(None if root is None else str(root))
    return bool(idx) and str(rcept_no) not in idx


@lru_cache(maxsize=4)
def _docs_index(root: str | None) -> frozenset:
    """`docs_index.csv`의 접수번호 집합. 파일이 없으면 빈 집합(= 판단 불가)."""
    import csv
    roots = [Path(root)] if root else list(T._data_roots())
    for cand in roots:
        for q in (Path(cand) / "parsed" / "docs_index.csv",
                  Path(cand) / "docs_index.csv"):
            if q.exists():
                with open(q, encoding="utf-8-sig") as f:
                    return frozenset(r["rcept_no"] for r in csv.DictReader(f)
                                     if r.get("rcept_no"))
    return frozenset()


def _dict_facts(rcept_no: str, category: str | None, root=None) -> dict:
    """② **항목 사전(items.py) 범위 안의 수치**를 공시 원문에서 뽑는다 (설계 P1).

    사전 밖 항목은 뽑지 않는다 — 빈칸은 빈칸으로 둔다. 이름·날짜 항목(계약상대방·
    계약기간 등)은 수치 추출기(values.py)의 대상이 아니라 `missing`에 사유와 함께
    적는다. **여기서 새 파서를 만들지 않는다.** 에이전트가 쓰는 추출기를 그대로 쓴다.
    """
    out = {"items": [], "derived": [], "missing": [], "source": None}
    if not category:
        return out
    # CATEGORY_ALIAS의 값은 **튜플**이다 ('공급계약' -> ('공급계약',)). 그대로 쓰면
    # 어느 항목과도 안 맞아 ②가 통째로 빈다 — 실제로 그랬다.
    cats = {str(category)}
    alias = IT.CATEGORY_ALIAS.get(str(category))
    if alias:
        cats |= set(alias if isinstance(alias, (list, tuple, set)) else [alias])
    want = [it for it in IT.ITEMS if cats & set(it.categories or ())]
    if not want:
        return out
    hits = _chunks_for(rcept_no, root)
    if not hits:
        return out
    got = [g for g in V.extract(hits, want) if _usable_value(g)]
    seen = set()
    for g in got:
        if g["항목"] in seen:
            continue
        seen.add(g["항목"])
        out["items"].append({"항목": g["항목"], "값": g["값"], "단위": g.get("단위", ""),
                             "원문표기": g.get("원문표기", ""), "행제목": g.get("행제목", ""),
                             "rcept_no": str(rcept_no)})
    for it in want:
        if it.name in seen:
            continue
        reason = "NOT_FOUND" if it.kind == "수치" else f"수치 추출 범위 밖({it.kind} 항목)"
        out["missing"].append({"항목": it.name, "상태": reason})
    if out["items"]:
        out["source"] = "parsed/chunks.jsonl (항목 사전 + values.py)"
    return out


def _facts(rcept_no: str, root=None, category: str | None = None) -> dict:
    """② 공시 원문 수치.

    유상증자는 `meta/rights_offer_terms.csv`(전용 추출기)를 먼저 보고,
    없으면 **항목 사전(items.py) 범위 안의 수치**를 원문에서 뽑는다(설계 P1).
    둘 다 없으면 빈 목록 — 리포트는 그 블록을 **"집계 없음"으로 비워 둔다.**
    다른 값을 끌어오지 않는다.
    """
    import csv
    out = {"items": [], "derived": [], "missing": [], "source": None}
    # `root`를 주면 **거기만** 본다. 테스트가 합성 데이터만 읽게 하려는 것이고,
    # 주지 않으면 평소대로 드라이브 데이터 폴더에서 찾는다.
    roots = [Path(root)] if root is not None else list(T._data_roots())
    p = None
    for cand in roots:
        for q in (Path(cand) / "meta" / "rights_offer_terms.csv",
                  Path(cand) / "rights_offer_terms.csv"):
            if q.exists():
                p = q
                break
        if p:
            break
    if p is None:
        return _dict_facts(rcept_no, category, root)
    with open(p, encoding="utf-8-sig") as f:
        row = next((r for r in csv.DictReader(f) if r["rcept_no"] == str(rcept_no)), None)
    if row is None:
        return _dict_facts(rcept_no, category, root)
    out["source"] = str(p)
    pairs = (("신주수", "new_shares", "주"), ("증자전 발행주식총수", "shares_before", "주"),
             ("신주 발행가액", "offer_price", "원"), ("기준주가", "base_price", "원"))
    for label, key, unit in pairs:
        v = _f(row.get(key))
        if v is None:
            out["missing"].append({"항목": label, "상태": "NOT_DISCLOSED"})
        else:
            out["items"].append({"항목": label, "값": v, "단위": unit,
                                 "rcept_no": str(rcept_no)})
    dil, dd, dc = _f(row.get("dilution_rate")), _f(row.get("discount_rate_disclosed")), _f(row.get("discount_rate_computed"))
    if dil is not None:
        out["derived"].append({"항목": "희석률", "값": dil,
                               "산식": "신주 수 ÷ 증자 전 발행주식총수"})
    if dd is not None or dc is not None:
        out["derived"].append({"항목": "할인율", "값": dd if dd is not None else dc,
                               "비고": ("공시에 적힌 값" if dd is not None else "계산값"),
                               "계산값": dc, "공시값": dd})
    if row.get("offer_type"):
        out["items"].append({"항목": "배정 방식", "값": row["offer_type"], "단위": "",
                             "rcept_no": str(rcept_no)})
    if row.get("notes"):
        out["missing"].append({"항목": "검토 표시", "상태": "UNKNOWN", "내용": row["notes"]})
    return out


def _market(row: dict, ar=None) -> dict:
    """③ 시장 반응. **읽기만 한다** — 경로 합으로 창별 CAR을 검증하되 덮어쓰지 않는다."""
    wins = {}
    for w in ("CAR_-5_-1", "CAR_-1_1", "CAR_0_1", "CAR_0_5", "CAR_0_20"):
        v = _f(row.get(w))
        if v is not None:
            wins[w] = v
    out = {
        "windows": wins,
        "bhar": {k: _f(row.get(k)) for k in ("BHAR_0_20", "BHAR_0_60")
                 if _f(row.get(k)) is not None},
        "obs_max_rel_day": int(_f(row.get("obs_max_rel_day")) or 0),
        "sigma_pre": _f(row.get("sigma_pre")),
        "path": [], "path_source": None, "path_check": None,
    }
    s = out["sigma_pre"]
    if s:
        out["standardized"] = {k: v / s for k, v in wins.items()}
    if ar is None:
        return out
    e = ar[ar["rcept_no"].astype(str) == str(row.get("rcept_no"))].sort_values("rel_day")
    if e.empty:
        return out
    out["path"] = [{"rel_day": int(r.rel_day), "date": str(r.date)[:10], "ar": float(r.ar)}
                   for r in e.itertuples() if r.ar == r.ar]
    out["path_source"] = ar.attrs.get("source", "")
    out["path_check"] = _check_path(out["path"], wins)
    return out


def _check_path(path: list[dict], windows: dict) -> dict:
    """**안전장치**: 경로의 구간 합이 산출물의 창별 CAR과 같은지 본다.

    다르면 둘 중 하나가 틀린 것이고, 어느 쪽인지 리포트가 판단할 수 없다.
    그래서 조용히 고르지 않고 `ok=False`로 돌려주고 호출부가 멈춘다.
    """
    by_day = {d["rel_day"]: d["ar"] for d in path}
    checks = []
    for name, (a, b) in (("CAR_-5_-1", (-5, -1)), ("CAR_0_1", (0, 1)),
                         ("CAR_0_5", (0, 5)), ("CAR_0_20", (0, 20))):
        want = windows.get(name)
        if want is None:
            continue
        days = [d for d in range(a, b + 1)]
        if any(d not in by_day for d in days):
            checks.append({"window": name, "ok": None, "reason": "경로에 없는 거래일"})
            continue
        got = sum(by_day[d] for d in days)
        checks.append({"window": name, "ok": abs(got - want) <= CAR_TOLERANCE,
                       "sum": got, "table": want, "diff": got - want})
    bad = [c for c in checks if c["ok"] is False]
    return {"ok": not bad, "checks": checks}


def _condition(row: dict) -> dict:
    out = {k: _f(row.get(k)) for k in ("debt_ratio", "icr", "log_assets")}
    out["debt_q3"] = row.get("debt_q3") or None
    out["as_of_rule"] = "재무 수치는 해당 보고서 공시일부터 사용 (철칙 1, risk_metrics.as_of)"
    return out


def _limits(row: dict, market: dict, peers: dict | None) -> dict:
    notes = []
    obs = market.get("obs_max_rel_day") or 0
    if obs < 60:
        notes.append(f"사후 관측이 {obs}거래일까지만 있습니다 — 장기 창(0,+60)은 계산되지 않았습니다")
    if "CAR_0_20" in market.get("windows", {}):
        notes.append("장기 창(0,+20)은 ±20거래일 겹침이 98.6%입니다 — 다른 공시 효과가 섞입니다")
    if str(row.get("later_corrected", "")).lower() == "true":
        notes.append("이 공시는 나중에 정정됐습니다 — 분석에는 공시 시점 값을 씁니다")
    if int(_f(row.get("n_merged")) or 1) > 1:
        notes.append(f"같은 날 공시 {int(_f(row.get('n_merged')))}건이 한 사건으로 묶였습니다 — "
                     "유형을 하나로 말할 수 없습니다(ADR-016)")
    if str(row.get("is_subsidiary", "")).lower() == "true":
        notes.append("자회사·종속회사의 주요경영사항 공시입니다 — 모회사 주주에게는 다른 사건입니다")
    if peers and peers.get("n_small"):
        notes.append(f"비교 표본이 기준({peers.get('min_n')}건) 미만이라 참고용입니다")
    notes.append("주가 패널 2026-09-14~11-06 구간은 KRX 정규장 종가와 다릅니다(주 결과 영향 0건)")
    return {"notes": notes,
            "no_advice": "투자 판단·주가 예측을 답하지 않습니다 (작업 철칙 4)"}


# ---------------------------------------------------------------------------
# 조립
# ---------------------------------------------------------------------------
def report_json(rcept_no: str, *, path=None, ar_path=None, facts_root=None,
                with_peers: bool = True) -> dict:
    df = _panel(path)
    hit = df[df["rcept_no"].astype(str) == str(rcept_no)]
    if hit.empty:
        raise ReportError(
            f"{rcept_no}를 event_panel에서 찾지 못했습니다. "
            "분석 대상(2023-01~2026-08 공시, 추정 기간 확보)이 아닐 수 있습니다")
    row = hit.iloc[0].to_dict()

    market = _market(row, _ar_panel(ar_path))
    chk = market.get("path_check")
    if chk and chk["ok"] is False:
        bad = [c for c in chk["checks"] if c["ok"] is False]
        raise ReportError(
            "AR 경로 합이 car_table의 창별 CAR과 다릅니다 — 리포트를 내지 않습니다.\n  "
            + "\n  ".join(f"{c['window']}: 경로합 {c['sum']:.8f} vs 표 {c['table']:.8f} "
                          f"(차이 {c['diff']:+.2e})" for c in bad))

    peers = None
    if with_peers and row.get("category"):
        try:
            peers = T.staged_stats(str(row["category"]),
                                   subtype=row.get("subtype") or None,
                                   debt_q=row.get("debt_q3") or None, path=path)
        except Exception:
            peers = None

    out = {
        "schema_version": SCHEMA_VERSION,
        "model": "market_adj",
        "source_dir": Path(df.attrs.get("source", "")).parent.name,
        "1_identity": _identity(row),
        "2_facts": _facts(str(rcept_no), root=facts_root,
                          category=row.get("category")),
        "3_market_reaction": market,
        "5_condition": _condition(row),
        "8_limits": _limits(row, market, peers),
    }
    # 원문이 없는 공시(`no_doc`)는 "추출 대상이 아님"과 **다른 사유**다 (F4-1)
    out["2_facts"]["원문미제공"] = doc_missing(str(rcept_no), facts_root)
    if peers:
        out["4_peer_stats"] = peers
    fam = CL.family_of(row.get("category"))
    if fam:
        out["7_checklist"] = {"family": fam, "lines": list(CL.checklist(family=fam))}
    return _no_nan(out)


def _no_nan(obj):
    """NaN을 None으로 바꾼다 — **NaN이 섞이면 JSON이 아니다.**

    `json.dumps`는 NaN을 그대로 쓰지만 표준 JSON이 아니라서 브라우저·다른 언어의
    파서가 거부한다. 패널에서 온 빈칸은 float('nan')으로 들어오므로 마지막에 한 번
    씻는다. 화면·API로 내보내는 쪽에서 매번 신경 쓰지 않게 여기서 막는다."""
    import math
    if isinstance(obj, dict):
        return {k: _no_nan(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_no_nan(v) for v in obj]
    if isinstance(obj, float) and math.isnan(obj):
        return None
    return obj


# ---------------------------------------------------------------------------
# 템플릿 문장 (LLM 없음)
# ---------------------------------------------------------------------------
def _pct(v, digits=2, signed=True):
    """비율을 사람이 읽는 꼴로. 수익률은 부호를 붙이고, 희석률·할인율은 붙이지 않는다."""
    if v is None:
        return "—"
    return f"{v * 100:+.{digits}f}%" if signed else f"{v * 100:.{digits}f}%"


def to_markdown(rep: dict) -> str:
    i, m, c = rep["1_identity"], rep["3_market_reaction"], rep["5_condition"]
    L = [f"# {i['corp_name']} · {i['report_nm']} ({i['rcept_dt']})", ""]
    L.append(f"사건일은 {i['event_date']}(공시일 = 0일)입니다. 접수번호 {i['rcept_no']}."
             + (f" 같은 날 공시 {i['n_merged']}건이 한 사건으로 묶였습니다."
                if i["n_merged"] > 1 else " 같은 날 다른 공시는 없습니다(단독 사건)."))
    L += ["", "## ② 공시 원문 수치", ""]
    f = rep["2_facts"]
    if f["items"] or f["derived"]:
        for it in f["items"]:
            v = it["값"]
            L.append(f"- {it['항목']}: " + (f"{v:,.0f}{it['단위']}" if isinstance(v, float)
                                            else f"{v}{it['단위']}"))
        for d in f["derived"]:
            L.append(f"- {d['항목']}: {_pct(d['값'], signed=False)}" + (f"  ({d['산식']})" if d.get("산식") else ""))
        L.append("")
        L.append(f"근거: {i['report_nm']} ({i['rcept_dt']}, 접수번호 {i['rcept_no']})")
    else:
        if f.get("원문미제공"):
            L.append("**이 공시는 DART가 원문 문서를 제공하지 않습니다**(원문 미제공). "
                     "수치를 뽑을 원문 자체가 없어 비어 있습니다 — 추출 대상이 아니어서가 아닙니다.")
        else:
            L.append("이 유형의 원문 수치는 아직 추출 대상이 아닙니다 — 집계 없음.")
    L += ["", "## ③ 시장 반응", ""]
    w = m["windows"]
    if "CAR_0_1" in w:
        s = m.get("standardized", {}).get("CAR_0_1")
        L.append(f"공시 당일과 다음 거래일 누적 비정상수익률 CAR(0,+1)은 {_pct(w['CAR_0_1'])}였습니다."
                 + (f" 사건 직전 변동성으로 표준화하면 {s:+.2f}σ입니다." if s is not None else ""))
    L.append("| 창 | " + " | ".join(w) + " |")
    L.append("|---|" + "---|" * len(w))
    L.append("| CAR | " + " | ".join(_pct(v) for v in w.values()) + " |")
    if m["path"]:
        L.append("")
        L.append(f"일별 AR 경로 {len(m['path'])}행 (rel_day "
                 f"{m['path'][0]['rel_day']} ~ {m['path'][-1]['rel_day']}).")
        if m.get("path_check", {}).get("ok"):
            L.append("경로 합과 표의 창별 CAR이 일치합니다.")
    if "4_peer_stats" in rep:
        L += ["", "## ④ 과거 반응 통계", "", T.format_staged(rep["4_peer_stats"])]
    L += ["", "## ⑤ 조건", ""]
    if c.get("debt_ratio") is not None:
        L.append(f"이 사건 시점의 부채비율은 {c['debt_ratio']:.2f}"
                 + (f"로 {c['debt_q3']} 구간입니다." if c.get("debt_q3") else "입니다."))
    L.append(c["as_of_rule"])
    if "7_checklist" in rep:
        L += ["", "## ⑦ 확인할 점", ""]
        L += [f"{n}. {s}" for n, s in enumerate(rep["7_checklist"]["lines"], 1)]
    L += ["", "## ⑧ 한계", ""]
    L += [f"- {n}" for n in rep["8_limits"]["notes"]]
    L.append("")
    L.append(rep["8_limits"]["no_advice"])
    return "\n".join(L)


def check_banned(text: str) -> list[str]:
    """금지 문장 검사. 걸린 표현을 돌려준다(빈 목록이면 통과)."""
    return sorted({m.group(0) for m in BANNED_RE.finditer(text)})


def render(rcept_no: str, **kw) -> str:
    """리포트 마크다운. **금지 문장이 섞이면 내보내지 않는다**(철칙 4)."""
    md = to_markdown(report_json(rcept_no, **kw))
    bad = check_banned(md)
    if bad:
        raise ReportError(f"금지 표현이 들어갔습니다: {bad} — 템플릿을 고쳐야 합니다")
    return md


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(description="공시 리포트 (P0)")
    ap.add_argument("rcept_no", help="14자리 접수번호")
    ap.add_argument("--json", action="store_true", help="JSON으로")
    ap.add_argument("--no-peers", action="store_true", help="과거 반응 통계 없이")
    a = ap.parse_args(argv)
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    try:
        if a.json:
            print(json.dumps(report_json(a.rcept_no, with_peers=not a.no_peers),
                             ensure_ascii=False, indent=2))
        else:
            print(render(a.rcept_no, with_peers=not a.no_peers))
    except ReportError as e:
        print(f"리포트를 낼 수 없습니다: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
