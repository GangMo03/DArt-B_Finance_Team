"""합성 재무 API 데이터로 risk_metrics.py 검증. 실행: python test_risk_metrics.py"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np, pandas as pd
from risk_metrics import build_metrics, as_of

def rows(corp, year, rc, rno, fs="CFS", **v):
    spec = {
        "revenue": ("CIS", "ifrs-full_Revenue", "수익(매출액)"),
        "op_income": ("CIS", "dart_OperatingIncomeLoss", "영업이익(손실)"),
        "net_income": ("CIS", "ifrs-full_ProfitLoss", "당기순이익(손실)"),
        "finance_costs": ("CIS", "ifrs-full_FinanceCosts", "금융원가"),
        "total_assets": ("BS", "ifrs-full_Assets", "자산총계"),
        "total_liabilities": ("BS", "ifrs-full_Liabilities", "부채총계"),
        "total_equity": ("BS", "ifrs-full_Equity", "자본총계"),
        "current_assets": ("BS", "ifrs-full_CurrentAssets", "유동자산"),
        "current_liabilities": ("BS", "ifrs-full_CurrentLiabilities", "유동부채"),
        "short_borrow": ("BS", "-표준계정코드 미사용-", "단기차입금"),
        "bonds": ("BS", "-표준계정코드 미사용-", "사채"),
        "ocf": ("CF", "ifrs-full_CashFlowsFromUsedInOperatingActivities", "영업활동현금흐름"),
        "interest_paid": ("CF", "ifrs-full_InterestPaidClassifiedAsOperatingActivities", "이자의 지급"),
    }
    out = []
    for k, val in v.items():
        sj, aid, nm = spec[k]
        if isinstance(val, tuple):
            cur, add = val
        else:
            cur, add = val, ""
        out.append(dict(corp_code=corp, bsns_year=str(year), reprt_code=rc, fs_div=fs, rcept_no=rno, sj_div=sj,
                        account_id=aid, account_nm=nm, thstrm_amount=f"{cur:,}", thstrm_add_amount=(f"{add:,}" if add != "" else "")))
    return out

F = []
# A사: 3년 연속 이자보상배율 < 1 → 2025년 한계기업
for y, op in [(2023, 50), (2024, 40), (2025, 30)]:
    F += rows("A", y, "11011", f"A{y}", revenue=1000, op_income=op, net_income=10, total_assets=2000, total_liabilities=1500,
              total_equity=500, current_assets=600, current_liabilities=800, short_borrow=300, bonds=200, ocf=80, interest_paid=-100)
# A사 2026 1분기: 손익은 3개월값(thstrm)과 누적(add)이 같음 / 반기는 누적이 다름
F += rows("A", 2026, "11012", "A2026H", revenue=(300, 550), op_income=(20, 35), total_assets=2100, total_liabilities=1600, total_equity=500,
          current_assets=600, current_liabilities=700, interest_paid=-60)
# B사: 자본잠식, 이자 정보 없음 → 금융원가로 근사, 연결 없이 별도만
F += rows("B", 2025, "11011", "B2025", fs="OFS", revenue=100, op_income=-5, net_income=-20, finance_costs=8, total_assets=50,
          total_liabilities=60, total_equity=-10, current_assets=10, current_liabilities=40)
fin = pd.DataFrame(F)
filings = pd.DataFrame([
    dict(corp_code="A", rcept_no="A2023", rcept_dt="20240315", report_nm="사업보고서 (2023.12)"),
    dict(corp_code="A", rcept_no="A2024", rcept_dt="20250317", report_nm="사업보고서 (2024.12)"),
    dict(corp_code="A", rcept_no="A2025X", rcept_dt="20260316", report_nm="사업보고서 (2025.12)"),           # API rcept_no와 다름 → 기간으로 찾기
    dict(corp_code="A", rcept_no="A2025C", rcept_dt="20260410", report_nm="[기재정정]사업보고서 (2025.12)"),
    dict(corp_code="A", rcept_no="A2026H", rcept_dt="20260814", report_nm="반기보고서 (2026.06)"),
    dict(corp_code="B", rcept_no="B2025", rcept_dt="20260320", report_nm="사업보고서 (2025.12)"),
])
m = build_metrics(fin, filings)
print(m[["corp_code","bsns_year","reprt_code","fs_div","debt_ratio","icr","interest_source","marginal","capital_impaired","available_from"]].to_string())
a25 = m[(m.corp_code=="A")&(m.bsns_year=="2025")].iloc[0]
assert abs(a25.debt_ratio - 3.0) < 1e-9 and abs(a25.icr - 0.3) < 1e-9 and a25.marginal and a25.interest_source == "이자의지급(CF)"
assert abs(a25.borrowing_dependence - 0.25) < 1e-9 and abs(a25.current_ratio - 0.75) < 1e-9
assert a25.available_from == pd.Timestamp("2026-03-16"), a25.available_from   # 정정 아닌 최초 공시일
assert not m[(m.corp_code=="A")&(m.bsns_year=="2024")].iloc[0].marginal          # 2년 연속은 아직 아님
h = m[(m.corp_code=="A")&(m.reprt_code=="11012")].iloc[0]
assert h.revenue == 550 and h.op_income == 35, (h.revenue, h.op_income)        # 누적값 사용
b = m[m.corp_code=="B"].iloc[0]
assert b.fs_div == "OFS" and b.capital_impaired and np.isnan(b.debt_ratio) and b.interest_source == "금융원가(근사)"
assert abs(b.liab_to_assets - 1.2) < 1e-9 and abs(b.icr - (-5/8)) < 1e-9

ev = pd.DataFrame([dict(rcept_no="e1", corp_code="A", event_date="2026-03-16"),   # 사업보고서 공시 당일 → 아직 2024년 지표
                   dict(rcept_no="e2", corp_code="A", event_date="2026-03-17"),   # 다음날 → 2025년 지표
                   dict(rcept_no="e3", corp_code="A", event_date="2026-09-01"),   # 반기 공시 후 → 2026 반기
                   dict(rcept_no="e4", corp_code="B", event_date="2026-01-05")])  # 아직 공시 전 → 지표 없음
r = as_of(ev, m).set_index("rcept_no")
print(r[["fin_year","fin_reprt","icr","marginal"]])
assert r.loc["e1","fin_year"] == "2024" and r.loc["e2","fin_year"] == "2025" and r.loc["e3","fin_reprt"] == "11012"
assert pd.isna(r.loc["e4","fin_year"])
print("ALL RISK METRIC TESTS PASSED")
