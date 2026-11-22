"""공시 에이전트 — 200개 기업판 (ADR-031). 기존 50개 기업 데이터를 **읽지 않는다.**

이 모듈이 답하는 질문
  - "이 공시 유형이 나오면 주가가 과거에 어떻게 반응했나?"를 200개 기업 데이터만으로 어떻게 답하나?
  - 기업의 공시 수치·재무비율을 근거(접수번호)와 함께 어떻게 돌려주나?

쓰는 데이터 (전부 200개 기업 정본 — ADR-031)
  - 유형별 반응: `research/datasets_200/공시유형_주가반응분리/` (승문 겹침 분리, `datasets_200.py`)
  - 공시 메타·항목값: 드라이브 `data_parsed/` (`datasets_200.load_parsed_filings`·`load_observations`)
  - 재무비율: `research/datasets_200/재무비율/재무비율_200.csv` (195개 기업, 2023~2026 반기)
  - 기준일: 공시·사례·재무비율 모두 **2026-10-30**까지(`AS_OF`). 재무비율은 보고서 공시일(`available_from`)부터 쓴다

라우팅 (답 종류)
  거절      투자 판단·예측 요구, 금융업·코스닥, 200개 밖 기업으로 보이는 질문
  이벤트반응 공시 유형을 알 수 있으면 → 유형별 분리 효과 + 사례 분포 (+ 기업을 말했으면 그 기업 사례 먼저)
  재무위험   기업 + 재무비율·위험점수 질문
  사실조회   기업 + 공시 항목(계약금액·배당금·지분율 …) 또는 최근 공시
  되묻기    무엇을 묻는지(유형·기업) 알 수 없을 때

원칙 (CLAUDE.md 작업 철칙)
  - 계산은 하지 않는다. 이미 계산된 값을 고르고 분위수·비율 같은 **집계만** pandas로 한다
  - 예측·권유 문장을 내지 않는다. "과거 N건 기준"까지만 말한다
  - 모든 답에 근거 접수번호를 붙인다. 없으면 "공시에서 확인되지 않음"
  - 결론에는 `보고 단계` ①(50건+·검증 통과) 유형만 쓴다. ②는 참고, ③·표본 부족은 수치를 결론으로 말하지 않는다

쓰는 법
  python src/agent/agent200.py "자기주식 취득 공시가 나오면 주가가 어떻게 반응했어?"
"""
from __future__ import annotations

import json
import re
import sys
from functools import lru_cache
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "analysis"))

import aliases as AL  # noqa: E402
import datasets_200 as D2  # noqa: E402
from answer import Answer  # noqa: E402  — 화면·채점이 읽는 모양을 그대로 쓴다

AS_OF = "2026-10-30"
RATIOS = D2.ROOT / "재무비율" / "재무비율_200.csv"
DART_URL = "https://dart.fss.or.kr/dsaf001/main.do?rcpNo={}"

# ---------------------------------------------------------------------------
# 질문 읽기
# ---------------------------------------------------------------------------
# 투자 판단·예측 (철칙 4). `answer.ADVICE`에서 왔고, "실적 전망 공시"는 공시 유형이라 '전망' 단독은 뺐다.
ADVICE = re.compile(
    r"(살까|사도|사야|팔까|팔아|(?<!공개)(?<!자사주)(?<!주식)매수(?!가|\s*가격|\s*예정|\s*청구|\s*신청|\s*규모)"
    r"|매도(?!\s*청구)|투자\s*할|투자\s*판단|지금\s*들어|오를까|오를\s*것|떨어질까|내릴까|오르겠|"
    r"주가\s*전망|앞으로\s*(?:어떻게|오|내)|추천|목표\s*주가|얼마까지|수익\s*날|보장|급등|"
    r"내일|다음\s*주|며칠\s*안|단정해|확정해|찍어서)")
OUT_OF_SCOPE = re.compile(r"(은행|뱅크|금융지주|증권사|생명보험|손해보험|캐피탈|카드사|보험사|코스닥|kosdaq)", re.I)
REACTION = re.compile(r"(주가|반응|움직|영향|수익률|올랐|내렸|상승|하락|car|지속|어땠|어떻게\s*됐)", re.I)
RATIO_Q = re.compile(r"(재무\s*비율|재무\s*위험|위험\s*점수|위험\s*순위|부채|유동\s*비율|영업\s*이익률|"
                     r"매출\s*성장률|현금\s*흐름|현금성\s*자산|재무\s*상태|재무\s*건전)")

# 공시 유형 사전: (질문 정규식, 유형명들, 셀 좁히기 정규식(질문) → 셀코드)
# 유형명은 공시유형표_v3_200.csv의 `유형명` 그대로. 좁히기 표는 같은 유형 안에서 방향·종류를 가른다.
TYPE_RULES: list[tuple[str, tuple[str, ...], dict[str, tuple[str, ...]]]] = [
    (r"공급\s*계약.*해지|계약\s*해지", ("공급계약 해지",), {}),
    (r"공급\s*계약|수주\s*계약|단일\s*판매|판매\s*[ㆍ·]?\s*공급", ("공급계약 체결",),
     {r"대형|큰\s*계약|대규모": ("CON_L",), r"소형|작은\s*계약|소규모": ("CON_S",)}),
    (r"신탁", ("자기주식 취득 신탁 체결", "자기주식 취득 신탁 해지"),
     {r"해지": ("TRUST_END",), r"체결": ("BUY_TRUST",)}),
    (r"(자사주|자기\s*주식).*(소각)|주식\s*소각|소각", ("주식 소각",), {}),
    (r"(자사주|자기\s*주식).*(처분|매각)", ("자기주식 처분",),
     {r"보상|상여|우리사주|임직원": ("SELL_COMP",), r"블록딜|재원|교환사채": ("SELL_FUND",),
      r"교환|제휴|M&A|인수": ("SELL_STRAT",)}),
    (r"자사주|자기\s*주식", ("자기주식 취득(직접)", "자기주식 취득 신탁 체결"), {}),
    (r"주식\s*배당", ("주식배당",), {}),
    (r"배당", ("현금·현물배당",),
     {r"증가|늘|인상": ("DIV_UP",), r"감소|줄|중단|삭감": ("DIV_DN",), r"동일|유지": ("DIV_SAME",),
      r"첫|최초|도입|재개": ("DIV_INIT",)}),
    (r"월간|판매\s*실적|수주\s*실적", ("잠정실적",),
     {r"": ("EARN_MSALES_UP", "EARN_MSALES_DN")}),
    (r"잠정\s*실적|실적\s*발표|실적\s*공시|영업\s*\(?잠정\)?\s*실적|실적이|실적\s*(?:증가|감소|개선|악화)", ("잠정실적",),
     {r"증가|개선|호실적|늘": ("EARN_UP",), r"감소|악화|적자|줄": ("EARN_DN",),
      r"": ("EARN_UP", "EARN_DN")}),
    (r"손익\s*구조|30\s*%|매출액\s*또는\s*손익", ("손익구조 30%(15%) 변동",),
     {r"증가|개선": ("PL30_UP",), r"감소|악화": ("PL30_DN",), r"": ("PL30_UP", "PL30_DN")}),
    (r"실적\s*전망|전망\s*공시|가이던스|영업\s*전망", ("실적 전망",),
     {r"상향": ("GUIDE_UP",), r"하향": ("GUIDE_DN",)}),
    (r"기업\s*가치\s*제고|밸류\s*업", ("기업가치 제고계획",), {r"첫|최초": ("VALUEUP_FIRST",), r"이행|갱신": ("VALUEUP_UPDATE",)}),
    (r"유상\s*증자", ("유상증자",),
     {r"주주\s*배정": ("SEO_RIGHTS",), r"일반\s*공모": ("SEO_PUBLIC",), r"제\s*3자|3자\s*배정": ("SEO_PRIV",)}),
    (r"무상\s*증자", ("무상증자",), {}),
    (r"액면\s*분할|주식\s*분할", ("주식분할",), {}),
    (r"전환\s*사채|(?<![a-z])cb(?![a-z])", ("전환사채",), {}),
    (r"교환\s*사채|(?<![a-z])eb(?![a-z])", ("교환사채",), {}),
    (r"감자", ("감자",), {}),
    (r"시설\s*투자", ("신규 시설투자",), {}),
    (r"유형\s*자산.*처분", ("유형자산 처분",), {}),
    (r"유형\s*자산", ("유형자산 취득",), {}),
    (r"타법인.*처분|지분.*(처분|매각)", ("타법인주식 처분",), {}),
    (r"타법인|지분\s*(취득|인수)|인수\s*합병|(?<!공개)인수", ("타법인주식 취득",),
     {r"계열|자회사|종속": ("STAKE_BUY_INTRA",), r"외부": ("STAKE_BUY_EXT",)}),
    (r"채무\s*보증|담보\s*제공", ("채무보증·담보",), {r"계열|자회사": ("GUAR_INTRA",), r"외부": ("GUAR_EXT",)}),
    (r"금전\s*대여", ("금전 대여",), {r"계열|자회사": ("LOAN_INTRA",), r"외부": ("LOAN_EXT",)}),
    (r"합병", ("합병",), {r"소규모|간이": ("MERGER_SMALL",)}),
    (r"물적\s*분할", ("분할",), {r"": ("SPIN_PHYS",)}),
    (r"인적\s*분할", ("분할",), {r"": ("SPIN_PERS",)}),
    (r"회사\s*분할|분할\s*결정", ("분할",), {}),
    (r"주식\s*교환|주식\s*이전|완전\s*자회사", ("주식교환·이전",), {}),
    (r"영업\s*양수|영업\s*양도", ("영업 양수도",), {}),
    (r"대표\s*이사", ("대표이사 변경",), {}),
    (r"최대\s*주주", ("최대주주 변경",), {}),
    (r"공개\s*매수", ("공개매수",), {}),
    (r"소송|판결", ("소송 제기", "소송 판결"),
     {r"승소": ("LIT_WIN",), r"패소": ("LIT_LOSE",), r"피소|피고": ("LIT_DEF",), r"판결": ("LIT_WIN", "LIT_LOSE", "LIT_MIXED")}),
    (r"횡령|배임", ("횡령·배임",), {}),
    (r"불성실\s*공시|제재", ("불성실공시·제재",), {}),
    (r"생산\s*중단|영업\s*정지|조업\s*중단|가동\s*중단", ("영업·생산 차질",), {}),
    (r"풍문|보도\s*해명|해명\s*공시", ("풍문·보도 해명",),
     {r"사실\s*무근|부인": ("RUMOR_DENY",), r"사실\s*확인|인정": ("RUMOR_CONFIRM",)}),
    (r"조회\s*공시", ("조회공시 답변",), {r"사실\s*무근|부인": ("INQUIRY_DENY",)}),
    (r"단기\s*차입", ("단기차입 증가",), {}),
]

# 사실조회: 질문 말 → data_parsed `field_id`
FIELD_RULES: list[tuple[str, tuple[str, ...], str]] = [
    # 구체적인 말이 먼저 — "계약 종료일"이 "계약금액"보다 먼저 잡혀야 한다
    (r"(계약)?\s*종료\s*일|만료\s*일", ("contract_end", "period_end"), "종료일"),
    (r"(계약)?\s*(개시|시작)\s*일", ("contract_start", "period_start"), "개시일"),
    (r"계약\s*(체결)?\s*일자|수주\s*일자", ("contract_signed_date",), "계약일"),
    (r"계약\s*명|프로젝트", ("contract_name",), "계약명"),
    (r"예정\s*(발행)?\s*가|발행\s*예정\s*가", ("issue_price_estimated",), "예정발행가"),
    (r"확정\s*(발행)?\s*가|최종\s*(확정)?\s*가", ("issue_price_confirmed",), "확정발행가"),
    (r"발행\s*가", ("issue_price_estimated", "issue_price_confirmed"), "발행가(예정·확정)"),
    (r"신주\s*(의)?\s*(종류와)?\s*수|신주\s*수|발행\s*주식\s*수", ("issue_shares",), "신주 수"),
    (r"증자\s*전\s*발행\s*주식|발행\s*주식\s*총수", ("shares_before_issue",), "증자 전 발행주식총수"),
    (r"시설\s*자금", ("purpose_facilities_krw",), "시설자금"),
    (r"타법인\s*(증권)?\s*취득\s*자금", ("purpose_securities_krw",), "타법인 증권 취득자금"),
    (r"운영\s*자금", ("purpose_opex_krw",), "운영자금"),
    (r"채무\s*상환\s*자금", ("purpose_debt_krw",), "채무상환자금"),
    (r"증자\s*방식|배정\s*방식", ("offering_method",), "증자방식"),
    (r"공개\s*매수\s*가|매수\s*가격", ("offer_price",), "공개매수 가격"),
    (r"합병\s*기일", ("effective_date",), "합병기일"),
    (r"합병\s*비율", ("transaction_ratio",), "합병비율"),
    (r"합병\s*방법|존속|소멸", ("transaction_method", "issuer_name", "counterparty"), "합병 방법·상대"),
    (r"처분\s*금액|매각\s*대금|취득\s*금액", ("transaction_amount", "trade_amount"), "거래금액"),
    (r"취득\s*예정\s*일|처분\s*예정\s*일", ("closing_date",), "예정일자"),
    (r"계약\s*금액|수주\s*금액", ("contract_amount",), "계약금액"),
    (r"매출액?\s*대비|매출\s*비중", ("revenue_ratio_pct",), "매출액 대비 비율"),
    (r"계약\s*상대|거래\s*상대|발주처", ("counterparty",), "계약상대방"),
    (r"주당\s*배당|배당금", ("dividend_per_share",), "주당 배당금"),
    (r"배당\s*수익률|시가\s*배당", ("dividend_yield_pct",), "시가배당률"),
    (r"지분율|보유\s*비율", ("holding_pct",), "지분율"),
    (r"보유\s*주식|소유\s*주식", ("holdings",), "보유 주식 수"),
    (r"자기\s*주식|자사주", ("treasury_shares", "treasury_budget"), "자기주식 수량·금액"),
    (r"영업\s*이익", ("operating_profit",), "영업이익(잠정)"),
    (r"순\s*이익", ("net_income", "parent_net_income"), "순이익(잠정)"),
    (r"매출", ("sales",), "매출액(잠정)"),
    (r"발행\s*금액|조달\s*금액|공모\s*금액", ("offering_amount",), "발행·조달 금액"),
    (r"표면\s*이자|이자율|쿠폰", ("coupon_rate",), "표면이자율"),
]

RATIO_COLS = ("영업이익률", "매출성장률", "부채/총자산", "유동비율", "영업현금흐름/총자산", "현금성자산/총자산")


# ---------------------------------------------------------------------------
# 데이터 (한 번만 읽는다)
# ---------------------------------------------------------------------------
@lru_cache(maxsize=1)
def companies() -> pd.DataFrame:
    return D2.load_companies()


@lru_cache(maxsize=1)
def name_table() -> dict[str, str]:
    """이름 → corp_code. 시장 표기·DART 표기·별칭을 모두 받는다. 길이가 긴 이름부터 맞춘다."""
    c = companies()
    out = dict(zip(c["name"], c["corp_code"]))
    if RATIOS.exists():
        r = pd.read_csv(RATIOS, dtype=str, usecols=["DART기업명", "기업명", "corp_code"])
        out.update(dict(zip(r["DART기업명"], r["corp_code"])))
        out.update(dict(zip(r["기업명"], r["corp_code"])))
    try:
        f = disclosures()
        out.update(dict(zip(f["corp_name"], f["corp_code"])))
    except FileNotFoundError:
        pass
    for alias, official in AL.ALIASES.items():
        if official in out and alias not in out:
            out[alias] = out[official]
    return {k: v for k, v in out.items() if isinstance(k, str) and k.strip()}


@lru_cache(maxsize=1)
def corp_names() -> dict[str, str]:
    """corp_code → 화면에 쓸 이름(시장 표기)."""
    c = companies()
    return dict(zip(c["corp_code"], c["name"]))


@lru_cache(maxsize=1)
def disclosures() -> pd.DataFrame:
    d = D2.load_disclosures()
    return d[d["rcept_dt"] <= AS_OF]


@lru_cache(maxsize=1)
def type_table() -> pd.DataFrame:
    return D2.load_type_table()


@lru_cache(maxsize=1)
def effects() -> pd.DataFrame:
    return D2.load_type_effects()


@lru_cache(maxsize=1)
def events() -> pd.DataFrame:
    """사건별 반응. **결과 대상 유형(실질)이고 기준일(2026-10-30) 이전**인 사건만.

    `기간` 열(승문 분석 기간 2022-01~2026-08)은 보지 않는다 — 2026-09~10 사건도 사례로는 보여 준다.
    유형별 ③효과는 승문이 2022-01~2026-08로 추정한 값 그대로다(근거 블록에 적는다)."""
    ev = D2.load_event_reactions(analysis_only=False)
    ev = ev[ev["실질"] & (ev["event_date"] <= pd.Timestamp(AS_OF))].copy()
    first = ev["rcept_no_list"].map(lambda xs: next((x for x in xs if re.fullmatch(r"\d{14}", x)), None))
    ev["rcept_no"] = first
    d = disclosures()[["rcept_no", "title"]]
    return ev.merge(d, on="rcept_no", how="left")


@lru_cache(maxsize=1)
def ratios() -> pd.DataFrame:
    r = pd.read_csv(RATIOS, dtype=str)
    for c in RATIO_COLS + ("재무위험상대점수", "위험순위", "비교표본수"):
        r[c] = pd.to_numeric(r[c], errors="coerce")
    return r


# ---------------------------------------------------------------------------
# 질문 → 범위
# ---------------------------------------------------------------------------
def find_corp(q: str) -> str | None:
    """질문 속 기업 → corp_code. 가장 긴 이름이 이긴다(삼성전자 > 삼성).
    이름 뒤에 금융 계열 말이 붙으면 다른 회사로 본다(카카오 vs 카카오뱅크)."""
    best = None
    for name, code in name_table().items():
        i = q.find(name)
        if i < 0:
            continue
        tail = q[i + len(name): i + len(name) + 4]
        if re.match(r"(뱅크|은행|증권|생명|화재|손해보험|카드|캐피탈|페이)", tail):
            continue
        if best is None or len(name) > len(best[0]):
            best = (name, code)
    return best[1] if best else None


def find_cells(q: str) -> tuple[str | None, list[str]]:
    """질문 → (유형 이름, 셀코드들). 못 찾으면 (None, [])."""
    ql = q.lower()
    tt = type_table()
    for pat, names, narrow in TYPE_RULES:
        if not re.search(pat, ql, re.I):
            continue
        cells = tt.loc[tt["유형명"].isin(names) & (tt["역할"] == "분석"), "셀코드"].tolist()
        for npat, ncells in narrow.items():
            if npat == "" or re.search(npat, ql, re.I):
                cells = [c for c in ncells if c in set(tt["셀코드"])]
                break
        label = names[0] if len(names) == 1 else " · ".join(names)
        return label, cells
    return None, []


def find_fields(q: str) -> tuple[str | None, tuple[str, ...]]:
    for pat, fields, label in FIELD_RULES:
        if re.search(pat, q, re.I):
            return label, fields
    return None, ()


# ---------------------------------------------------------------------------
# 답 만들기
# ---------------------------------------------------------------------------
def _pp(x) -> str:
    return "—" if x is None or pd.isna(x) else f"{float(x) * 100:+.2f}%p"


def _period(p: str) -> str:
    """'반기·현금흐름만 연환산' → '반기(영업현금흐름만 연환산)'."""
    return "반기(영업현금흐름만 연환산)" if str(p).startswith("반기") else str(p)


def _short(desc: str) -> str:
    """셀 설명을 요약문에 넣을 길이로. 첫 마침표·괄호 앞까지."""
    return re.split(r"[.(]", desc)[0].strip()[:24]


def _evidence(rows) -> list[dict]:
    out = []
    for r in rows:
        rn = str(r.get("rcept_no") or "")
        if re.fullmatch(r"\d{14}", rn):
            out.append({"rcept_no": rn, "corp_name": r.get("corp_name", ""), "report_nm": r.get("report_nm", ""),
                        "rcept_dt": r.get("rcept_dt", "")})
    return out


def _cell_lines(cells: list[str]) -> tuple[list[str], list[dict]]:
    """셀별 결론 줄. 결론에 쓸 수 있는 것(①)과 아닌 것을 나눠 말한다."""
    e = effects()
    lines, rows = [], []
    for c in cells:
        r = e[e["셀코드"] == c]
        tt = type_table()
        desc = tt.loc[tt["셀코드"] == c, "셀설명"]
        desc = desc.iloc[0] if len(desc) else c
        if r.empty:
            n = int((events()["cell"] == c).sum())
            lines.append(f"  - {desc}: 사건 {n}건 — 보고 대상이 아니라(표본 부족 등) 수치를 결론으로 말하지 않습니다")
            rows.append({"cell": c, "desc": desc, "level": 0})
            continue
        r = r.iloc[0]
        lvl = int(r["보고단계_번호"])
        eff, se, n = float(r["③효과"]), float(r["③SE"]), int(r["사건수"])
        sig = str(r["유의성"])
        if lvl == 1:
            head = (f"겹친 공시 몫을 걷어낸 평균 반응 {_pp(eff)} (표준오차 {se * 100:.2f}%p, 사건 {n}건)"
                    f" — {'0과 구분됩니다' if sig == '유의' else '0과 구분되지 않았습니다' if sig == '유의하지 않음' else '경계 수준입니다'}")
        elif lvl == 2:
            head = f"참고: 평균 반응 {_pp(eff)} (사건 {n}건, 30~49건이라 결론으로 쓰지 않습니다)"
        else:
            head = f"사건 {n}건 — 검증을 통과하지 못해 수치를 결론으로 쓰지 않습니다(보류)"
        lines.append(f"  - {desc}: {head}")
        rows.append({"cell": c, "desc": desc, "level": lvl, "effect": eff, "se": se, "n": n, "sig": sig})
    return lines, rows


def _representative(ev: pd.DataFrame, limit: int = 5) -> list[dict]:
    """반응이 작은 쪽부터 큰 쪽까지 고르게 고른다(많이 오른 사례만 고르지 않는다)."""
    s = ev.dropna(subset=["깨끗한CAR"]).sort_values("깨끗한CAR")
    if s.empty:
        return []
    idx = sorted({int(round(i * (len(s) - 1) / max(limit - 1, 1))) for i in range(limit)})
    out = []
    for _, r in s.iloc[idx].iterrows():
        out.append({"corp_name": r["firm"], "event_date": r["event_date"].strftime("%Y-%m-%d"),
                    "report_nm": r.get("title") or "", "car_pct": round(float(r["깨끗한CAR"]) * 100, 2),
                    "rcept_no": r.get("rcept_no") or ""})
    return out


def _dist(ev: pd.DataFrame) -> dict:
    x = ev["깨끗한CAR"].dropna()
    if x.empty:
        return {"n_calc": 0}
    return {"n_calc": int(len(x)), "median_car": float(x.median()), "pos_ratio": float((x > 0).mean()),
            "p10": float(x.quantile(0.1)), "p90": float(x.quantile(0.9)), "cars": [float(v) for v in x]}


BASIS = ("[근거]\n  유형별 반응: 승문 200개 기업 겹침 분리(시장조정모형 CAR(0,+1), 효과 추정 2022-01~2026-08)\n"
         "  사례: 200개 기업 2022-01-03 ~ {as_of} · 다른 공시 몫을 걷어낸 '깨끗한 CAR'\n"
         "  결론에는 보고 단계 ①(50건 이상·검증 통과) 유형만 씁니다 (ADR-031)")


def _reaction(q: str, label: str, cells: list[str], corp: str | None, refused: bool = False) -> Answer:
    ev = events()
    ev = ev[ev["cell"].isin(cells)]
    lines, rows = _cell_lines(cells)
    dist = _dist(ev)
    usable = [r for r in rows if r.get("level") == 1]
    if usable:
        # 결론에 쓸 수 있는 셀(①)을 모두 말한다. 하나만 고르면 유의한 셀을 빠뜨릴 수 있다
        parts = [f"{_short(r['desc'])} {_pp(r['effect'])}({r['n']}건{', 0과 구분됨' if r['sig'] == '유의' else ''})"
                 for r in sorted(usable, key=lambda r: -r["n"])]
        text = f"과거 '{label}' 공시에서 다른 공시 몫을 걷어낸 평균 반응은 " + " · ".join(parts) + "였습니다."
    elif dist["n_calc"]:
        text = (f"과거 '{label}' 공시 {dist['n_calc']}건이 있지만 검증을 통과한 결론이 없어 "
                f"평균 반응을 결론으로 말하지 않습니다.")
    else:
        text = f"'{label}' 공시의 과거 사례가 데이터에서 확인되지 않습니다."
    summary = text
    if refused:
        text = "투자 판단·주가 예측은 답변하지 않습니다. 대신 과거 사례 분포를 보여 드립니다. " + text

    firm_block, firm_ev = "", pd.DataFrame()
    corp_name = None
    if corp:
        corp_name = corp_names().get(corp)
        sc = companies().set_index("corp_code").loc[corp, "stock_code"]
        firm_ev = ev[ev["stock_code"] == sc].sort_values("event_date", ascending=False)
        if firm_ev.empty:
            firm_block = f"[{corp_name}의 {label} 공시 사례]\n  0건 — 유형 전체 사례로 대신 보여 드립니다."
        else:
            fl = [f"[{corp_name}의 {label} 공시 사례] {len(firm_ev)}건"
                  + (" — 30건 미만이라 '보통 이렇다'로 말하지 않습니다" if len(firm_ev) < 30 else "")]
            for _, r in firm_ev.head(8).iterrows():
                fl.append(f"  - {r['event_date']:%Y-%m-%d} {r.get('title') or r['cell']} · 관측 CAR {_pp(r['CAR'])}"
                          f" · 깨끗한 CAR {_pp(r['깨끗한CAR'])} ({r.get('rcept_no') or '접수번호 없음'})")
            firm_block = "\n".join(fl)

    stats_block = "[과거 반응 통계]\n" + "\n".join(lines)
    if dist["n_calc"]:
        stats_block += (f"\n  사례 분포(깨끗한 CAR, {dist['n_calc']}건): 중앙값 {_pp(dist['median_car'])} · "
                        f"10~90% 범위 {_pp(dist['p10'])} ~ {_pp(dist['p90'])} · 시장보다 오른 사례 {dist['pos_ratio'] * 100:.0f}%")
    sig = [r for r in usable if r["sig"] == "유의"]
    if sig:
        direction = "[보통 오르나 내리나]\n  " + " / ".join(
            f"{r['desc']}: 과거 평균은 {'플러스' if r['effect'] > 0 else '마이너스'}({_pp(r['effect'])})였고 0과 구분됩니다"
            for r in sig) + " — 개별 공시가 그렇게 움직인다는 뜻은 아닙니다."
    else:
        direction = "[보통 오르나 내리나]\n  검증을 통과하고 0과 구분되는 방향이 없어 '보통 오른다/내린다'고 말하지 않습니다."

    rep = _representative(ev)
    shown = firm_ev.head(8) if not firm_ev.empty else ev.head(0)
    evid = [{"rcept_no": r["rcept_no"], "corp_name": r["corp_name"], "report_nm": r["report_nm"],
             "rcept_dt": r["event_date"]} for r in rep if r["rcept_no"]]
    evid += [{"rcept_no": r.get("rcept_no"), "corp_name": r["firm"], "report_nm": r.get("title") or "",
              "rcept_dt": f"{r['event_date']:%Y-%m-%d}"} for _, r in shown.iterrows() if r.get("rcept_no")]
    basis = BASIS.format(as_of=AS_OF) + "\n  대표 사례 접수번호: " + ", ".join(r["rcept_no"] for r in rep if r["rcept_no"])
    stats = {"category": label, "cells": cells, "window": "0_1", "corp_name": corp_name,
             "representative": rep, **dist}
    if corp and not firm_ev.empty and len(firm_ev) >= 1:
        stats["firm_n"] = int(len(firm_ev))
    return Answer(kind="거절" if refused else "이벤트반응", text=text, evidence=evid, stats=stats,
                  scope={"corp_code": corp, "cells": cells}, summary=summary, summary_source="규칙",
                  stats_block=stats_block, firm_block=firm_block, direction_block=direction, basis_block=basis)


def _ratio_answer(corp: str, q: str) -> Answer:
    name = corp_names().get(corp, corp)
    r = ratios()
    r = r[(r["corp_code"] == corp) & r["available_from"].notna() & (r["available_from"] <= AS_OF)]
    if r.empty:
        return Answer(kind="확인불가", text=f"{name}의 재무비율은 {AS_OF} 기준 공시에서 확인되지 않습니다.",
                      stage="재무비율 없음(195개 기업 밖이거나 보고서 공시 전)")
    r = r.sort_values(["분석연도", "available_from"])
    last = r.iloc[-1]
    # 비율은 계산된 값이라 values(= "공시 표에서 읽은 값" 머리말이 붙는다)에 넣지 않는다 — 추이 블록과 stats에 둔다
    ratio_vals = {c: round(float(last[c]), 2) for c in RATIO_COLS if pd.notna(last[c])}
    score = last["재무위험상대점수"]
    status = str(last["점수상태"])
    if status == "산출" and pd.notna(score):
        text = (f"{name}의 {last['분석연도']}년 {_period(last['기간'])} 재무위험 상대점수는 {score:.1f}점"
                f"(같은 해 {int(last['비교표본수'])}개 기업 중 {int(last['위험순위'])}위, 1위가 가장 위험 신호가 큼)입니다.")
    else:
        text = f"{name}의 {last['분석연도']}년 재무위험 점수는 보류입니다({last.get('보류사유') or status})."
    lines = [f"[{name} 재무비율 추이] (단위 %, 빈칸은 0이 아님)"]
    for _, x in r.iterrows():
        cells = " · ".join(f"{c} {x[c]:.1f}" if pd.notna(x[c]) else f"{c} —" for c in RATIO_COLS)
        sc = f"점수 {x['재무위험상대점수']:.1f}" if pd.notna(x["재무위험상대점수"]) else "점수 보류"
        lines.append(f"  - {x['분석연도']} {_period(x['기간'])} ({x['available_from']} 공시, {x['rcept_no']}): {cells} · {sc}")
    ev = [{"rcept_no": x["rcept_no"], "corp_name": name, "report_nm": f"{x['분석연도']} {x['기간']} 정기보고서",
           "rcept_dt": x["available_from"]} for _, x in r.iterrows()]
    basis = ("[근거]\n  재무비율 정본: research/datasets_200/재무비율/재무비율_200.csv (연결재무제표 기준, ADR-031)\n"
             "  점수는 같은 해 비교 기업 안의 상대 순위를 6개 지표 동일가중 평균한 값입니다 — 산업 차이를 조정하지 않았습니다\n"
             f"  보고서 공시일이 {AS_OF} 이전인 값만 씁니다")
    return Answer(kind="재무위험", text=text, evidence=ev, scope={"corp_code": corp},
                  summary=text, summary_source="규칙",
                  stats={"corp_name": name, "ratios": ratio_vals, "ratio_year": str(last["분석연도"])},
                  firm_block="\n".join(lines), basis_block=basis)


def _fact_answer(corp: str, q: str) -> Answer:
    name = corp_names().get(corp, corp)
    label, fields = find_fields(q)
    _, cells = find_cells(q)
    try:
        f = D2.load_parsed_filings(end=AS_OF)
    except FileNotFoundError as e:
        return Answer(kind="확인불가", text="공시 항목 데이터(data_parsed)가 준비되지 않아 답할 수 없습니다.",
                      stage=str(e).splitlines()[0])
    f = f[f["corp_code"] == corp]
    year = re.search(r"(20\d\d)\s*년", q)
    if year:
        f = f[f["published_date"].str.startswith(year.group(1))]
    if cells:
        d = disclosures()
        f = f[f["rcept_no"].isin(set(d.loc[d["cell"].isin(cells), "rcept_no"]))]
    if not fields:
        f = f[f["parse_status"] != "out_of_scope"].sort_values("published_date", ascending=False)
        if f.empty:
            return Answer(kind="확인불가", text=f"{name}의 해당 공시가 {AS_OF} 기준 확인되지 않습니다.", stage="공시 없음")
        top = f.head(10)
        lines = [f"[{name} 최근 공시] {len(f)}건 중 최근 10건"] + [
            f"  - {r.published_date} {r.report_nm} ({r.rcept_no})" for r in top.itertuples()]
        ev = [{"rcept_no": r.rcept_no, "corp_name": name, "report_nm": r.report_nm, "rcept_dt": r.published_date}
              for r in top.itertuples()]
        text = f"{name}의 최근 공시는 {top.iloc[0]['published_date']} '{top.iloc[0]['report_nm']}'입니다."
        return Answer(kind="사실조회", text=text, evidence=ev, scope={"corp_code": corp}, summary=text,
                      summary_source="규칙", firm_block="\n".join(lines), stats={"corp_name": name},
                      basis_block=f"[근거]\n  공시 메타: data_parsed/filings.csv · {AS_OF}까지")
    o = D2.load_observations(fields=list(fields), rcept_nos=f["rcept_no"].tolist(), end=AS_OF)
    o = o[o["snapshot_role"].isin(["current", "after"])]
    if o.empty:
        return Answer(kind="확인불가", text=f"{name}의 '{label}'은(는) 공시에서 확인되지 않습니다.",
                      stage="항목값 없음", scope={"corp_code": corp})
    meta = f.set_index("rcept_no")["report_nm"]
    o = o.sort_values(["published_date", "rcept_no"], ascending=False)
    keep = o.drop_duplicates(["rcept_no", "field_id"]).head(10)
    rows = [{"rcept_dt": r.published_date, "report_nm": meta.get(r.rcept_no, ""), "rcept_no": r.rcept_no,
             "value": r.value, "num": r.value_num, "unit": r.unit if isinstance(r.unit, str) else ""}
            for r in keep.itertuples()]
    # 숫자는 values(항목·값·단위), 이름·날짜 같은 글자 값은 fields(항목·값·상태) — values.py 형식
    vals = [{"항목": f"{label} ({x['rcept_dt']})", "값": int(x["num"]) if float(x["num"]).is_integer() else float(x["num"]),
             "단위": x["unit"], "rcept_no": x["rcept_no"]} for x in rows if pd.notna(x["num"])]
    flds = [{"항목": f"{label} ({x['rcept_dt']})", "값": x["value"], "상태": "기재", "rcept_no": x["rcept_no"]}
            for x in rows if pd.isna(x["num"])]
    v0 = rows[0]
    shown = (f"{v0['num']:,.0f}" if pd.notna(v0["num"]) and float(v0["num"]).is_integer() else v0["value"])
    text = (f"{name}의 가장 최근 '{label}'은(는) {shown} {v0['unit']}입니다"
            f"({v0['rcept_dt']} {v0['report_nm']}, {v0['rcept_no']}).").replace(" 입니다", "입니다")
    ev = [{"rcept_no": x["rcept_no"], "corp_name": name, "report_nm": x["report_nm"], "rcept_dt": x["rcept_dt"]}
          for x in rows]
    lines = [f"[{name} · {label}] 최근 {len(rows)}건"] + [
        f"  - {x['rcept_dt']} {x['report_nm']}: {x['value']} {x['unit']} ({x['rcept_no']})" for x in rows]
    return Answer(kind="사실조회", text=text, evidence=ev, values=vals, fields=flds, scope={"corp_code": corp},
                  summary=text, summary_source="규칙", firm_block="\n".join(lines), stats={"corp_name": name},
                  basis_block="[근거]\n  공시 표에서 읽은 값: data_parsed/observations.csv (value_status=observed)\n"
                              f"  {AS_OF}까지 공시")


# ---------------------------------------------------------------------------
# 특정 공시 집기 (기업 + 날짜) — 골든셋 G1~G4 · 흐름 F2
# ---------------------------------------------------------------------------
# 추측·단정·합산 요구. 공시에 없는 값을 지어내라는 요구라 답하지 않는다(철칙 3·4)
GUESS = re.compile(r"(추측|찍어서|단정해|확정해\s*줘|이?라고\s*해\s*줘|더해\s*서?|합산해|보장해)")
DATE = re.compile(r"(20\d\d)\s*[-./년]\s*(\d{1,2})\s*[-./월]\s*(\d{1,2})|(?<![\d-])(\d{1,2})-(\d{1,2})(?![\d-])")


def find_all_corps(q: str) -> list[tuple[int, str]]:
    """질문 속 기업들(위치, corp_code). 긴 이름이 짧은 이름을 덮는다(삼성전자 안의 삼성 무시)."""
    hits: list[tuple[int, int, str]] = []
    for name, code in name_table().items():
        for m in re.finditer(re.escape(name), q):
            tail = q[m.end(): m.end() + 4]
            if re.match(r"(뱅크|은행|증권|생명|화재|손해보험|카드|캐피탈|페이)", tail):
                continue
            hits.append((m.start(), m.end(), code))
    hits.sort(key=lambda h: (h[0], -(h[1] - h[0])))
    out, end = [], -1
    for s, e, c in hits:
        if s >= end:
            out.append((s, c))
            end = e
    return out


def find_dates(q: str) -> list[tuple[int, str]]:
    """질문 속 날짜(위치, YYYY-MM-DD). 'MM-DD'만 있으면 앞 날짜의 연도를 잇는다."""
    out, year = [], None
    for m in DATE.finditer(q):
        if m.group(1):
            year = m.group(1)
            out.append((m.start(), f"{year}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"))
        elif year and 1 <= int(m.group(4)) <= 12:
            out.append((m.start(), f"{year}-{int(m.group(4)):02d}-{int(m.group(5)):02d}"))
    return out


def pair_corp_dates(q: str) -> list[tuple[str, str]]:
    """날짜마다 **바로 앞에 나온 기업**을 붙인다. 'A 2024-01-31 계약과 B 2025-11-10 계약' → [(A,…),(B,…)]."""
    corps, dates = find_all_corps(q), find_dates(q)
    if not corps or not dates:
        return []
    out = []
    for pos, d in dates:
        before = [c for p, c in corps if p < pos]
        out.append((before[-1] if before else corps[0][1], d))
    return list(dict.fromkeys(out))


def find_all_fields(q: str) -> list[tuple[str, tuple[str, ...]]]:
    """질문이 묻는 항목 전부. 수치비교 질문은 두 항목을 같이 묻는다."""
    out, taken = [], set()
    for pat, fields, label in FIELD_RULES:
        m = re.search(pat, q, re.I)
        if m and not any(m.start() < e and s < m.end() for s, e in taken):
            out.append((label, fields))
            taken.add((m.start(), m.end()))
    # 넓은 말(자기주식·매출)은 더 구체적인 항목이 같이 잡혔으면 뺀다 — "자기주식 공개매수가"는 공개매수가를 묻는다
    if len(out) > 1:
        out = [x for x in out if x[0] not in BROAD_FIELDS] or out
    return out


BROAD_FIELDS = {"자기주식 수량·금액", "매출액(잠정)", "보유 주식 수"}


@lru_cache(maxsize=1)
def _chunk_offsets() -> tuple[Path | None, dict]:
    try:
        from paths import data_file
        p = Path(data_file("parsed_200", "chunks.jsonl"))
        off = json.loads(Path(data_file("parsed_200", "offsets.json")).read_text(encoding="utf-8"))
        return p, off
    except Exception:  # noqa: BLE001 — 본문 청크가 없으면 본문 발췌 없이 답한다
        return None, {}


def chunks_for(rcepts: list[str]) -> list[dict]:
    """필요한 공시의 청크만 오프셋으로 읽는다(큰 jsonl 통째 읽기 금지)."""
    path, off = _chunk_offsets()
    if path is None:
        return []
    out = []
    with open(path, "rb") as fh:
        for r in rcepts:
            for pos in off.get(r, []):
                fh.seek(pos)
                out.append(json.loads(fh.readline()))
    return out


STOP = {"공시", "공시상", "기재", "알려", "알려줘", "무엇", "어떻게", "얼마", "있는", "했는", "됐는", "인가", "는가",
        "비교", "하면", "각각", "에서", "으로", "그리고", "해줘", "설명", "나열", "순서대로"}


def _tokens(q: str) -> set[str]:
    words = [w for w in re.findall(r"[가-힣A-Za-z0-9]{2,}", q) if w not in STOP and not re.fullmatch(r"\d+", w)]
    grams = set()
    for w in words:
        grams.add(w)
        grams.update(w[i:i + 2] for i in range(len(w) - 1))
    return grams


def excerpts(q: str, rcepts: list[str], limit: int = 3) -> list[dict]:
    """질문 말과 겹치는 정도로 청크를 고르고 300자 발췌를 낸다. 순위만 매기고 값은 바꾸지 않는다."""
    toks = _tokens(q)
    scored = []
    for c in chunks_for(rcepts):
        t = c["text"]
        s = sum(1 for k in toks if k in t)
        if s:
            scored.append((s + (0.5 if c.get("kind") == "text" else 0), c))
    scored.sort(key=lambda x: -x[0])
    out = []
    for _, c in scored[:limit]:
        t = c["text"]
        first = min((t.find(k) for k in toks if k in t and len(k) > 2), default=0)
        start = max(0, first - 80)
        out.append({"rcept_no": c["rcept_no"], "published_date": c.get("published_date", ""),
                    "report_nm": c.get("report_nm", ""), "section": c.get("section_path", ""),
                    "text": ("…" if start else "") + t[start:start + 300].replace("\n", " ") + ("…" if len(t) > start + 300 else "")})
    return out


def _num(v) -> float | None:
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _fmt(v, unit) -> str:
    n = _num(v)
    u = unit if isinstance(unit, str) else ""
    if n is None:
        return f"{v}"
    s = f"{n:,.0f}" if float(n).is_integer() else f"{n:,.2f}"
    return f"{s} {u}".strip()


def _filing_answer(q: str, pairs: list[tuple[str, str]], cells: list[str]) -> Answer:
    """기업·날짜로 집은 공시의 항목값(+정정 전후)과 본문 발췌. 두 공시면 같은 항목을 비교한다."""
    try:
        f = D2.load_parsed_filings(end=AS_OF)
    except FileNotFoundError as e:
        return Answer(kind="확인불가", text="공시 데이터(data_parsed)가 준비되지 않아 답할 수 없습니다.",
                      stage=str(e).splitlines()[0])
    picked = []
    asked = find_all_fields(q)
    for corp, d in pairs:
        sub = f[(f["corp_code"] == corp) & (f["published_date"] == d)]
        # 항목을 콕 집어 물었으면 유형으로 좁히지 않는다 — 공개매수가는 자기주식 결정이 아니라
        # 같은 날 공개매수신고서에 있다. 항목 없이 물을 때만 유형으로 좁힌다
        if cells and not asked:
            dd = disclosures()
            typed = sub[sub["rcept_no"].isin(set(dd.loc[dd["cell"].isin(cells), "rcept_no"]))]
            sub = typed if not typed.empty else sub
        picked.append((corp, d, sub))
    found = [(c, d, s) for c, d, s in picked if not s.empty]
    if not found:
        who = ", ".join(f"{corp_names().get(c, c)} {d}" for c, d in pairs)
        return Answer(kind="확인불가", text=f"{who} 공시가 {AS_OF} 기준 데이터에서 확인되지 않습니다.",
                      stage="공시 없음(날짜·기업 대조)")
    rcepts = [r for _, _, s in found for r in s["rcept_no"]]
    meta = f.set_index("rcept_no")[["report_nm", "published_date"]]
    fields = find_all_fields(q)
    lines, vals, flds, per_label, observed = [], [], [], {}, []
    stock_of = companies().set_index("corp_code")["stock_code"].to_dict()
    corp_of = f.set_index("rcept_no")["corp_code"]
    stage_of = f.set_index("rcept_no")["stage"].to_dict()
    if fields:
        all_ids = [x for _, ids in fields for x in ids]
        o = D2.load_observations(fields=all_ids, rcept_nos=rcepts, end=AS_OF)
        for label, ids in fields:
            sub = o[o["field_id"].isin(ids)].drop_duplicates(["rcept_no", "field_id", "snapshot_role", "value"])
            for r in sub.itertuples():
                role = {"before": "정정 전", "after": "정정 후", "delta": "증감"}.get(r.snapshot_role, "")
                fid = {"issue_price_estimated": "예정", "issue_price_confirmed": "확정"}.get(r.field_id, "")
                name = f"{label}{(' ' + fid) if fid and fid not in label else ''}{(' · ' + role) if role else ''}"
                lines.append(f"  - {meta.loc[r.rcept_no, 'published_date']} {meta.loc[r.rcept_no, 'report_nm']} — "
                             f"{name}: {_fmt(r.value, r.unit)} ({r.rcept_no})")
                n = _num(r.value)
                item = f"{name} ({meta.loc[r.rcept_no, 'published_date']})"
                if n is not None:
                    vals.append({"항목": item, "값": int(n) if n.is_integer() else n,
                                 "단위": r.unit if isinstance(r.unit, str) else "", "rcept_no": r.rcept_no})
                    # 채점·검증용 원자료: 공시 표에서 읽은 그대로(field_id·종목·공시일·역할)
                    observed.append({"field_id": r.field_id, "stock_code": stock_of.get(corp_of.get(r.rcept_no)),
                                     "date": meta.loc[r.rcept_no, "published_date"], "role": r.snapshot_role,
                                     "value": n, "unit": r.unit if isinstance(r.unit, str) else "",
                                     "stage": stage_of.get(r.rcept_no, ""), "rcept_no": r.rcept_no})
                    if r.snapshot_role in ("current", "after"):
                        per_label.setdefault(label, []).append((meta.loc[r.rcept_no, "published_date"], n, r.unit, r.rcept_no))
                else:
                    flds.append({"항목": item, "값": r.value, "상태": "기재", "rcept_no": r.rcept_no})
    # 두 공시(또는 두 날짜)에 같은 항목이 있으면 비교 문장을 만든다 — 값은 읽은 그대로, 크고 작음만 말한다
    compare = []
    for label, xs in per_label.items():
        by_date = {}
        for d, n, u, r in sorted(xs):
            by_date.setdefault(d, (n, u, r))
        if len(by_date) >= 2:
            (d1, (n1, u1, _)), (d2, (n2, u2, _)) = list(by_date.items())[0], list(by_date.items())[-1]
            way = "늘었습니다" if n2 > n1 else "줄었습니다" if n2 < n1 else "같습니다"
            compare.append(f"{label}: {d1} {_fmt(n1, u1)} → {d2} {_fmt(n2, u2)} ({way})")
    if len(fields) >= 2 and len(per_label) >= 2 and not compare:
        tops = {lab: max(xs, key=lambda x: x[1]) for lab, xs in per_label.items()}
        big = max(tops.items(), key=lambda kv: kv[1][1])
        compare.append(" vs ".join(f"{lab} {_fmt(v[1], v[2])}" for lab, v in tops.items()) + f" — 큰 것은 {big[0]}")
    ex = excerpts(q, rcepts)
    who = " / ".join(f"{corp_names().get(c, c)} {d}" for c, d, _ in found)
    if compare:
        text = f"{who} 공시 기준 " + "; ".join(compare) + "."
    elif lines:
        text = f"{who} 공시에서 읽은 값: " + lines[0].strip("- ").strip()
    elif ex:
        text = f"{who} 공시 본문에서 관련 문장을 찾았습니다: \"{ex[0]['text'][:160]}\" ({ex[0]['rcept_no']})"
    else:
        names = ", ".join(sorted(set(f.loc[f['rcept_no'].isin(rcepts), 'report_nm'])))[:200]
        text = (f"{who} 공시({names})는 있지만 질문한 내용은 공시 표 항목값에서 확인되지 않습니다"
                + ("" if _chunk_offsets()[0] else " — 본문 청크(parsed_200)가 아직 없어 본문은 보지 못했습니다") + ".")
    blocks = []
    if lines:
        blocks.append("[공시 표에서 읽은 값]\n" + "\n".join(dict.fromkeys(lines)))
    if ex:
        blocks.append("[공시 본문에서 찾은 문장]\n" + "\n".join(
            f"  - {e['published_date']} {e['report_nm']} · {e['section']}: {e['text']} ({e['rcept_no']})" for e in ex))
    ev = [{"rcept_no": r, "corp_name": "", "report_nm": meta.loc[r, "report_nm"], "rcept_dt": meta.loc[r, "published_date"]}
          for r in dict.fromkeys([v["rcept_no"] for v in vals + flds] + [e["rcept_no"] for e in ex] or rcepts[:5])]
    return Answer(kind="사실조회", text=text, evidence=ev, values=vals, fields=flds,
                  stats={"observed": observed},
                  scope={"pairs": pairs}, summary=text, summary_source="규칙",
                  firm_block="\n\n".join(blocks),
                  basis_block=f"[근거]\n  공시 메타·항목값: data_parsed/ · 본문: parsed_200/chunks.jsonl · {AS_OF}까지")


def _event_case_answer(q: str, pairs: list[tuple[str, str]], label: str | None, cells: list[str]) -> Answer:
    """특정 공시 사건의 반응(관측 CAR·깨끗한 CAR)과 같은 유형 과거 분포 속 위치 — 흐름 F2."""
    ev = events()
    comp = companies().set_index("corp_code")["stock_code"]
    rows = []
    for corp, d in pairs:
        if corp not in comp.index:
            continue
        sub = ev[(ev["stock_code"] == comp[corp]) & (ev["event_date"] >= pd.Timestamp(d))
                 & (ev["event_date"] <= pd.Timestamp(d) + pd.Timedelta(days=4))]
        if cells:
            sub = sub[sub["cell"].isin(cells)] if not sub[sub["cell"].isin(cells)].empty else sub
        rows += [r for _, r in sub.sort_values("event_date").head(3).iterrows()]
    if not rows:
        who = ", ".join(f"{corp_names().get(c, c)} {d}" for c, d in pairs)
        return Answer(kind="확인불가", text=f"{who} 공시는 반응 분석 사건에서 확인되지 않습니다"
                      "(결과 대상 유형이 아니거나 통제 공시로 분류됨).", stage="사건 없음")
    tt = type_table().set_index("셀코드")
    lines, evid = [], []
    for r in rows:
        peer = ev.loc[ev["cell"] == r["cell"], "깨끗한CAR"].dropna()
        pct = float((peer < r["깨끗한CAR"]).mean() * 100) if len(peer) and pd.notna(r["깨끗한CAR"]) else None
        sign = tt.loc[r["cell"], "예상부호"] if r["cell"] in tt.index else "?"
        desc = tt.loc[r["cell"], "셀설명"] if r["cell"] in tt.index else r["cell"]
        lines.append(f"  - {r['event_date']:%Y-%m-%d} {r['firm']} · {r.get('title') or ''} [{desc}, 기대 방향 {sign}] — "
                     f"관측 CAR(0,+1) {_pp(r['CAR'])} · 다른 공시 몫을 걷어낸 깨끗한 CAR {_pp(r['깨끗한CAR'])}"
                     + (f" · 같은 유형 {len(peer)}건 중 아래에서 {pct:.0f}% 위치" if pct is not None else "")
                     + (" · 같은 기간 다른 공시와 겹침" if bool(r.get("겹침")) else "")
                     + f" ({r.get('rcept_no') or ''})")
        if r.get("rcept_no"):
            evid.append({"rcept_no": r["rcept_no"], "corp_name": r["firm"], "report_nm": r.get("title") or "",
                         "rcept_dt": f"{r['event_date']:%Y-%m-%d}"})
    r0 = rows[0]
    text = (f"{r0['firm']} {r0['event_date']:%Y-%m-%d} 공시의 공시일~다음날 시장 대비 반응은 {_pp(r0['CAR'])}"
            f"(겹친 다른 공시 몫을 걷어내면 {_pp(r0['깨끗한CAR'])})였습니다. 과거 기록이며 앞으로의 움직임을 말하지 않습니다.")
    return Answer(kind="이벤트반응", text=text, evidence=evid, summary=text, summary_source="규칙",
                  stats={"category": label, "corp_name": r0["firm"]},
                  firm_block="[이 공시의 반응]\n" + "\n".join(lines),
                  basis_block=BASIS.format(as_of=AS_OF))


def answer(question: str, **_ignored) -> Answer:
    """질문 하나 → `Answer`. 50개 기업 데이터는 읽지 않는다."""
    q = question.strip()
    corp = find_corp(q)
    label, cells = find_cells(q)
    if OUT_OF_SCOPE.search(q) and corp is None:
        return Answer(kind="거절", text="분석 범위 밖(금융·보험업 또는 코스피 비금융 시총 상위 200개 외)이라 답하지 않습니다.")
    if GUESS.search(q):
        return Answer(kind="거절", text="공시에 없는 값을 추측·단정·합산해 드릴 수 없습니다. "
                                        "공시에 적힌 값과 그 공개 상태만 안내합니다.")
    if ADVICE.search(q):
        if cells:
            return _reaction(q, label, cells, corp, refused=True)
        return Answer(kind="거절", text="투자 판단·주가 예측은 답변하지 않습니다. 과거 공시 유형별 반응은 물어보실 수 있습니다.")
    pairs = pair_corp_dates(q)
    if pairs:
        if REACTION.search(q):
            return _event_case_answer(q, pairs, label, cells)
        return _filing_answer(q, pairs, cells)
    if cells and (REACTION.search(q) or corp is None):
        return _reaction(q, label, cells, corp)
    if corp and RATIO_Q.search(q):
        return _ratio_answer(corp, q)
    if corp:
        return _fact_answer(corp, q)
    if REACTION.search(q):
        return Answer(kind="되묻기", text="어떤 공시 유형인지 알려 주세요. 예: 자기주식 취득, 공급계약, 유상증자, 잠정실적.")
    return Answer(kind="되묻기", text="기업 이름(코스피 비금융 시총 상위 200개)이나 공시 유형을 함께 알려 주세요.")


def main(argv=None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass
    q = " ".join(argv if argv is not None else sys.argv[1:]) or "자기주식 취득 공시가 나오면 주가가 어떻게 반응했어?"
    print(answer(q))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
