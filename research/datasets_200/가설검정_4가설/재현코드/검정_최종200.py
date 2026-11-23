"""
최종200 4가설 검정 — 교체된 200개 기업·최종 공시 목록(공시유형_주가반응분리_최종200)으로 가설 1~4를 다시 검정한다

이 스크립트가 답하는 질문
  - 찐최종 공시 목록에서도 "공시마다 반응 크기·방향·지속시간이 다르다", "같은 유형이라도 재무상태에 따라 다르다"가 성립하나?

방법: 직전 판(가설검정_최종_4가설)과 똑같다. 주제 1·2·3·최종 4가설 코드의 함수를 그대로 불러 쓰고,
      데이터 경로만 새 폴더(공시유형_주가반응분리_최종200)로 바꾼다. 규칙: 00_사전고정_최종200.md
      불러 쓰는 코드는 이 폴더 재현코드/에 사본으로 둔다(직전 판과 같은 파일).
"""
from __future__ import annotations

import argparse
import importlib.util
import json
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
DATASETS = HERE.parents[1]
SEPARATION = DATASETS / "공시유형_주가반응분리"
PANEL = DATASETS / "기업_주가패널"
LOG = []


def log(*a):
    s = " ".join(str(x) for x in a)
    print(s, flush=True)
    LOG.append(s)


def _imp(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def main(ratios: Path, OUT: Path):
    (OUT / "재무").mkdir(parents=True, exist_ok=True)
    v1 = _imp("v1", HERE / "검정_주제1.py")
    t2 = _imp("t2", HERE / "검정_주제2.py")
    t3 = _imp("t3", HERE / "검정_주제3.py")
    f4 = _imp("f4", HERE / "검정_4가설.py")
    v1.SEP, v1.TYPES, v1.PANEL = SEPARATION, SEPARATION / "유형분류", PANEL
    t3.RATIO, t3.PANEL, t3.LIST = ratios, PANEL, SEPARATION / "공시목록_200.csv"
    v1.OUT = OUT
    # 모듈이 별도로 불러온 주제1 모듈도 같은 입력을 사용한다.
    for module in (t2, f4):
        module.OUT = OUT
        module.v1 = v1
        if hasattr(module, "v2"):
            module.v2.v1 = v1

    # 1) 사건 + 겹침 판정 (주제 1 코드)
    D = v1.load(index_path=PANEL / "indices.csv")
    ev = v1.build_events(D)
    ev.to_csv(OUT / "사건_전체.csv", index=False, encoding="utf-8-sig")
    inper = ev["event_date"].between(v1.START, v1.END)
    log(f"[사건] 분석기간 {inper.sum():,} · 겹침 없음 {(inper & ev['clean']).sum():,} · 어떤 공시도 없음 {(inper & ev['clean_any']).sum():,}")

    # 2) 시간 경로 (주제 2 코드)
    base = ev[inper & ev["clean"]].dropna(subset=["sigma"])
    P, _ = t2.measure(D, base)
    P.to_csv(OUT / "사건별_시간경로.csv", index=False, encoding="utf-8-sig")

    # 3) 재무 (주제 3 코드 — 경로만 바꿔 main 그대로 실행)
    t3.T1, t3.T2 = OUT / "사건_전체.csv", OUT / "사건별_시간경로.csv"
    t3.OUT = OUT / "재무"
    t3.LOG.clear()
    t3.main()
    R3 = json.load(open(OUT / "재무" / "주결과.json", encoding="utf-8"))

    # 4) 가설 1~3 (최종 4가설 코드의 함수)
    e1 = ev[inper & ev["clean"]].dropna(subset=["SCAR"]).copy()
    e2 = P[["stock_code", "t", "cell", "xv_0_1", "scar_2_20", "scar_2_60", "xv_2_5", "xv_6_10"]]
    E = e1.merge(e2, on=["stock_code", "t", "cell"], how="left")
    E["XV"] = E["xv_0_1"]; E["ABSCAR"] = E["CAR"].abs() * 100; E["UP"] = (E["CAR"] > 0).astype(float)
    E["CARp"] = E["CAR"] * 100; E["DRIFT"] = E["scar_2_20"]; E["DRIFT60"] = E["scar_2_60"]
    E["XV210"] = E["xv_2_5"] * 4 / 9 + E["xv_6_10"] * 5 / 9
    E["SETTLE"] = f4.settle_days(D, E)
    E.to_csv(OUT / "사건_4가설.csv", index=False, encoding="utf-8-sig")
    allper = ev[inper]
    full = allper["cell"].value_counts(); cl = E["cell"].value_counts()
    short = pd.DataFrame({"전체사건": full, "겹침없음": cl}).fillna(0).astype(int)
    short = short[(short["전체사건"] >= f4.MIN_N) & (short["겹침없음"] < f4.MIN_N)].sort_values("전체사건", ascending=False)
    short["이름"] = short.index.map(D["name"])
    short.to_csv(OUT / "표본부족_빠진유형.csv", encoding="utf-8-sig")
    log(f"[유형] 분석기간 등장 {full.size} · 전체 30건+ {(full >= 30).sum()} · 겹침없음 30건+ {(cl >= 30).sum()} · 겹침 때문에 부족해진 {len(short)}")

    R = {}
    R["가설1"], H1 = f4.compare_types(E, "XV")
    R["가설1_보조_|CAR|"], _ = f4.compare_types(E, "ABSCAR")
    R["가설2"], H2 = f4.compare_types(E, "UP", binary=True)
    R["가설2_보조_평균CAR"], H2b = f4.compare_types(E, "CARp")
    R["가설3"], H3 = f4.compare_types(E, "DRIFT", two_way_main=True)
    R["가설3_보조_+2~+60"], _ = f4.compare_types(E, "DRIFT60", two_way_main=True)
    R["가설3_보조_정상복귀일"], H3s = f4.compare_types(E, "SETTLE")
    R["가설3_보조_+2~+10변동성"], _ = f4.compare_types(E, "XV210")
    s = E["SETTLE"].dropna()
    R["정상복귀일_분포"] = {"사건": int(len(s)), "중앙값": float(s.median()), "2일비율": float((s == 2).mean()),
                       "5일이내": float((s <= 5).mean()), "20일이내": float((s <= 20).mean())}
    R["가설4"] = {h: {k: R3[h][k] for k in ("사건", "계수", "t", "p", "이중군집_p", "부트_95CI", "순열_p", "Holm_p") if k in R3[h]}
                for h in ("H13", "H14", "H15", "H16")}
    R["가설4"]["Holm_최소"] = float(min(R3["Holm"].values()))

    prim = {"가설1": R["가설1"]["p"], "가설2": R["가설2"]["p"], "가설3": R["가설3"]["p"], "가설4": R["가설4"]["Holm_최소"]}
    adj = f4.holm(prim)
    ver = {}
    for h in ("가설1", "가설2", "가설3"):
        x = R[h]; ok = adj[h] < 0.05; oth = [x["이중군집_p"], x["순열_p"]]
        ver[h] = {"Holm_p": adj[h], "판정": ("성립 · 가정 강건" if all(p < 0.05 for p in oth) else "성립 · 방법 의존") if ok
                  else ("불성립 · 모든 방법에서 같음" if not any(p < 0.05 for p in oth) else "불성립 · 방법 의존")}
    h4 = [R3[h] for h in ("H13", "H14", "H15", "H16")]
    any_other = any(min(x.get("이중군집_p", 1), x.get("부트_p", 1), x.get("순열_p", 1)) < 0.05 for x in h4)
    ver["가설4"] = {"Holm_p": adj["가설4"], "판정": "성립" if adj["가설4"] < 0.05 else
                  ("불성립 · 방법 의존" if any_other else "불성립 · 모든 방법에서 같음")}
    R["Holm"], R["판정"] = adj, ver

    rob = []
    variants = [("기본", E), ("재현 51~200", E[E["rank_200"] > 50]), ("재현 1~50", E[E["rank_200"] <= 50]),
                ("2026 제외", E[E["event_date"] <= "2025-12-31"]), ("겹침=어떤 공시도 없음", E[E["clean_any"]])]
    W = E.copy()
    for c in ("XV", "DRIFT"):
        lo, hi = W[c].quantile([.01, .99]); W[c] = W[c].clip(lo, hi)
    variants.append(("1/99% 윈저화", W))
    for name, sub in variants:
        row = {"변형": name, "사건": len(sub)}
        for h, y, tw in (("가설1", "XV", False), ("가설2", "UP", False), ("가설3", "DRIFT", True)):
            r, _ = f4.compare_types(sub, y, two_way_main=tw, binary=(y == "UP"), rank=False)
            row[f"{h}_유형수"] = r["유형수"]; row[f"{h}_p"] = r.get("p", np.nan)
        rob.append(row)
    pd.DataFrame(rob).to_csv(OUT / "강건성.csv", index=False, encoding="utf-8-sig")
    loo = []
    for c in sorted(H3["cell"].unique()):
        r3, _ = f4.compare_types(E[E["cell"] != c], "DRIFT", two_way_main=True, rank=False)
        r2, _ = f4.compare_types(E[E["cell"] != c], "UP", binary=True, rank=False)
        loo.append({"뺀유형": c, "가설2_p": r2.get("p"), "가설3_p": r3.get("p")})
    pd.DataFrame(loo).to_csv(OUT / "사후_유형하나씩빼기.csv", index=False, encoding="utf-8-sig")

    f4.type_table(H1, "XV").to_csv(OUT / "가설1_유형별_크기.csv", index=False, encoding="utf-8-sig")
    f4.type_table(H1, "ABSCAR", describe_only=True).to_csv(OUT / "가설1_유형별_절대CAR.csv", index=False, encoding="utf-8-sig")
    f4.type_table(H2, "UP", null=0.5).to_csv(OUT / "가설2_유형별_상승비율.csv", index=False, encoding="utf-8-sig")
    f4.type_table(H2b, "CARp").to_csv(OUT / "가설2_유형별_평균CAR.csv", index=False, encoding="utf-8-sig")
    f4.type_table(H3, "DRIFT").to_csv(OUT / "가설3_유형별_드리프트.csv", index=False, encoding="utf-8-sig")
    f4.type_table(H3s, "SETTLE", describe_only=True).to_csv(OUT / "가설3_유형별_정상복귀일.csv", index=False, encoding="utf-8-sig")
    json.dump(R, open(OUT / "주결과.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1,
              default=lambda o: o.item() if isinstance(o, np.generic) else str(o))
    for k in ("가설1", "가설1_보조_|CAR|", "가설2", "가설2_보조_평균CAR", "가설3", "가설3_보조_+2~+60", "가설3_보조_정상복귀일", "가설3_보조_+2~+10변동성"):
        log(k, {a: (round(b, 5) if isinstance(b, float) else b) for a, b in R[k].items()})
    log("정상복귀일", R["정상복귀일_분포"]); log("가설4", R["가설4"]); log("판정", R["판정"])
    log(pd.DataFrame(rob).round(5).to_string(index=False))
    log(pd.DataFrame(loo).round(4).to_string(index=False))
    open(OUT / "실행로그.txt", "w", encoding="utf-8").write("\n".join(LOG))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="최종200 연구의 4가설을 재현합니다.")
    parser.add_argument("--ratios", required=True, type=Path, help="재무비율 엑셀 경로(v2: 200개기업_재무비율_위험점수_최종.xlsx)")
    parser.add_argument("--out", required=True, type=Path, help="결과를 저장할 새 폴더")
    args = parser.parse_args()
    if not args.ratios.is_file():
        parser.error("--ratios에 재무비율 엑셀을 지정해 주세요.")
    if args.out.exists() and (not args.out.is_dir() or any(args.out.iterdir())):
        parser.error("--out에 새 폴더나 빈 폴더를 지정해 주세요.")
    main(args.ratios, args.out)
