"""200개 기업 실행 결과를 읽어 보고서(결과보고서_200기업.md)와 '분리된 주가반응 데이터셋'을 자동으로 만든다.
숫자는 모두 결과 파일에서 읽는다(판정 문구는 사전 기준에 따라 기계적으로 붙인다).
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

O = Path(sys.argv[1])


def rd(n):
    p = O / n
    # 키는 문자열로 읽는다(stock_code 앞자리 0 보존 — 2026-11-23 수정)
    return pd.read_csv(p, dtype={"stock_code": str, "corp_code": str, "rcept_nos": str}) if p.exists() else pd.DataFrame()


def pct(v, sign=True):
    return "" if pd.isna(v) else (f"{v * 100:+.2f}" if sign else f"{v * 100:.2f}")


s, v1, v2, v3, v4, v5 = (rd(x) for x in ["4_유형별_깨끗한효과.csv", "V1_주입시험.csv", "V2_가짜동반공시.csv",
                                         "V3_무작위가짜.csv", "V4_겹침단독분할.csv", "V5_더하기가정.csv"])
A, B = rd("추가분석/A_요약.csv"), rd("추가분석/B_요약.csv")
L = []
w = L.append
w("# 겹침 분리 결과 — 코스피 비금융 시총 상위 200개 기업 (자동 생성)\n")
w("**이 문서가 답하는 질문:** 팀 최종 공시 데이터셋(result.csv)으로 겹친 공시의 주가 반응을 분리하면 유형별 깨끗한 효과는 얼마이고, 그 분리는 믿을 만한가?\n")
w("- 자동 생성 문서다. 방법은 `scripts/겹침분리_v2.py` 맨 위 설명, 규칙은 `사전고정_규칙_200기업.md`를 본다")
w("- 개인 탐색 결과이고 팀 사전등록(ADR)이 아니다. 단위: CAR(0,+1), %p, 시장조정모형\n")
if s.empty:
    w("**분리 단계 결과가 없다 — `자동실행_로그.txt`와 `단계로그_3_분리_검증.txt`를 확인할 것.**")
    (O / "결과보고서_200기업.md").write_text("\n".join(L), encoding="utf-8")
    sys.exit(0)

a = s[s["역할"].eq("분석")]
r = a[a["보고방식"].eq("보고")].copy()
rec = v1.set_index("주입 셀")["회수율"] if len(v1) else pd.Series(dtype=float)
z = v4.set_index("셀")["z(분리−단독)"] if len(v4) else pd.Series(dtype=float)
r["V1 통과"] = r["셀코드"].map(rec).between(0.9, 1.1)
r["V4 통과"] = r["셀코드"].map(z).abs() < 2
r["50건+"] = r["사건수"] >= 50
r["분리 신뢰"] = r["V1 통과"] & r["V4 통과"] & r["50건+"]
r["보고 단계"] = np.select(
    [r["분리 신뢰"], r["V1 통과"] & r["V4 통과"], ~(r["V1 통과"] & r["V4 통과"])],
    ["① 개별 보고(신뢰 높음: 50건+·검증 통과)", "② 개별 보고(참고: 30~49건·검증 통과)", "③ 보류(검증 미통과)"], "")
q = r["③경험적q(BH)"]
r["유의성"] = np.where(q < 0.05, "유의", np.where(q < 0.10, "경계", "유의하지 않음"))

w("## 1. 요약")
w("| 항목 | 값 |\n|---|---|")
w(f"| 데이터에 나온 분석 유형 | {len(a)} |")
w(f"| 보고 대상(사건 30건 이상) | {len(r)} |")
w(f"| 분리 검증 V1·V4 둘 다 통과 | {int((r['V1 통과'] & r['V4 통과']).sum())} |")
w(f"| **그중 사건 50건 이상 = 분리 신뢰 높음** | **{int(r['분리 신뢰'].sum())}** |")
w(f"| 유의(경험적 q<0.05) / 경계(q<0.10) | {int((r['유의성'] == '유의').sum())} / {int((r['유의성'] == '경계').sum())} |")
sg = r[r["부호 일치"].isin(["일치", "반대"])]
w(f"| 예상 부호 일치 | {int((sg['부호 일치'] == '일치').sum())}/{len(sg)} |\n")

w("## 2. 검증 (합격 기준은 사전 고정)")
w("| 검증 | 결과 | 기준 | 판정 |\n|---|---|---|---|")
if len(v1):
    pr = v1["회수율"].between(0.9, 1.1)
    ct = v1["다른 셀 회귀 변화 최대|Δ|"] < v1["다른 셀 단순평균 변화 최대|Δ|"]
    w(f"| V1 주입 — 회수율 | 중앙값 {v1['회수율'].median():.3f}, {int(pr.sum())}/{len(v1)} 셀이 0.9~1.1 | 0.9~1.1 | {'통과' if pr.mean() >= .8 else '미달'} |")
    w(f"| V1 주입 — 교차오염 | {int(ct.sum())}/{len(v1)} 셀에서 회귀 < 단순평균 | 회귀 < 단순 | {'통과' if ct.mean() >= .8 else '미달'} |")
if len(v2):
    fp = (v2["t"].abs() > 1.96).mean()
    rg, nv = v2["회귀효과"].abs().mean(), v2["단순평균"].abs().mean()
    w(f"| V2 가짜 동반 — 거짓 양성 | {fp:.1%} | ≤10% | {'통과' if fp <= .10 else '불합격'} |")
    w(f"| V2 가짜 동반 — 크기 | 평균 \\|회귀\\| {rg * 100:.2f} vs \\|단순\\| {nv * 100:.2f} | 회귀 < 단순 | {'통과' if rg < nv else '불합격'} |")
if len(v3):
    fp3 = (v3["t"].abs() > 1.96).mean()
    w(f"| V3 무작위 가짜({len(v3)}개) | 거짓 양성 {fp3:.1%}, t 표준편차 {v3['t'].std():.2f}, 경험적 95% 임계 \\|t\\| {v3['t'].abs().quantile(.95):.2f} | ≤10% | {'통과' if fp3 <= .10 else '불합격'} |")
if len(v4):
    k = (v4["z(분리−단독)"].abs() < 2)
    w(f"| V4 겹침=단독 | {int(k.sum())}/{len(v4)} 셀 \\|z\\|<2 | 80% 이상 | {'통과' if k.mean() >= .8 else '불합격'} |")
if len(v5):
    w(f"| V5 더하기 가정 | {len(v5)}개 조합 중 p<0.05 {int((v5['p'] < .05).sum())}개 | 보고 항목 | — |")
if len(A):
    w("| 추가 A 거짓 양성(n별) | " + ", ".join(f"n={int(x['n'])}: {x['거짓양성률']:.0%}" for x in A.to_dict("records")) + " | ≤10% | 유의성 판단 최소 건수 참고 |")
if len(B):
    w("| 추가 B 민감도 | " + ", ".join(f"{x['변형']}: 상관 {x['상관']:.3f}, 2SE 초과 {int(x['차이>2SE 셀'])}" for x in B.to_dict("records")) + " | 강건 | — |")
w("")
w("## 3. 유형별 결과 (보고 대상, 사건 많은 순)")
w("| 셀 | 유형 | 예상 | 사건 | 깨끗한 사건 | ①단순 | ②단독 평균 | **③회귀 분리** | SE | 경험적 q | 유의성 | 보고 단계 |")
w("|---|---|---|---|---|---|---|---|---|---|---|---|")
for x in r.sort_values("사건수", ascending=False).to_dict("records"):
    qq = "" if pd.isna(x["③경험적q(BH)"]) else f"{x['③경험적q(BH)']:.3f}"
    w(f"| {x['셀코드']} | {x['유형명']} | {x['예상부호']} | {x['사건수']} | {x['깨끗한사건수']} | {pct(x['①단순평균'])} | "
      f"{pct(x['②깨끗한표본평균'])} | **{pct(x['③효과'])}** | {pct(x['③SE'], False)} | {qq} | {x['유의성']} | {x['보고 단계'][:1]} |")
w("\n- ①단순 = 겹침 포함 평균 · ②단독 평균 = 겹침 없는 사건만 · ③회귀 분리 = 겹친 다른 공시의 몫을 걷어낸 효과")
w("- 분리 신뢰 = V1 회수율 0.9~1.1 + V4 |z|<2 + 사건 50건 이상. **'유의하지 않음'은 분리 실패가 아니다** — 깨끗하게 재 보니 0과 구분되지 않는다는 뜻")
w(f"- 사건 30건 미만이라 보고하지 않은 분석 유형 {int(a['보고방식'].isin(['사례', '목록만']).sum())}개 — 숫자는 `4_유형별_깨끗한효과.csv`에 있다\n")
w("## 3-1. 표본 부족 유형(사건 30건 미만) — 경험적 베이즈 축소추정만 참고")
w("같은 대분류·같은 예상부호 셀들의 평균 쪽으로 당긴 값이다. 개별 결론에는 쓰지 않는다.\n")
w("| 셀 | 유형 | 예상 | 사건 | ③회귀 | 축소추정 |\n|---|---|---|---|---|---|")
sm = a[a["보고방식"].isin(["사례", "목록만"]) & ~a["셀코드"].str.endswith("_?")].sort_values("사건수", ascending=False)
for x in sm.to_dict("records"):
    w(f"| {x['셀코드']} | {x['유형명']} | {x['예상부호']} | {x['사건수']} | {pct(x['③효과'])} | {pct(x['축소추정'])} |")
w("")
w("단계별 개수: " + ", ".join(f"{k} {v}개" for k, v in r["보고 단계"].value_counts().sort_index().items()) + f", 표본 부족 {len(sm)}개\n")
if len(B) and (O / "추가분석" / "B_민감도.csv").exists():
    BB = pd.read_csv(O / "추가분석" / "B_민감도.csv")
    cols = [c for c in BB.columns if c in ("대형 1~50위만", "중소형 51~200위만", "변동성 가중(WLS)", "2026 제외", "기업별 기준선(생존편향 대응)")]
    if cols:
        w("## 3-2. 변동성·규모·생존편향 대응 — 핵심 셀 비교(%p)")
        w("| 셀 | 기본 | " + " | ".join(cols) + " |\n|---|---|" + "---|" * len(cols))
        keep = r.loc[r["분리 신뢰"], "셀코드"]
        for x in BB[BB["셀코드"].isin(keep)].to_dict("records"):
            w(f"| {x['셀코드']} | {pct(x['기본'])} | " + " | ".join(pct(x[c]) for c in cols) + " |")
        w("")
w("## 4. 분리된 주가반응 데이터셋")
w("- `분리된_주가반응_사건별.csv` — 공시(종목×일×셀)마다 관측 CAR과 겹침 몫을 뺀 깨끗한 CAR")
w("- `분리된_주가반응_유형별.csv` — 유형별 ①②③ 효과·SE·q·검증 통과 여부\n")
w("## 5. 남은 문제(자동 점검)")
dr = rd("방향판정.csv")
if len(dr):
    w(f"- 본문 원문 미수집 {int((dr['근거'] == '원문 미수집').sum())}건 / {len(dr)}건 (방향 미정으로 남음)")
w(f"- 방향 미정 셀 {int(a['셀코드'].str.endswith('_?').sum())}개")
w("- 방향 판정 100건 이중 검수, 예상 부호 검토(기열·혁진), 팀 사전등록(경모·병익)은 남아 있다")
w("- 공시 외 뉴스·장기 창(0,+20)은 다루지 않는다")
(O / "결과보고서_200기업.md").write_text("\n".join(L), encoding="utf-8")
ev = rd("5_사건별_깨끗한CAR.csv")
if len(ev):
    ev.to_csv(O / "분리된_주가반응_사건별.csv", index=False, encoding="utf-8-sig")
r.to_csv(O / "분리된_주가반응_유형별.csv", index=False, encoding="utf-8-sig")
print("보고서 작성 완료")
