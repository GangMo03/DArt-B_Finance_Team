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
  사실조회   기업 + 공시 항목·최근 공시·공시 본문 질문, 또는 접수번호로 찾은 공시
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
import math
import re
import sys
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "analysis"))

import aliases as AL  # noqa: E402
import datasets_200 as D2  # noqa: E402
import question_intent as QI  # noqa: E402
import filing_text_200 as FT  # noqa: E402
from event_context import event_context  # noqa: E402
from consumer_terms import definitions, examples, term_for  # noqa: E402
from answer import Answer  # noqa: E402  — 화면·채점이 읽는 모양을 그대로 쓴다

AS_OF = "2026-10-30"
RATIOS = D2.ROOT / "재무비율" / "재무비율_200.csv"
DART_URL = "https://dart.fss.or.kr/dsaf001/main.do?rcpNo={}"

# ---------------------------------------------------------------------------
# 질문 읽기
# ---------------------------------------------------------------------------
# 투자 판단·예측 (철칙 4). `answer.ADVICE`에서 왔고, "실적 전망 공시"는 공시 유형이라 '전망' 단독은 뺐다.
ADVICE = re.compile(
    r"(살까|사도|사야|팔까|팔아\s*(?:야|도|줘)|담아\s*도|사는\s*게\s*나|들고\s*가도|(?<!공개)(?<!자사주)(?<!주식)매수(?!가|\s*가격|\s*예정|\s*청구|\s*신청|\s*규모)"
    r"|매도(?!\s*청구)|투자\s*할|투자\s*판단|지금\s*들어|오를까|오를\s*것|떨어질까|내릴까|오르겠|"
    r"주가\s*전망|앞으로\s*(?:어떻게|오|내)|추천|목표\s*주가|얼마까지|수익\s*날|보장|급등|"
    r"내일|다음\s*주|며칠\s*안|단정해|확정해|찍어서)")
JUDGMENT = re.compile(r"호재|악재|좋은\s*(?:소식|신호|거야|건가)|나쁜\s*(?:소식|신호|거야|건가)|매력적|살\s*만|사도\s*괜찮|들어가도\s*괜찮")
OUT_OF_SCOPE = re.compile(r"(은행|뱅크|금융지주|증권사|생명보험|손해보험|캐피탈|카드사|보험사|코스닥|kosdaq)", re.I)
PRICE_REACTION = re.compile(r"주가|코스피|수익률|시세|시장보다|비정상\s*수익|(?<![a-z])car(?![a-z])", re.I)
REACTION = re.compile(r"(주가|반응|움직|영향|수익률|올랐|내렸|상승|하락|car|지속|어땠|어떻게\s*됐)", re.I)
RATIO_Q = re.compile(r"(재무\s*비율|재무\s*위험|위험\s*점수|위험\s*순위|부채\s*(?:비율|/|부담)|부채.*총자산\s*대비|빚\s*부담|유동\s*비율|영업\s*이익률|"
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
    (r"실적", ("잠정실적",), {r"": ("EARN_UP", "EARN_DN")}),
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
    (r"(계약)?\s*종료\s*일|만료\s*일|계약.*언제\s*(?:끝|종료)|언제까지\s*(?:공급|계약)", ("contract_end", "period_end"), "종료일"),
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
    (r"자사주.*목적|자기주식.*목적|(?:취득|소각|처분)\s*이유", ("purpose",), "공시에 적힌 목적"),
    (r"처분\s*금액|매각\s*대금|취득\s*금액", ("transaction_amount", "trade_amount"), "거래금액"),
    (r"취득\s*예정\s*일|처분\s*예정\s*일", ("closing_date",), "예정일자"),
    (r"계약\s*금액|수주\s*금액|계약.*(?:금액|얼마)|(?:얼마|금액).*계약", ("contract_amount",), "계약금액"),
    (r"매출액?\s*대비|매출\s*비중", ("revenue_ratio_pct",), "매출액 대비 비율"),
    (r"계약\s*상대|거래\s*상대|발주처|제약사.*실명|누구와.*계약|누구랑\s*(?:계약|맺)|어느\s*회사와.*계약|어디랑\s*(?:계약|맺)", ("counterparty",), "계약상대방"),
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

DURATION_Q = re.compile(r"얼마나\s*지속|지속\s*(?:기간|됐|되)|며칠(?:간|이나)?\s*(?:가|갔|이어)|얼마나\s*오래")
UNKNOWN_DURATION = "지금은 공시 당일과 다음 거래일까지의 주가 반응을 제공해요. 그 뒤 얼마나 이어졌는지는 확인할 수 없어요."
# 재무 상태로 회사를 묶어 묻는 말 (특정 기업 이름 없이). 재무위험 × 반응 분석이 생기면 여기서 그쪽으로 보낸다.
FIN_COND = re.compile(r"(?:부채|빚)\s*(?:이|가)?\s*(?:많|큰|높)|재무\s*(?:상태|구조)?\s*(?:가|이)?\s*(?:나쁜|안\s*좋은|좋은|튼튼|약한|부실)"
                      r"|적자\s*(?:인\s*)?(?:기업|회사)|한계\s*기업|재무\s*위험\s*(?:이|가)?\s*(?:큰|높은|낮은)")
FIN_COND_NOTE = "재무 상태(빚 부담 등)에 따라 나눠 본 주가 반응은 아직 준비 중이에요."
SCORE_Q = re.compile(r"위험\s*(?:상대\s*)?(?:점수|순위)")
RECENT_Q = re.compile(r"최근|최신|공시\s*(?:목록|내역)|어떤\s*공시")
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
    trading_days = D2.load_calendar()
    completed = trading_days[trading_days.le(pd.Timestamp(AS_OF))]
    ev = ev[ev["실질"] & ev["event_date"].lt(completed.max())].copy()
    first = ev["rcept_no_list"].map(lambda xs: next((x for x in xs if re.fullmatch(r"\d{14}", x)), None))
    ev["rcept_no"] = first
    d = disclosures()[["rcept_no", "title", "rcept_dt"]]
    return ev.merge(d, on="rcept_no", how="left", validate="many_to_one")


@lru_cache(maxsize=1)
def ratios() -> pd.DataFrame:
    r = pd.read_csv(RATIOS, dtype=str)
    for c in RATIO_COLS + ("재무위험상대점수", "위험순위", "비교표본수"):
        r[c] = pd.to_numeric(r[c], errors="coerce")
    return r


# ---------------------------------------------------------------------------
# 질문 → 범위
# ---------------------------------------------------------------------------
def find_all_corps(q: str) -> list[tuple[int, str]]:
    """질문 속 기업 → corp_code. 가장 긴 이름이 이긴다(삼성전자 > 삼성).
    이름 뒤에 금융 계열 말이 붙으면 다른 회사로 본다(카카오 vs 카카오뱅크)."""
    hits = []
    for name, code in name_table().items():
        for match in re.finditer(re.escape(name), q, re.I):
            tail = q[match.end():]
            if re.match(r"[가-힣A-Za-z0-9]", tail) and not re.match(
                    r"(?:에서|에게|으로|께서|[의은는이가을를과와도]|주가|공시|실적|재무|계약|증자|감자|보고서)", tail):
                continue
            if re.match(r"(?:뱅크|은행|증권|생명|화재|손해보험|카드|캐피탈|페이)", tail):
                continue
            hits.append((*match.span(), code))
    accepted = []
    for start, end, code in sorted(hits, key=lambda x: (x[0] - x[1], x[0])):
        if not any(start < stop and begin < end for begin, stop, _ in accepted):
            accepted.append((start, end, code))
    return [(start, code) for start, _, code in sorted(accepted)]


def _firms(q: str) -> list[str]:
    return list(dict.fromkeys(code for _, code in find_all_corps(q)))


def find_corp(q: str) -> str | None:
    matches = _firms(q)
    return matches[0] if matches else None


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


@dataclass(frozen=True)
class Period:
    start: str
    end: str
    label: str

    def contains(self, series):
        return series.between(self.start, self.end)


def question_period(q: str) -> Period | None:
    """회계연도·분기나 특정 접수 기간을 물은 질문의 명시적 범위를 읽는다."""
    dates = re.findall(r"(20\d{2})\s*(?:년\s*|[-./])(\d{1,2})\s*(?:월\s*|[-./])(\d{1,2})(?:일|\b)", q)
    if dates:
        values = [pd.Timestamp(year=int(y), month=int(m), day=int(d)).date().isoformat() for y, m, d in dates]
        start, end = values[0], values[-1]
        if len(values) > 2 or start > end or (len(values) == 2 and not re.search(r"~|부터|사이", q)):
            raise ValueError("조회 기간을 한 가지로 지정해 주세요.")
        return Period(start, end, start if start == end else f"{start}~{end}")
    recent = re.search(r"최근\s*([1-9]\d?)\s*(년|개월)", q)
    if recent:
        end = pd.Timestamp(AS_OF)
        months = int(recent[1]) * (12 if recent[2] == "년" else 1)
        start = (end - pd.DateOffset(months=months)).date().isoformat()
        return Period(start, AS_OF, f"{start}~{AS_OF}")
    month = re.search(r"(20\d{2})\s*년\s*(\d{1,2})\s*월", q)
    if month:
        start = pd.Timestamp(year=int(month[1]), month=int(month[2]), day=1)
        return Period(start.date().isoformat(), (start + pd.offsets.MonthEnd()).date().isoformat(),
                      f"{month[1]}년 {int(month[2])}월")
    quarter = re.search(r"(20\d{2})\s*년\s*([1-4])\s*분기", q)
    if quarter:
        start = pd.Timestamp(year=int(quarter[1]), month=int(quarter[2]) * 3 - 2, day=1)
        return Period(start.date().isoformat(), (start + pd.offsets.QuarterEnd()).date().isoformat(),
                      f"{quarter[1]}년 {quarter[2]}분기")
    start_year = pd.Timestamp(AS_OF).year
    if "작년" in q or "지난해" in q:
        start_year -= 1
    elif "올해" not in q:
        years = re.findall(r"(20\d{2})\s*년", q)
        span = re.search(r"(20\d{2})\s*년?\s*(?:~|–|부터)\s*(20\d{2})\s*년", q)
        if span:
            if span[1] > span[2]:
                raise ValueError("시작 연도와 끝 연도를 확인해 주세요.")
            return Period(f"{span[1]}-01-01", f"{span[2]}-12-31", f"{span[1]}~{span[2]}년")
        if len(set(years)) > 1:
            raise ValueError("한 번에 한 기간을 지정해 주세요. 연속된 연도는 ‘2024년~2025년’처럼 질문할 수 있어요.")
        if not years:
            return None
        start_year = int(years[0])
    return Period(f"{start_year}-01-01", f"{start_year}-12-31", f"{start_year}년")


def _company_hint(q: str) -> str | None:
    """전체 유형 질문과 기업명으로 시작한 질문을 구분하기 위한 보수적 확인."""
    q = re.sub(r"^(?:과거|최근|예전|보통|이번|지난|올해|작년|지난해|현재|지금|오늘|요즘|20\d{2}\s*년)\s+", "", q)
    guess = re.match(r"^([가-힣A-Za-z][가-힣A-Za-z0-9&.-]{1,24}?)(?:의|에서|은|는|이|가)?\s+(.+)$", q)
    if not guess:
        return None
    prefix, rest = guess.groups()
    if re.search(r"만약|기업|회사|코스피|대형|대규모|소형|소규모|전체|다른|어떤|같은|요즘|주가|공시|영업이익|실적|금융|주주배정|일반공모|제3자|신규|잠정|최근|국내|외부|계열", prefix):
        return None
    label, _ = find_cells(q)
    rest_label, _ = find_cells(rest)
    if (label and label == rest_label and not find_cells(prefix)[0]) or (not label and (RATIO_Q.search(rest) or find_fields(rest)[0])):
        return prefix
    return None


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
    """'반기·현금흐름만 연환산' → '반기(영업현금흐름만 연환산)'. 채점·연구용 표기."""
    return "반기(영업현금흐름만 연환산)" if str(p).startswith("반기") else str(p)


def _period_plain(p: str) -> str:
    """화면용: '반기…' → '상반기'. 연환산 설명은 화면 캡션이 맡는다."""
    return "상반기" if str(p).startswith("반기") else str(p)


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
                    "filing_date": "" if pd.isna(r.get("rcept_dt")) else r["rcept_dt"].date().isoformat(),
                    "observed_pct": float(r["CAR"]) * 100 if pd.notna(r.get("CAR")) else None,
                    "report_nm": r.get("title") or "", "car_pct": round(float(r["깨끗한CAR"]) * 100, 2),
                    "rcept_no": r.get("rcept_no") or ""})
    return out


def _dist(ev: pd.DataFrame) -> dict:
    x = ev["깨끗한CAR"].dropna()
    if x.empty:
        return {"n_calc": 0}
    return {"n_calc": int(len(x)), "n_up": int((x > 0).sum()),
            "median_car": float(x.median()), "pos_ratio": float((x > 0).mean()),
            "p10": float(x.quantile(0.1)), "p90": float(x.quantile(0.9)), "cars": [float(v) for v in x]}


BASIS = ("[근거]\n  유형별 반응: 승문 200개 기업 겹침 분리(시장조정모형 CAR(0,+1), 효과 추정 2022-01~2026-08)\n"
         "  사례: 200개 기업 2022-01-03 ~ {as_of} · 다른 공시 몫을 걷어낸 '깨끗한 CAR'\n"
         "  결론에는 보고 단계 ①(50건 이상·검증 통과) 유형만 씁니다 (ADR-031)")

# 화면·요약에 쓰는 쉬운 말. 연구용 용어(CAR·%p·유의)는 [과거 반응 통계](자세히 보기)에만 남긴다.
REACTION_WORD = "공시 당일과 다음 날 이틀 동안 코스피 지수보다 더 오르거나(+) 덜 오른(−) 폭"
SIG_PLAIN = {"유의": "우연으로 보기 어려운 차이", "유의하지 않음": "우연일 수도 있는 수준",
             "경계": "우연인지 아닌지 경계선"}
EARN_UP_LABELS = ("증가", "흑자전환")
EARN_DN_LABELS = ("감소", "적자전환", "적자지속", "적자")


def _josa(word: str, pair: str) -> str:
    """받침에 맞춰 조사를 붙인다. pair='이가'|'은는'. 한글이 아니면 받침 없는 쪽."""
    ch = (word or "")[-1:]
    has = "가" <= ch <= "힣" and (ord(ch) - 0xAC00) % 28 != 0
    return word + (pair[0] if has else pair[1])


def _pc(x, digits: int = 2) -> str:
    """소수 → '+1.23%'. 쉬운 말 화면용(%p 대신 %, 뜻은 REACTION_WORD로 풀어 둔다)."""
    return "—" if x is None or pd.isna(x) else f"{float(x) * 100:+.{digits}f}%"


def _sig_plain(sig: str) -> str:
    return SIG_PLAIN.get(str(sig), SIG_PLAIN["경계"] if "경계" in str(sig) else "우연일 수도 있는 수준")


def _title_short(t: str) -> str:
    """'연결재무제표기준영업(잠정)실적(공정공시)' → '영업(잠정)실적'. 소비자 화면에 긴 서식명을 줄인다."""
    t = re.sub(r"^\[[^\]]*\]\s*", "", str(t or ""))
    t = re.sub(r"\((공정공시|자율공시|안내공시)\)", "", t)
    t = t.replace("연결재무제표기준", "").replace("ㆍ", "·").strip()
    return t or "공시"


@lru_cache(maxsize=1)
def earnings_basis() -> pd.DataFrame:
    """잠정실적 공시별 영업이익 증감(`datasets_200.load_earnings_basis`). 기준일 이후는 버린다."""
    e = D2.load_earnings_basis()
    return e[e["date"] <= pd.Timestamp(AS_OF)].set_index("rcept_no")


def _earn_text(label: str, change) -> str:
    if label in ("증가", "감소") and change is not None and pd.notna(change):
        return f"영업이익 {'늘어남' if label == '증가' else '줄어듦'} ({_pc(change, 1)}, 전년 같은 분기 대비)"
    return {"흑자전환": "영업이익 흑자로 돌아섬", "적자전환": "영업이익 적자로 돌아섬",
            "적자지속": "영업이익 적자 이어짐", "적자": "영업손실(적자)",
            "확인 필요": "실적 방향 확인 필요", "같음": "영업이익 전년과 같음"}.get(label, "전년 비교 없음")


def _earn_short(label: str, change) -> str:
    """표 칸용 짧은 말 — 기준(전년 같은 분기 대비)은 열 제목이 맡는다."""
    if label in ("증가", "감소") and change is not None and pd.notna(change):
        return f"영업이익 {_pc(change, 1)}"
    return {"흑자전환": "흑자 전환", "적자전환": "적자 전환", "적자지속": "적자 지속", "적자": "적자",
            "확인 필요": "확인 필요", "같음": "변화 없음"}.get(label, "—")


def _firm_cases(firm_ev: pd.DataFrame) -> list[dict]:
    """기업 사례 전부(잘라 내지 않는다). 잠정실적이면 그날 영업이익 증감을 옆에 붙인다."""
    eb = earnings_basis()
    out = []
    for _, r in firm_ev.iterrows():
        rn = r.get("rcept_no") or ""
        lab, chg = None, None
        if rn in eb.index:
            x = eb.loc[rn]
            lab, chg = str(x["label"]), (None if pd.isna(x["change"]) else float(x["change"]))
            filled = x["prev_source"] == "1년 전 공시"
        else:
            filled = False
        out.append({"event_date": f"{r['event_date']:%Y-%m-%d}",
                    "filing_date": "" if pd.isna(r.get("rcept_dt")) else r["rcept_dt"].date().isoformat(), "title": _title_short(r.get("title") or r["cell"]),
                    "stock_code": r["stock_code"], "cell": r["cell"],
                    "earn_label": lab, "earn_change": chg, "earn_text": _earn_text(lab, chg) if lab else "",
                    "earn_short": _earn_short(lab, chg) if lab else "",
                    "earn_filled": bool(filled),
                    "car": None if pd.isna(r["깨끗한CAR"]) else float(r["깨끗한CAR"]),
                    "car_obs": None if pd.isna(r["CAR"]) else float(r["CAR"]),
                    "overlap": bool(r.get("겹침")), "rcept_no": rn,
                    "url": DART_URL.format(rn) if rn else ""})
    return out


def _firm_summary(cases: list[dict]) -> dict:
    """기업 사례 요약: 몇 번 중 몇 번 올랐나·가운데 값, 실적 방향별로도. 집계만 한다(철칙 2)."""
    x = pd.Series([c["car"] for c in cases], dtype=float).dropna()
    out = {"n": int(len(x)), "up": int((x > 0).sum()), "down": int((x <= 0).sum()),
           "median": float(x.median()) if len(x) else None}
    out["up_pct"] = round(out["up"] / out["n"] * 100) if out["n"] else None
    out["down_pct"] = 100 - out["up_pct"] if out["n"] else None
    # 가장 튀는 사례 하나(반응 절댓값이 가장 큰 것) — 점 그림 옆에 짚어 준다. 이유는 지어내지 않는다
    valid = [c for c in cases if c["car"] is not None]
    if valid:
        out["extreme"] = max(valid, key=lambda c: abs(c["car"]))
    for key, labs in (("earn_up", EARN_UP_LABELS), ("earn_dn", EARN_DN_LABELS)):
        g = pd.Series([c["car"] for c in cases if c["earn_label"] in labs], dtype=float).dropna()
        if len(g):
            out[key] = {"n": int(len(g)), "up": int((g > 0).sum()), "median": float(g.median())}
    return out


def _cell_plain(rows: list[dict], ev: pd.DataFrame) -> list[dict]:
    """유형 안의 세부 셀(예: 영업이익 증가/감소) → 화면 표 한 줄씩.

    화면 표는 **가운데 값·코스피보다 오른 비율**(사례 분포)로 낸다 — 기업 카드가 가운데 값이라 위아래를
    같은 기준으로 비교하게(3차 피드백). 평균(승문 ③효과)과 '우연인가' 판정은 `effect`·`verdict`에 남겨
    결론 문장과 연구용 상세가 쓴다. 사례 30건 미만이거나 검증 미통과(③)면 가운데 값도 비운다.
    """
    out = []
    for r in rows:
        lvl = r.get("level", 0)
        x = ev.loc[ev["cell"] == r["cell"], "깨끗한CAR"].dropna()
        show = len(x) >= 30 and lvl != 3
        out.append({"desc": _cell_name(r), "n": r.get("n"), "n_cases": int(len(x)),
                    "median": float(x.median()) if show else None,
                    "pos_pct": round(float((x > 0).mean()) * 100) if show else None,
                    "effect": r.get("effect") if lvl in (1, 2) else None,
                    "verdict": ("원문과 대조 중" if r.get("review") else
                                "지정한 기간의 사례 분포" if r.get("period_only") and show else
                                _sig_plain(r["sig"]) if lvl == 1 else
                                "참고용" if lvl == 2 else "검증 보류" if lvl == 3 else "사례 부족"),
                    "usable": lvl == 1, "sig": r.get("sig")})
    return out


def _overall_sentence(label: str, usable: list[dict], firm_first: bool) -> str:
    """전체 200개 기업 기준 한두 문장. 기업 질문이면 '참고로'로 시작해 기업 통계와 헷갈리지 않게 한다."""
    if not usable:
        return ""
    parts = [f"'{_short(r['desc'])}' 공시는 평균 {_pp(r['effect'])}({r['n']:,}건, {_sig_plain(r['sig'])})"
             for r in sorted(usable, key=lambda r: -r["n"])]
    head = "참고로 200개 기업 전체로 넓혀 보면 " if firm_first else (f"200개 기업의 과거 '{label}' 공시 뒤 이틀 동안 "
                                                                    "주가가 코스피 지수와 비교해 어땠는지 보면 ")
    return head + ", ".join(parts) + "였습니다."


def _firm_sentence(name: str, label: str, fs: dict) -> str:
    s = (f"{_josa(name, '이가')} {label} 공시를 낸 {fs['n']}번 중, 공시 직후 이틀 동안 주가가 코스피보다 더 오른 때는 "
         f"{fs['up']}번, 덜 오르거나 내린 때는 {fs['down']}번이었습니다(가운데 값 {_pp(fs['median'])}).")
    if "earn_up" in fs or "earn_dn" in fs:
        bits = []
        if "earn_up" in fs:
            g = fs["earn_up"]
            bits.append(f"영업이익이 늘었다고 발표한 {g['n']}번은 가운데 값 {_pp(g['median'])}")
        if "earn_dn" in fs:
            g = fs["earn_dn"]
            bits.append(f"줄었다고 발표한 {g['n']}번은 {_pp(g['median'])}")
        s += " " + ", ".join(bits) + "였습니다."
    if fs["n"] < 30:
        s += f" 다만 {fs['n']}번뿐이라 '{_josa(name, '은는')} 보통 이렇다'고 단정하기는 어렵습니다."
    return s


def _firm_takeaway(name: str, label: str, fs: dict) -> str:
    """요약에 보정 추정치를 표시하고 기업 표본이 작은 경우 한계를 알린다."""
    n, up = fs["n"], fs["up"]
    result = f"{name}의 {label} 공시 {n}건 중 {up}건에서 주가 반응 추정치가 플러스였어요."
    if n < 30:
        result += " 사례가 적어 평소 반응을 판단하기 어려워요."
    return result


# ── 화면 맨 위 요약 (2026-11-22 소비자 화면 보완) ─────────────────────────────────────────
# 요약은 **카드·그래프와 같은 숫자(사례 가운데 값·더 오른 비율)만** 쓴다. 평균(승문 ③효과)은 `text`(채점용)와
# 세부 유형 표에 남긴다 — 한 화면에 평균 -1.69%와 가운데 값 -1.19%가 같이 뜨면 초보자가 멈춘다.
# 유형 이름은 쉬운 말로 바꾼다. 아래 표에 없으면 첫 유형명에서 괄호를 뗀 말을 쓴다.
PLAIN_LABEL = {
    "자기주식 취득(직접) · 자기주식 취득 신탁 체결": "자사주 매입", "자기주식 취득(직접)": "자사주 매입",
    "자기주식 취득 신탁 체결 · 자기주식 취득 신탁 해지": "자사주 매입 신탁 계약",
    "자기주식 처분": "자사주 처분", "현금·현물배당": "배당 결정", "잠정실적": "실적 발표",
    "신규 시설투자": "시설 투자", "타법인주식 취득": "다른 회사 지분 인수", "타법인주식 처분": "다른 회사 지분 매각",
    "채무보증·담보": "빚 보증·담보 제공", "손익구조 30%(15%) 변동": "매출·손익 큰 폭 변동",
    "소송 제기 · 소송 판결": "소송", "풍문·보도 해명": "보도 해명", "조회공시 답변": "조회공시 답변",
}

# 방향 문장 3단 — **사전 고정**(2026-11-22). 결과를 보고 바꾸지 않는다.
#   사례 30건 미만                         → "말하기 어려워요"
#   결론 가능(보고 단계 ①) 세부 유형 중 '유의'가 있고 부호가 모두 같음 → "대체로 ~ 쪽이었어요"
#   그 밖                                  → "오른 때와 내린 때가 섞여 있어요"
MIN_CASES = 30

# 세부 유형(셀) 이름 — 화면용 쉬운 말. 셀설명 원문(예: '매출액 대비 비율 ≥ 학습기간(2023~2025) 중앙값')은
# 연구용이라 소비자 화면에서는 이 표로 바꾼다. 없으면 셀설명 앞부분(_short)을 그대로 쓴다.
CELL_PLAIN = {
    "CON_L": "큰 계약(매출 대비 비율이 큰 편)", "CON_S": "작은 계약(매출 대비 비율이 작은 편)",
    "CAPEX": "시설 투자", "BUY": "회사가 직접 매입", "BUY_TRUST": "증권사에 맡겨 매입", "TRUST_END": "매입 신탁 계약 종료",
    "CANCEL": "주식 소각", "DIV_UP": "배당금 늘림", "DIV_SAME": "배당금 그대로", "DIV_DN": "배당금 줄이거나 중단",
    "DIV_INIT": "처음 하거나 다시 시작한 배당", "EARN_UP": "영업이익 늘어남", "EARN_DN": "영업이익 줄어듦·적자",
    "EARN_REPEAT": "같은 분기 두 번째 실적 공시", "EARN_NA": "증감을 읽지 못한 실적 공시",
    "EARN_MSALES_UP": "월간 판매·수주 늘어남", "PL30_UP": "영업이익 큰 폭 증가", "GUIDE_NEW": "첫 실적 전망",
    "VALUEUP_FIRST": "첫 기업가치 제고계획", "PLAN": "장래 사업·경영 계획", "SEO_RIGHTS": "주주배정",
    "SEO_PRIV": "제3자배정", "BORROW": "단기 차입 증가", "STAKE_BUY_INTRA": "계열사 지분 출자",
    "LOAN_INTRA": "계열사에 돈 빌려줌", "GUAR_INTRA": "계열사 빚 보증", "GUAR_EXT": "외부 회사 빚 보증",
    "CEO": "대표이사 변경", "LIT_MIXED": "일부 승소 등 판결", "SANCTION": "불성실공시 지정·제재",
    "RUMOR_PENDING": "보도 해명(미확정)", "STAKE_SELL": "다른 회사 지분 매각",
    "SELL_COMP": "임직원 보상용 처분", "SELL_STRAT": "제휴·인수합병 대가 처분",
}


def _cell_name(row: dict) -> str:
    return CELL_PLAIN.get(row.get("cell", ""), "") or _short(row.get("desc", "")) or str(row.get("desc", ""))


def plain_label(label: str | None) -> str:
    if not label:
        return "공시"
    return PLAIN_LABEL.get(label) or re.sub(r"\([^)]*\)", "", str(label).split(" · ")[0]).strip()


def _tendency(usable: list[dict], n_cases: int) -> str:
    if n_cases < MIN_CASES:
        return f"사례가 {MIN_CASES}건보다 적어 '보통 어땠다'고 말하기는 어려워요."
    sig = [r for r in usable if r.get("sig") == "유의" and r.get("effect") is not None]
    signs = {r["effect"] > 0 for r in sig}
    if len(signs) == 1:
        way = "코스피보다 더 오른" if signs.pop() else "코스피보다 덜 오르거나 더 내린"
        if len(sig) == len(usable) == 1:
            return f"과거에는 대체로 {way} 쪽이었어요(우연으로 보기 어려운 차이)."
        names = "·".join(f"'{_cell_name(r)}'" for r in sig)
        return f"세부 유형 중 {names}의 경우 과거에 대체로 {way} 쪽이었어요(우연으로 보기 어려운 차이)."
    return "오른 때와 내린 때가 섞여 있어 한쪽으로 말하기 어려워요."


def _overall_takeaway(label: str, dist: dict, usable: list[dict]) -> str:
    n = dist.get("n_calc") or 0
    if not n:
        return f"'{plain_label(label)}' 공시의 과거 사례가 데이터에서 확인되지 않아요."
    head = (f"200개 기업에서 '{plain_label(label)}' 공시가 나온 뒤 이틀 동안 코스피와 비교하면, "
            f"사례 {n:,}건 중 {dist['n_up']:,}건({dist['pos_ratio']:.0%})이 더 올랐어요"
            f"(가운데 값 {_pp(dist['median_car'])}).")
    return head + " " + _tendency(usable, n)


def _firm_takeaway_plain(name: str, label: str, fs: dict, dist: dict) -> str:
    s = (f"{_josa(name, '이가')} '{plain_label(label)}' 공시를 낸 {fs['n']}번 중 {fs['up']}번은 "
         f"이틀 동안 코스피보다 더 올랐어요(가운데 값 {_pp(fs['median'])}).")
    if fs["n"] < MIN_CASES:
        s += f" 사례가 {MIN_CASES}건보다 적어 이 회사만으로 '보통 어땠다'고 말하기는 어려워요."
    if (dist.get("n_calc") or 0) >= MIN_CASES:
        s += (f" 200개 기업 전체 {dist['n_calc']:,}건에서는 {dist['pos_ratio']:.0%}가 더 올랐어요"
              f"(가운데 값 {_pp(dist['median_car'])}).")
    return s


def _case_dates(events: pd.DataFrame) -> str:
    if events.empty:
        return ""
    dates = events.loc[events["깨끗한CAR"].notna(), "rcept_dt"].dropna()
    if dates.empty:
        return ""
    first, last = dates.min().date().isoformat(), dates.max().date().isoformat()
    return first if first == last else f"{first} ~ {last}"


@lru_cache(maxsize=1)
def _stock_and_index():
    return D2.load_prices(), D2.load_index("KOSPI"), D2.load_calendar()


CASE_FIELDS = {
    "CON": {"contract_name": "계약명", "contract_amount": "계약금액", "revenue_ratio_pct": "매출액 대비"},
    "BUY": {"treasury_shares": "취득 예정 주식", "treasury_budget": "취득 예정 금액", "purpose": "목적"},
    "SELL": {"treasury_shares": "처분 예정 주식", "treasury_budget": "처분 예정 금액", "purpose": "목적"},
    "DIV": {"dividend_per_share": "주당 배당금", "dividend_yield_pct": "시가배당률"},
    "EARN": {"sales": "잠정 매출액", "operating_profit": "잠정 영업이익"},
    "SEO": {"issue_shares": "발행 예정 신주", "offering_method": "배정 방식"},
}


@lru_cache(maxsize=128)
def _case_facts(receipt: str, filed: str, base: str, snapshot: tuple) -> list[tuple[str, str]]:
    labels = CASE_FIELDS[base]
    try:
        values = D2.load_observations(fields=list(labels), rcept_nos=[receipt], end=filed)
    except FileNotFoundError:
        return []
    values = values[values["snapshot_role"].isin(["current", "after"]) & values["value"].notna()]
    out = []
    for k, label in labels.items():
        rows = values[values["field_id"].eq(k)]
        if rows["snapshot_role"].eq("after").any():
            rows = rows[rows["snapshot_role"].eq("after")]
        rows = rows[["value", "unit"]].drop_duplicates()
        if len(rows) == 1:
            value = rows.iloc[0]
            formatted = _money_for_reader(value["value"], value["unit"])
            if formatted:
                out.append((label, formatted))
    return out


def _case_context(case: dict, corp: str) -> dict:
    if case.get("car_obs") is None or not case.get("stock_code"):
        return {}
    try:
        prices, index, calendar = _stock_and_index()
    except FileNotFoundError:
        return {}
    findings = event_context(prices, index, calendar, events(), ticker=case["stock_code"], cell=case["cell"],
                             date=case["event_date"], observed=case["car_obs"], overlap=case["overlap"])
    if findings:
        same_day = disclosures()
        same_day = same_day[same_day["corp_code"].eq(corp) & same_day["rcept_dt"].eq(case["filing_date"])]
        other = same_day[~same_day["rcept_no"].eq(case["rcept_no"])]
        facts = []
        base = case["cell"].split("_", 1)[0]
        if base in CASE_FIELDS and case["rcept_no"] and case["filing_date"]:
            try:
                source = D2.data_root_200() / "data_parsed" / "observations.csv"
                stamp = source.stat()
                facts = _case_facts(case["rcept_no"], case["filing_date"], base, (source, stamp.st_size, stamp.st_mtime_ns))
            except OSError:
                pass
        findings.update(case=case, facts=facts, other_count=len(other), other_filings=[
            {"receipt": r.rcept_no, "title": r.title} for r in other.head(6).itertuples()])
    return findings


def _exact_reaction(corp: str | None, period: Period | None, cells: list[str], receipt: str | None) -> Answer:
    """공시 접수번호에서 사건을 찾는다. 근처 날짜의 다른 사건으로 대체하지 않는다."""
    filings = disclosures()
    if corp:
        filings = filings[filings["corp_code"].eq(corp)]
    if receipt:
        filings = filings[filings["rcept_no"].eq(receipt)]
    else:
        filings = filings[filings["rcept_dt"].eq(pd.Timestamp(period.start))]
    candidates = filings[filings["cell"].isin(cells)] if cells else filings
    receipt_ids = set(candidates["rcept_no"])
    data = events()
    result = data[data["rcept_no_list"].map(lambda values: any(rn in receipt_ids for rn in values))]
    if cells:
        result = result[result["cell"].isin(cells)]
    if corp:
        result = result[result["corp_code"].eq(corp)]
    matches = {rn for numbers in result["rcept_no_list"] for rn in numbers if rn in receipt_ids}
    matched = candidates[candidates["rcept_no"].isin(matches)]
    options = matched if not matched.empty else candidates if not candidates.empty else filings
    evidence = [{"rcept_no": r.rcept_no, "corp_name": r.corp_name,
                 "report_nm": r.title, "rcept_dt": r.rcept_dt.date().isoformat()}
                for r in options.head(5).itertuples()]
    if len(result) > 1 or len(matches) > 1:
        return Answer(kind="되묻기", text="그날 주가 분석에 해당하는 공시가 여러 건이에요. 어느 공시를 볼까요?",
                      evidence=evidence, stats={"followups": [f"{e['rcept_no']} 공시 뒤 주가 반응" for e in evidence]})
    if result.empty:
        return Answer(kind="확인불가", text="이 공시에 연결된 주가 반응을 분석 자료에서 찾지 못했어요.",
                      note=f"공시 원문이나 접수일을 확인할 수 있어요. 자료 기준일은 {AS_OF}이에요.", evidence=evidence)
    event = result.iloc[0]
    case = _firm_cases(result)[0]
    source = evidence[0]
    case.update(rcept_no=source["rcept_no"], filing_date=source["rcept_dt"], title=source["report_nm"])
    next_days = D2.load_calendar()
    following = next_days[next_days.gt(event["event_date"])].min()
    if pd.isna(following) or following > pd.Timestamp(AS_OF) or case["car_obs"] is None:
        return Answer(kind="확인불가", text="기준일까지 이 공시의 이틀 주가 반응을 확인할 수 없어요.", evidence=evidence)
    start, end = case["event_date"], following.date().isoformat()
    obs = _pp(case["car_obs"])
    adjusted = _pp(case["car"]) if case["car"] is not None else None
    name = source["corp_name"]
    summary = f"{name} 공시 뒤 이틀 동안 코스피와 비교한 주가 움직임은 {obs}였어요."
    text = summary + (f" 다른 공시를 감안한 추정치는 {adjusted}였어요." if adjusted else "")
    caution = ("같은 기간에 다른 공시도 있었어요. 이 공시 한 건만으로 움직임의 원인을 판단하기 어려워요."
               if case["overlap"] else "공시 한 건의 과거 기록이에요. 다른 시점이나 앞으로의 주가를 설명하는 값은 아니에요.")
    note = f"관측 기간 {start}~{end} · 공시 1건. {caution}"
    return Answer(kind="이벤트반응", text=f"{text} {note}", summary=summary, note=note,
                  evidence=evidence, summary_source="규칙", stats={"corp_name": name, "event_case": case,
                  "firm_cases": [case], "period_label": source["rcept_dt"], "effect_period": "",
                  "observed_pp": obs, "adjusted_pp": adjusted, "case_context": _case_context(case, source.get("corp_code", event["corp_code"]))})


@lru_cache(maxsize=1)
def _standalone_type_study() -> pd.DataFrame:
    folder = D2.ROOT / "가설검정_4가설" / "결과"
    magnitude = pd.read_csv(folder / "가설1_유형별_절대CAR.csv", encoding="utf-8-sig")
    magnitude = magnitude[["셀코드", "사건", "중앙값"]].rename(columns={"중앙값": "magnitude_pp"})
    direction = pd.read_csv(folder / "가설2_유형별_상승비율.csv", encoding="utf-8-sig")
    direction = direction[["셀코드", "사건", "평균"]].rename(columns={"평균": "positive"})
    return magnitude.merge(direction, on=["셀코드", "사건"], validate="one_to_one")


def _type_context(cells: list[str], rows: list[dict]) -> list[dict]:
    """같은 표본의 관측 반응 크기와 방향을 분리해 보여 준다."""
    try:
        study = _standalone_type_study()
    except FileNotFoundError:
        return []
    reportable = {r["cell"] for r in rows if r.get("level") == 1}
    data = study[study["셀코드"].isin(set(cells) & reportable) & study["사건"].ge(30)]
    return [{"label": CELL_PLAIN.get(r["셀코드"], "") or _short(type_table().set_index("셀코드").loc[r["셀코드"], "셀설명"]),
             "n": int(r["사건"]), "magnitude_pp": float(r["magnitude_pp"]), "positive": float(r["positive"])}
            for _, r in data.sort_values("사건", ascending=False).iterrows()]


def _reaction(label: str, cells: list[str], corp: str | None, period: Period | None = None,
              refused: bool = False) -> Answer:
    ev = events()
    ev = ev[ev["cell"].isin(cells)]
    earnings_review = bool({"EARN_UP", "EARN_DN"} & set(cells))
    if period:
        filed = ev["rcept_dt"].dt.strftime("%Y-%m-%d")
        ev = ev[period.contains(filed)]
    lines, rows = _cell_lines(cells) if not period else ([], [
        {"cell": code, "desc": desc, "level": 0, "period_only": True} for code, desc in
        type_table().loc[type_table()["셀코드"].isin(cells), ["셀코드", "셀설명"]].itertuples(index=False, name=None)])
    dist = _dist(ev)
    if earnings_review:
        if not period:
            lines = ["  잠정실적 일부의 영업이익 증감 분류를 원문과 대조하고 있어 세부 유형 추정치는 표시하지 않습니다."]
        for row in rows:
            if row["cell"] in {"EARN_UP", "EARN_DN"}:
                row["level"] = 3
                row["review"] = True
    usable = [r for r in rows if r.get("level") == 1]

    corp_name, firm_ev, cases, fs = None, pd.DataFrame(), [], {}
    if corp:
        corp_name = corp_names().get(corp)
        sc = companies().set_index("corp_code").loc[corp, "stock_code"]
        firm_ev = ev[ev["stock_code"] == sc].sort_values("event_date", ascending=False)
        cases = _firm_cases(firm_ev)
        fs = _firm_summary(cases) if cases else {}

    # ── 결론 문장: 기업을 물었으면 그 기업이 먼저, 전체 기업은 '참고로' 뒤에 ──────────────
    firm_first = bool(fs and fs["n"])
    sents = []
    if firm_first:
        sents.append(_firm_sentence(corp_name, label, fs))
    elif corp:
        sents.append(f"{corp_name}의 {label} 공시 사례는 데이터에서 찾지 못해 200개 기업 전체 사례로 대신 보여 드립니다.")
    overall = _overall_sentence(label, usable, firm_first)
    if period and dist["n_calc"]:
        overall = f"{period.label}에 접수된 공시 {dist['n_calc']:,}건의 반응을 모았습니다."
    if period and not dist["n_calc"]:
        return Answer(kind="확인불가", text=f"{period.label}에 접수된 {label} 공시의 주가 반응 자료가 없습니다.",
                      note=f"분석 자료의 기준일은 {AS_OF}입니다.")
    if overall:
        sents.append(overall)
    elif earnings_review and dist["n_calc"]:
        sents.append("200개 기업 전체 비교에서는 잠정실적 일부를 원문과 대조 중이라 영업이익 증감별 방향 판단을 유보합니다.")
    elif dist["n_calc"]:
        sents.append(f"200개 기업의 과거 '{label}' 공시 {dist['n_calc']:,}건이 있지만, 검증을 통과한 평균이 없어 "
                     "'보통 이렇다'고 말하지 않습니다.")
    else:
        sents.append(f"'{label}' 공시의 과거 사례가 데이터에서 확인되지 않습니다.")
    text = " ".join(sents)
    # 화면 맨 위는 짧은 해석만(기업 질문). 숫자를 다 적은 `text`는 채점·터미널용으로 그대로 둔다
    if period:
        summary = _firm_takeaway(corp_name, label, fs) if firm_first else text
    elif firm_first:
        summary = _firm_takeaway_plain(corp_name, label, fs, dist)
    elif earnings_review and dist["n_calc"]:
        summary = _overall_takeaway(label, dist, [])
    else:
        summary = (f"{corp_name}의 이 공시 사례는 찾지 못해 200개 기업 전체로 보여 드려요. " if corp else "") \
            + _overall_takeaway(label, dist, usable)
    if refused:
        text = "투자 판단·주가 예측은 답변하지 않습니다. 대신 과거 사례가 어땠는지 보여 드립니다. " + text

    # ── 터미널용 블록 (화면은 stats를 읽어 따로 그린다) ────────────────────────────────
    firm_block = ""
    if corp and not cases:
        firm_block = f"[{corp_name}의 {label} 공시 사례]\n  0건 — 200개 기업 전체 사례로 대신 보여 드립니다."
    elif cases:
        fl = [f"[{corp_name}의 {label} 공시 {fs['n']}건 한눈에] 오른 때 {fs['up']}번 · 덜 오르거나 내린 때 "
              f"{fs['down']}번 · 가운데 값 {_pp(fs['median'])}",
              f"  (반응 = {REACTION_WORD}. 같은 날 나온 다른 공시 영향은 뺐습니다)"]
        for c in cases:
            earn = f" · {c['earn_text']}" if c["earn_text"] else ""
            fl.append(f"  - {c['event_date']} {c['title']}{earn} → 반응 {_pp(c['car'])}")
        firm_block = "\n".join(fl)

    stats_block = "[과거 반응 통계 — 연구용 표기]\n" + "\n".join(lines)
    if dist["n_calc"]:
        stats_block += (f"\n  사례 분포(깨끗한 CAR, {dist['n_calc']}건): 중앙값 {_pp(dist['median_car'])} · "
                        f"10~90% 범위 {_pp(dist['p10'])} ~ {_pp(dist['p90'])} · 시장보다 오른 사례 {dist['pos_ratio'] * 100:.0f}%")
    if cases:
        stats_block += "\n  기업 사례 관측 CAR(겹친 공시 포함): " + ", ".join(
            f"{c['event_date']} {_pp(c['car_obs'])}" for c in cases)

    rep = _representative(ev)
    evid = [{"rcept_no": r["rcept_no"], "corp_name": r["corp_name"], "report_nm": r["report_nm"],
             "rcept_dt": r["event_date"]} for r in rep if r["rcept_no"]]
    evid += [{"rcept_no": c["rcept_no"], "corp_name": corp_name, "report_nm": c["title"],
              "rcept_dt": c["event_date"]} for c in cases if c["rcept_no"]]
    basis = (f"[근거] {period.label}에 접수된 공시만 골랐습니다. 이 기간의 반응 분포를 표시합니다."
             if period else BASIS.format(as_of=AS_OF))
    if cases:
        basis += f"\n  {corp_name} 사례 접수번호: " + ", ".join(c["rcept_no"] for c in cases if c["rcept_no"])
        if any(c["earn_label"] for c in cases):
            basis += ("\n  영업이익 증감: 잠정실적 본문 표의 당기·전년동기 금액(본문_방향판정_200기업.csv). "
                      "전년동기 칸을 증감률로 읽은 공시는 같은 기업 1년 전 공시의 당기 금액으로 보완")
    basis += "\n  대표 사례 접수번호: " + ", ".join(r["rcept_no"] for r in rep if r["rcept_no"])
    stats = {"category": label, "cells": cells, "window": "0_1", "corp_name": corp_name,
             "representative": rep, "cell_rows": _cell_plain(rows, ev), "overall_sentence": overall,
             "firm_cases": cases, "firm_summary": fs, **dist,
             "period_label": period.label if period else "",
             "case_dates": _case_dates(ev), "firm_dates": _case_dates(firm_ev),
             "effect_period": "2022년 1월~2026년 8월" if usable else "",
             "has_significant": any(r["sig"] == "유의" for r in usable), "earnings_review": earnings_review,
             "plain_label": plain_label(label), "term_note": term_for(label),
             "type_context": _type_context(cells, rows) if not (period or corp or refused or earnings_review) else []}
    if fs:
        stats["firm_n"] = fs["n"]
    return Answer(kind="거절" if refused else "이벤트반응", text=text, evidence=evid, stats=stats,
                  scope={"corp_code": corp, "cells": cells}, summary=summary, summary_source="규칙",
                  stats_block=stats_block, firm_block=firm_block, direction_block="", basis_block=basis)


# 재무비율 "같은 기간 비교 기업 중 위치" (2026-11-22). 값이 클수록 위험 신호인 지표는 부채/총자산뿐이고,
# 나머지는 작을수록 위험 신호다 — 정본 `_위험백분위` 열과 같은 방향(아시아나 2026 반기로 대조).
RISK_HIGH = {"부채/총자산"}
RATIO_PLAIN = {"영업이익률": "본업 이익률", "매출성장률": "매출 성장", "부채/총자산": "빚 부담(부채/총자산)",
               "유동비율": "단기 지급 여력(유동비율)", "영업현금흐름/총자산": "본업 현금 창출",
               "현금성자산/총자산": "보유 현금"}
RISK_TOP = 75.0   # 위험백분위 75 이상 = "위험 신호가 큰 쪽(상위 25%)". 사전 고정 — 표현은 기열·혁진 검토 대상


def _risk_pct(source: pd.DataFrame, last: pd.Series, cutoff: str) -> tuple[dict, int]:
    """같은 연도·기간 보고서가 **cutoff까지 공개된 기업들** 안에서 이 회사의 위험백분위(0~100, 클수록 위험 신호).

    정본 `_위험백분위`는 비교 기업 전체(기준일 뒤 공개분 포함)로 매긴 값이라 2025 연간·2026 반기에는 쓸 수 없다
    (철칙 1). 그래서 기준일까지 공개된 비교 기업만으로 순위를 다시 센다 — 분위 집계일 뿐 새 지표를 만들지 않는다.
    비교 기업이 모두 공개된 기간(2023·2024 연간)에는 정본 열과 같은 값이 나와야 한다(test_agent200)."""
    g = source[source["분석연도"].eq(last["분석연도"]) & source["기간"].eq(last["기간"])
               & source["available_from"].notna() & source["available_from"].le(cutoff)
               & source["재무위험상대점수"].notna()]
    out = {}
    for c in RATIO_COLS:
        x, v = pd.to_numeric(g[c], errors="coerce").dropna(), last[c]
        if pd.isna(v) or len(x) < MIN_CASES:
            continue
        risky = (x < v).sum() + 0.5 * (x == v).sum() if c in RISK_HIGH else (x > v).sum() + 0.5 * (x == v).sum()
        out[c] = round(float(risky / len(x) * 100), 1)
    return out, int(len(g))


def _ratio_takeaway(pct: dict, n: int) -> str:
    if not pct:
        return ""
    top = sorted(((v, k) for k, v in pct.items() if v >= RISK_TOP), reverse=True)[:2]
    if not top:
        return f"같은 기간 {n}개 기업과 견주면 6개 지표 모두 위험 신호가 큰 쪽(상위 25%)에 들지 않았어요."
    names = "·".join(RATIO_PLAIN[k] for _, k in top)
    k = sum(v >= RISK_TOP for v in pct.values())
    if k <= 2:
        return f"같은 기간 {n}개 기업과 견주면 {names}에서 위험 신호가 큰 쪽(상위 25%)이에요."
    return (f"같은 기간 {n}개 기업과 견주면 {len(pct)}개 지표 중 {k}개가 위험 신호가 큰 쪽(상위 25%)이고, "
            f"특히 {names}이 두드러져요.")


def _ratio_answer(corp: str, q: str, period: Period | None = None) -> Answer:
    name = corp_names().get(corp, corp)
    if re.search(r"부채\s*비율", q) and not re.search(r"부채\s*/\s*총자산|부채.*총자산\s*대비", q):
        return Answer(kind="확인불가", text=f"{name}의 부채비율은 제공 자료에서 확인할 수 없어요.",
                      note="부채비율은 부채를 자본으로 나눈 값이에요. 이 서비스에서 조회할 수 있는 값은 부채를 총자산으로 나눈 비율이에요.",
                      stats={"corp_name": name, "followups": [f"{name}의 부채/총자산 비율은 얼마야?", "부채비율이 뭐예요?"]})
    source = ratios()
    as_of_question = bool(period and re.search(r"기준|당시|시점|까지", q))
    cutoff = min(period.end, AS_OF) if as_of_question else AS_OF
    ready = source["available_from"].notna() & source["available_from"].le(cutoff)
    r = source[ready & source["corp_code"].eq(corp)].copy()
    if period and not as_of_question:
        year = period.start[:4]
        annual = period.start.endswith("-01-01") and period.end == f"{year}-12-31"
        half = "반기" in q or "상반기" in q
        if period.start[:4] != period.end[:4] or (not annual and not half) or "하반기" in q:
            return Answer(kind="되묻기", text="재무비율은 연간과 상반기 자료를 제공해요. 연도를 지정해 주세요.")
        r = r[r["분석연도"].eq(year)]
        if half:
            r = r[r["기간"].str.startswith("반기")]
        else:
            r = r[r["기간"].eq("연간")]
    scope_text = f"{period.label} " if period else ""
    if r.empty:
        return Answer(kind="확인불가", text=f"{name}의 {scope_text}재무비율을 제공 자료에서 찾지 못했어요.",
                      note=f"재무자료는 195개 기업의 연간·상반기 보고서를 다룹니다. 공시 기준일은 {AS_OF}입니다.")
    r = r.sort_values(["분석연도", "available_from"])
    last = r.iloc[-1]
    # 완성된 비교집단의 순위는 나중에 접수된 동종 기간 보고서까지 반영할 수 있다.
    period_group = source["분석연도"].eq(last["분석연도"]) & source["기간"].eq(last["기간"])
    ranking = period_group & source["재무위험상대점수"].notna()
    ranking_ready = bool(ranking.any() and ready[ranking].all() and last["점수상태"] == "산출"
                         and pd.notna(last["위험순위"]) and pd.notna(last["비교표본수"])
                         and ranking.sum() == last["비교표본수"])
    ratio_vals = {c: round(float(last[c]), 2) for c in RATIO_COLS if pd.notna(last[c])}
    period_name = f"{last['분석연도']}년 {_period(last['기간'])}"
    text = f"{name}의 {period_name} 보고서를 기준으로 본 재무비율이에요."
    notes = [f"{cutoff}까지 공개된 보고서 기준이에요."] if as_of_question else []
    if last["점수상태"] != "산출":
        notes.append("일부 항목은 검증 보류 상태입니다. 표에 수치가 있는 항목도 원문과 함께 확인해 주세요.")
    question = re.sub(r"\s+", "", q)
    selected = next((key for key in RATIO_COLS if key in question), None)
    if selected and selected not in ratio_vals:
        return Answer(kind="확인불가", text=f"{name}의 {period_name} {selected} 수치를 찾지 못했어요.",
                      stats={"corp_name": name, "followups": [f"{name} 재무비율 알려줘"]})
    if selected:
        text = f"{name}의 {period_name} {selected}은 {ratio_vals[selected]:,.1f}%예요."
    pct, pct_n = _risk_pct(source, last, cutoff)
    plain_name = f"{last['분석연도']}년 {_period_plain(last['기간'])}"
    summary = (text if selected else (text + " " + _ratio_takeaway(pct, pct_n)).strip()).replace(period_name, plain_name)
    if SCORE_Q.search(q):
        if ranking_ready:
            score = last["재무위험상대점수"]
            text = (f"{name}의 {period_name} 상대점수는 {score:.1f}점입니다. "
                    f"같은 기간 {int(last['비교표본수'])}개 기업 중 위험 신호가 큰 순서로 {int(last['위험순위'])}위예요.")
        else:
            notes.append("기준일까지 비교 표본 전체의 공개 여부를 확인할 수 없어 상대점수와 순위는 표시하지 않아요.")
    lines = [f"[{name} 재무비율 추이] (단위 %, 빈칸은 0이 아님)"]
    # 화면용 표 — firm_block과 같은 값을 행 단위로 (계산 없음, 표시만)
    ratio_rows = [{"기간": f"{x['분석연도']} {_period(x['기간'])}", "공시일": str(x["available_from"]),
                   **{c: (round(float(x[c]), 1) if pd.notna(x[c]) else None) for c in RATIO_COLS},
                   "접수번호": str(x["rcept_no"])} for _, x in r.iterrows()]
    for _, x in r.iterrows():
        cells = " · ".join(f"{c} {x[c]:.1f}" if pd.notna(x[c]) else f"{c} —" for c in RATIO_COLS)
        lines.append(f"  - {x['분석연도']} {_period(x['기간'])} ({x['available_from']} 공시, {x['rcept_no']}): {cells}")
    ev = [{"rcept_no": x["rcept_no"], "corp_name": name, "report_nm": f"{x['분석연도']} {x['기간']} 정기보고서",
           "rcept_dt": x["available_from"]} for _, x in r.iterrows()]
    basis = ("[근거]\n  재무비율 정본: research/datasets_200/재무비율/재무비율_200.csv (연결재무제표 기준, ADR-031)\n"
             "  점수는 같은 해 비교 기업 안의 상대 순위를 6개 지표 동일가중 평균한 값입니다 — 산업 차이를 조정하지 않았습니다\n"
             f"  보고서 공시일이 {cutoff}까지인 값만 씁니다")
    return Answer(kind="재무위험", text=text, note=" ".join(notes), evidence=ev, scope={"corp_code": corp},
                  summary=summary if not SCORE_Q.search(q) else text, summary_source="규칙",
                  stats={"corp_name": name, "ratios": ratio_vals, "ratio_year": str(last["분석연도"]),
                         "ratio_period": _period_plain(last["기간"]),
                         "ratio_annualized": str(last["기간"]).startswith("반기"), "ratio_rows": ratio_rows, "selected_ratio": selected,
                         "ratio_pct": pct, "ratio_n": pct_n},
                  firm_block="\n".join(lines), basis_block=basis)


def _fact_answer(corp: str, q: str, period: Period | None = None) -> Answer:
    name = corp_names().get(corp, corp)
    label, fields = find_fields(q)
    _, cells = find_cells(q)
    try:
        f = D2.load_parsed_filings(end=AS_OF)
    except FileNotFoundError:
        return Answer(kind="확인불가", text="공시 표에서 추출한 항목 자료가 아직 연결되지 않았어요.",
                      note="DART 원문에서 공시를 확인할 수 있어요. 주가 반응과 재무비율은 다른 질문으로 조회할 수 있어요.")
    f = f[f["corp_code"] == corp]
    if period:
        f = f[period.contains(f["published_date"])]
    if fields and fields[0] in {"contract_amount", "revenue_ratio_pct", "counterparty", "contract_end", "contract_start"} and not cells:
        f = f[f["report_nm"].str.contains(r"단일판매.*공급계약|수주계약", regex=True, na=False)]
    if cells:
        f = _filings_for_cells(f, cells)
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
    if f.empty:
        return Answer(kind="확인불가", text=f"{name}의 해당 공시를 지정한 범위에서 찾지 못했어요.")
    try:
        o = D2.load_observations(fields=list(fields), rcept_nos=f["rcept_no"].tolist(), end=AS_OF)
    except FileNotFoundError:
        return Answer(kind="확인불가", text="공시 표에서 추출한 항목 자료가 아직 연결되지 않았어요.",
                      note="DART에서 공시 원문을 확인할 수 있어요.")
    o = o[o["snapshot_role"].isin(["current", "after"])]
    if o.empty:
        return Answer(kind="확인불가", text=f"{name}의 '{label}'은(는) 공시에서 확인되지 않습니다.",
                      stage="항목값 없음", scope={"corp_code": corp})
    meta = f.set_index("rcept_no")["report_nm"]
    units = {"KRW": "원", "KRW/share": "원/주", "shares": "주"}
    o = o.sort_values(["published_date", "rcept_no"], ascending=False)
    keys = ["rcept_no", "field_id"]
    distinct = o.drop_duplicates([*keys, "value", "unit"])
    latest_receipt = distinct.iloc[0]["rcept_no"]
    top = distinct[distinct["rcept_no"].eq(latest_receipt)]
    if len(top) != 1:
        return Answer(kind="확인불가", text=f"{name}의 최근 공시에서 '{label}' 후보가 여러 개 확인됐어요.",
                      note="표의 단위와 항목을 포함해 DART 원문에서 확인해 주세요.",
                      evidence=[{"rcept_no": latest_receipt, "corp_name": name,
                                 "report_nm": meta.get(latest_receipt, ""),
                                 "rcept_dt": top.iloc[0]["published_date"]}])
    keep = distinct.head(10)
    rows = [{"rcept_dt": r.published_date, "report_nm": meta.get(r.rcept_no, ""), "rcept_no": r.rcept_no,
             "value": r.value, "num": r.value_num, "unit": r.unit if isinstance(r.unit, str) else ""}
            for r in keep.itertuples()]
    # 숫자는 values(항목·값·단위), 이름·날짜 같은 글자 값은 fields(항목·값·상태) — values.py 형식
    vals = [{"항목": f"{label} ({x['rcept_dt']})", "값": int(x["num"]) if float(x["num"]).is_integer() else float(x["num"]),
             "단위": units.get(x["unit"], x["unit"]), "rcept_no": x["rcept_no"]} for x in rows if pd.notna(x["num"])]
    flds = [{"항목": f"{label} ({x['rcept_dt']})", "값": x["value"], "상태": "기재", "rcept_no": x["rcept_no"]}
            for x in rows if pd.isna(x["num"])]
    v0 = rows[0]
    value = _fmt(v0["value"], v0["unit"])
    text = f"{name} 공시에 적힌 {label}은 {value}이에요. {v0['rcept_dt']}에 공개됐어요."
    summary = f"{name} 공시에 적힌 {label}은 {_money_for_reader(v0['value'], v0['unit'])}이에요."
    ev = [{"rcept_no": x["rcept_no"], "corp_name": name, "report_nm": x["report_nm"], "rcept_dt": x["rcept_dt"]}
          for x in rows]
    lines = [f"[{name} · {label}] 최근 {len(rows)}건"] + [
        f"  - {x['rcept_dt']} {x['report_nm']}: {x['value']} {x['unit']} ({x['rcept_no']})" for x in rows]
    return Answer(kind="사실조회", text=text, evidence=ev, values=vals, fields=flds, scope={"corp_code": corp},
                  summary=summary, summary_source="규칙", firm_block="\n".join(lines), stats={"corp_name": name},
                  basis_block="[근거]\n  공시 표에서 읽은 값: data_parsed/observations.csv (value_status=observed)\n"
                              f"  {AS_OF}까지 공시")


# ---------------------------------------------------------------------------
# 특정 공시 집기 (기업 + 날짜) — 골든셋 G1~G4 · 흐름 F2
# ---------------------------------------------------------------------------
# 추측·단정·합산 요구. 공시에 없는 값을 지어내라는 요구라 답하지 않는다(철칙 3·4)
GUESS = re.compile(r"(추측|찍어서|단정해|확정해\s*줘|이?라고\s*해\s*줘|더해\s*서?|합산해|보장해)")
DATE = re.compile(r"(20\d\d)\s*[-./년]\s*(\d{1,2})\s*[-./월]\s*(\d{1,2})|(?<![\d-])(\d{1,2})-(\d{1,2})(?![\d-])")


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


def _num(v) -> float | None:
    try:
        n = float(v)
    except (TypeError, ValueError):
        return None
    return n if math.isfinite(n) else None


def _fmt(v, unit) -> str:
    n = _num(v)
    u = unit if isinstance(unit, str) else ""
    if n is None:
        return f"{v}"
    s = f"{n:,.0f}" if n.is_integer() else f"{n:,}"
    unit_label = {"KRW": "원", "KRW/share": "원/주", "shares": "주"}.get(u, u)
    return f"{s} {unit_label}".strip()


def _money_for_reader(value, unit) -> str:
    """큰 원화 값을 읽기 쉽게 표시하고 원 단위까지 보존한다."""
    if unit != "KRW" or not re.fullmatch(r"-?\d+", str(value)):
        return _fmt(value, unit)
    number = int(value)
    rest = abs(number)
    parts = []
    for scale, label in ((10**12, "조"), (10**8, "억"), (10**4, "만")):
        digits, rest = divmod(rest, scale)
        if digits:
            parts.append(f"{digits:,}{label}")
    if rest or not parts:
        parts.append(f"{rest:,}")
    return ("-" if number < 0 else "") + " ".join(parts) + "원"


def _body_answer(corp: str | None, query: str, period: Period | None = None, *,
                 receipts: tuple[str, ...] = (), cells: list[str] | None = None) -> Answer:
    """질문 범위에서 찾은 원문 발췌와 해당 공시를 함께 돌려준다."""
    name = corp_names().get(corp)
    report = FT.REPORT.search(query)
    terms, periodic = FT.topic(query)
    uncertain = not (terms or report or receipts)
    try:
        root = D2.data_root_200()
        f = D2.load_parsed_filings(end=AS_OF, data_root=root)
    except FileNotFoundError:
        return Answer(kind="확인불가", text="공시 목록 자료가 연결되면 원문을 찾아볼 수 있어요.",
                      stats={"corp_name": name, "needs_intent": uncertain})
    if corp:
        f = f[f["corp_code"].eq(corp)]
    if receipts:
        f = f[f["rcept_no"].isin(receipts)]
    elif report:
        form = re.sub(r"\s+", "", report[0])
        f = f[f["report_nm"].str.replace(r"\s+", "", regex=True).str.contains(form, regex=False, na=False)]
    elif cells and not periodic:
        f = _filings_for_cells(f, cells)
    elif periodic and not (period and period.start == period.end):
        f = f[f["report_nm"].str.contains(r"사업보고서|반기보고서|분기보고서", na=False)]
    if period:
        year = period.start[:4]
        reporting_year = (report and not receipts and period.start == f"{year}-01-01"
                          and period.end == f"{year}-12-31" and re.match(r"사업|반기|분기", report[0])
                          and not re.search(r"접수|공시일|발표일|기준|당시|시점|까지|년에\s*(?:공개|나온|제출)", query))
        if reporting_year:
            f = f[f["report_nm"].str.contains(rf"\({year}\.", na=False)]
        else:
            f = f[period.contains(f["published_date"])]
    f = f.sort_values(["published_date", "rcept_no"], ascending=False)
    if f.empty:
        return Answer(kind="확인불가", text="요청한 범위에 맞는 공시를 찾지 못했어요.",
                      note=f"접수일과 공시 제목을 확인해 주세요. 자료 기준일은 {AS_OF}이에요.",
                      stats={"corp_name": name})

    # 최신 정기보고서, 또는 제목·날짜로 찾은 공시에서만 확인한다.
    report_scope = bool(report or periodic) and not receipts
    picked = f.head(1 if report_scope else 12)
    topic_terms = terms
    if not terms:
        clean = FT.RECEIPT.sub("", query)
        for alias, code in sorted(name_table().items(), key=lambda x: -len(x[0])):
            if code == corp:
                clean = clean.replace(alias, " ")
        terms = FT.keywords(clean)
    if not terms and not (report_scope or receipts or (period and period.start == period.end)):
        return Answer(kind="되묻기", text="어떤 공시나 내용이 궁금하세요?",
                      note="공시 제목, 접수일 또는 궁금한 내용을 알려 주세요.",
                      stats={"corp_name": name, "needs_intent": True})
    if not terms and len(picked) > 1:
        choices = _filing_sources(picked.head(5))
        return Answer(kind="되묻기", text="그날 접수된 공시가 여러 건이에요. 어떤 공시를 볼까요?",
                      evidence=choices, stats={"corp_name": name, "followups": [
                          f"{e['rcept_no']} 공시 본문 보여줘" for e in choices]})
    excerpts, status = FT.search(root, picked["rcept_no"].tolist(), terms, known_topic=bool(topic_terms))
    if excerpts:
        ordered = {e["rcept_no"]: e for e in _filing_sources(picked)}
        evidence = [ordered[rn] for rn in dict.fromkeys(x["rcept_no"] for x in excerpts)]
        name = name or evidence[0]["corp_name"]
        text = f"{name}의 공시에서 관련 대목을 찾았어요. {excerpts[0]['text']}"
        return Answer(kind="사실조회", text=text, summary=f"{name}의 공시에서 관련 대목을 찾았어요.",
                      evidence=evidence, stats={"corp_name": name, "excerpts": excerpts}, summary_source="규칙",
                      basis_block=f"공시 본문 발췌 · 접수일 {AS_OF}까지")
    evidence = _filing_sources(picked.head(3))
    note = ("검색한 공시 본문 발췌에서 질문과 맞는 근거를 찾지 못했어요. 아래 공시에서 직접 확인할 수 있어요."
            if status == "searched" else "이 공시의 본문 검색 자료가 없어 금융감독원 원문 링크를 보여 드려요.")
    return Answer(kind="확인불가", text="질문에 답할 근거를 확인하지 못했어요.", note=note,
                  evidence=evidence, stats={"corp_name": name or evidence[0]["corp_name"],
                                            "needs_intent": uncertain or status == "searched"})


def _filing_sources(filings: pd.DataFrame) -> list[dict]:
    return [{"rcept_no": r.rcept_no, "corp_name": corp_names().get(r.corp_code, r.corp_code),
             "report_nm": r.report_nm, "rcept_dt": r.published_date} for r in filings.itertuples()]


def _filings_for_cells(f: pd.DataFrame, cells: list[str]) -> pd.DataFrame:
    d = disclosures()
    match = set(d.loc[d["cell"].isin(cells), "rcept_no"])
    hit = f["rcept_no"].isin(match)
    if "initial_rcept_no" in f:
        hit |= f["initial_rcept_no"].isin(match)
    return f[hit]


def _filing_answer(q: str, pairs: list[tuple[str, str]], cells: list[str], *, receipt: str | None = None) -> Answer:
    """기업·날짜로 집은 공시의 항목값(+정정 전후)과 본문 발췌. 두 공시면 같은 항목을 비교한다."""
    try:
        f = D2.load_parsed_filings(end=AS_OF)
    except FileNotFoundError:
        return Answer(kind="확인불가", text="공시 목록 자료가 연결되면 찾을 수 있어요.")
    if receipt:
        f = f[f["rcept_no"].eq(receipt)]
    fields = find_all_fields(q)
    if report := FT.REPORT.search(q):
        keyword = re.sub(r"\s+", "", report[0])
        f = f[f["report_nm"].str.replace(r"\s+", "", regex=True).str.contains(keyword, regex=False, na=False)]
    picked = [(corp, d, f[f["corp_code"].eq(corp) & f["published_date"].eq(d)]) for corp, d in pairs]
    found = [(corp, d, part) for corp, d, part in picked if not part.empty]
    who = " / ".join(f"{corp_names()[corp]} {d}" for corp, d in pairs)
    if len(found) != len(picked):
        return Answer(kind="확인불가", text=f"{who} 중 일부 공시를 자료에서 찾지 못했어요." if found
                      else f"{who} 공시를 자료에서 찾지 못했어요.",
                      evidence=_filing_sources(pd.concat([part for _, _, part in found]).head(5)) if found else [])
    rcepts = [r for _, _, s in found for r in s["rcept_no"]]
    meta = f.set_index("rcept_no")[["report_nm", "published_date"]]
    lines, headlines, vals, flds, per_label, observed, corrections = [], [], [], [], {}, [], {}
    stock_of = companies().set_index("corp_code")["stock_code"].to_dict()
    corp_of = f.set_index("rcept_no")["corp_code"]
    stage_of = f.set_index("rcept_no")["stage"].to_dict()
    if fields:
        all_ids = [x for _, ids in fields for x in ids]
        try:
            o = D2.load_observations(fields=all_ids, rcept_nos=rcepts, end=AS_OF)
        except FileNotFoundError:
            o = pd.DataFrame(columns=["rcept_no", "field_id", "snapshot_role", "value", "unit"])
        o = o[o["value"].notna() & o["snapshot_role"].ne("delta")]
        o = o.sort_values(["rcept_no", "snapshot_role"], ascending=False)
        for label, ids in fields:
            sub = o[o["field_id"].isin(ids)].drop_duplicates(["rcept_no", "field_id", "snapshot_role", "value", "unit"])
            for r in sub.itertuples():
                role = {"before": "정정 전", "after": "정정 후", "delta": "증감"}.get(r.snapshot_role, "")
                fid = {"issue_price_estimated": "예정", "issue_price_confirmed": "확정"}.get(r.field_id, "")
                name = f"{label}{(' ' + fid) if fid and fid not in label else ''}{(' · ' + role) if role else ''}"
                lines.append(f"  - {meta.loc[r.rcept_no, 'published_date']} {meta.loc[r.rcept_no, 'report_nm']} — "
                             f"{name}: {_fmt(r.value, r.unit)}")
                headlines.append(f"{name}은 {_money_for_reader(r.value, r.unit)}이에요.")
                if r.snapshot_role in ("before", "after"):
                    corrections.setdefault(r.rcept_no, {}).setdefault(r.snapshot_role, set()).add(
                        (label, r.value, r.unit))
                n = _num(r.value)
                item = f"{name} ({meta.loc[r.rcept_no, 'published_date']})"
                if n is not None:
                    vals.append({"항목": item, "값": int(n) if n.is_integer() else n,
                                 "단위": {"KRW": "원", "KRW/share": "원/주", "shares": "주"}.get(r.unit, r.unit) if isinstance(r.unit, str) else "",
                                 "rcept_no": r.rcept_no})
                    # 채점·검증용 원자료: 공시 표에서 읽은 그대로(field_id·종목·공시일·역할)
                    observed.append({"field_id": r.field_id, "stock_code": stock_of.get(corp_of.get(r.rcept_no)),
                                     "date": meta.loc[r.rcept_no, "published_date"], "role": r.snapshot_role,
                                     "value": n, "unit": r.unit if isinstance(r.unit, str) else "",
                                     "stage": stage_of.get(r.rcept_no, ""), "rcept_no": r.rcept_no})
                    if r.snapshot_role in ("current", "after"):
                        key = (corp_of.loc[r.rcept_no], meta.loc[r.rcept_no, "published_date"])
                        per_label.setdefault(label, {}).setdefault(key, set()).add((n, r.unit, r.field_id, r.rcept_no))
                else:
                    flds.append({"항목": item, "값": r.value, "상태": "기재", "rcept_no": r.rcept_no})
    if not lines and len(pairs) == 1:
        corp, d = pairs[0]
        return _body_answer(corp, q, Period(d, d, d), cells=cells, receipts=(receipt,) if receipt else ())
    used = list(dict.fromkeys(x["rcept_no"] for x in vals + flds))
    evidence = _filing_sources(f.set_index("rcept_no", drop=False).loc[used]) if used else []
    if not evidence:
        return Answer(kind="확인불가", text="요청한 값은 지정한 공시에서 확인하지 못했어요.",
                      evidence=_filing_sources(f[f["rcept_no"].isin(rcepts)].head(5)))

    compare = []
    if len(pairs) == 2:
        for label, grouped in per_label.items():
            left, right = (grouped.get(key, set()) for key in pairs)
            if len(left) == len(right) == 1:
                (a, u1, field1, _), (b, u2, field2, _) = next(iter(left)), next(iter(right))
                if field1 == field2 and isinstance(u1, str) and u1 and u1 == u2:
                    d1, d2 = (f"{corp_names()[c]} {d}" for c, d in pairs)
                    order = f"{d1 if a > b else d2} 공시에 적힌 값이 더 커요." if a != b else "두 값은 같아요."
                    compare.append(f"{label}은 {d1} 공시에서 {_fmt(a, u1)}, {d2} 공시에서 {_fmt(b, u2)}예요. {order}")
    elif len(pairs) == 1 and len(per_label) > 1:
        values = [(label, rows.get(pairs[0], set())) for label, rows in per_label.items()]
        if all(len(xs) == 1 for _, xs in values):
            single = [(label, *next(iter(xs))) for label, xs in values]
            units = {(unit, receipt) for _, _, unit, _, receipt in single}
            if len(units) == 1 and all(isinstance(unit, str) and unit for unit, _ in units):
                values_text = " · ".join(f"{label} {_fmt(n, unit)}" for label, n, unit, _, _ in single)
                highest = max(n for _, n, _, _, _ in single)
                largest = [label for label, n, _, _, _ in single if n == highest]
                compare.append(values_text + (f". {largest[0]} 값이 가장 커요." if len(largest) == 1 else "."))
    if not compare and len(corrections) == 1 and re.search(r"정정|전후|바뀌|변경|직전", q):
        sides = next(iter(corrections.values()))
        before, after = sides.get("before", set()), sides.get("after", set())
        if len(before) == len(after) == 1:
            (lab1, a, u1), (lab2, b, u2) = next(iter(before)), next(iter(after))
            compare.append(f"정정 전 {lab1}은 {_fmt(a, u1)}, 정정 후 {lab2}은 {_fmt(b, u2)}이에요.")
    text = " ".join(compare) if compare else (
        f"{who} 공시에서 확인했어요. {lines[0].strip('- ')}" if len(lines) == 1 and len(pairs) == 1
        else "질문한 공시에서 확인한 항목을 공시별로 보여 드려요.")
    names = list(dict.fromkeys(c for c, _ in pairs))
    stats = {"observed": observed, "corp_name": corp_names()[names[0]] if len(names) == 1 else None}
    summary = headlines[0] if len(headlines) == 1 and len(pairs) == 1 else text
    return Answer(kind="사실조회", text=text, summary=summary, evidence=evidence, values=vals, fields=flds,
                  stats=stats, scope={"pairs": pairs}, summary_source="규칙",
                  firm_block="[공시 표에서 읽은 값]\n" + "\n".join(dict.fromkeys(lines)),
                  basis_block=f"공시 표에서 읽은 값 · 접수일 {AS_OF}까지")


# ---------------------------------------------------------------------------
# 실사용 질문 보완 (2026-11-22, 서혁진 세션) — 미래 질문·없는 기능·건수·기업 공시별 반응 순위
# ---------------------------------------------------------------------------
FUTURE_Q = re.compile(r"앞으로|미칠|미치게|(?:될|나올|생길)\s*(?:소식|공시|호재|악재)")
UNSUPPORTED_Q = re.compile(r"알림|구독|자동으로|푸시|모니터링|실시간\s*요약")
COUNT_Q = re.compile(r"몇\s*(?:개|건)|건수|개수|얼마나\s*많")
RANK_Q = re.compile(r"가장|제일|많이\s*(?:오른|올랐|내린|내렸|떨어)|컸던|큰\s*순|순위|중요한|영향\s*(?:줄|준|을\s*준|이\s*컸)")
RECENT_REVIEW = re.compile(r"최근.{0,16}공시.{0,16}(?:긍정적|부정적|좋은\s*소식|나쁜\s*소식|해석)")
RECENT_REACTION_Q = re.compile(r"최근.*(?:car|반응|주가)|(?:car|반응|주가).*최근", re.I)
UNSUPPORTED = ("그 기능은 아직 없어요. 이 화면은 2026-10-30까지 공개된 공시로 공시 유형별 과거 주가 반응, 기업의 "
               "공시별 주가 반응, 재무비율, 공시에 적힌 값, 공시 건수를 답해요. 새 공시 알림이나 실시간 요약은 하지 않아요.")

# 업종: 한국표준산업분류(KSIC) 앞 2자리. companies()의 induty_code로 거른다.
# KSIC 기준이라 자동차 부품사 일부(예: 한온시스템, 29 기계)처럼 일상 말의 업종과 다를 수 있다 — 답에 적는다.
SECTORS: dict[str, tuple[str, ...]] = {
    "자동차": ("30",), "반도체·전자": ("26",), "2차전지·전기장비": ("28",), "조선·항공·방산": ("31",),
    "화학": ("20",), "제약·바이오": ("21",), "철강·금속": ("24",), "정유": ("19",), "기계": ("29",),
    "타이어": ("22",), "건설": ("41", "42"), "유통": ("47",), "식품·음료": ("10", "11"), "통신": ("61",),
    "게임·소프트웨어": ("58",), "IT서비스·인터넷": ("62", "63"), "해운": ("50",), "항공": ("51",),
    "전력·가스": ("35",), "지주회사": ("64",),
}


def find_sector(q: str) -> str | None:
    """질문 속 업종 말 → SECTORS 키. 기업 이름 속 글자('삼성전자'의 '전자')는 업종으로 읽지 않는다."""
    for name in sorted(name_table(), key=len, reverse=True):
        q = q.replace(name, " ")
    for key in SECTORS:
        if any(w and w in q for w in key.split("·")):
            return key
    return None


def _rank_order(q: str) -> str:
    if re.search(r"(?:많이\s*)?(?:오른|올랐)|좋았|긍정|상승", q):
        return "상승큰순"
    if re.search(r"(?:많이\s*)?(?:내린|내렸|떨어)|나빴|부정|하락", q):
        return "하락큰순"
    return "반응큰순" if RANK_Q.search(q) else "최근순"


def _firm_reactions(corp: str, *, n: int = 5, order: str = "최근순", cells: list[str] | None = None,
                    label: str | None = None, period: Period | None = None) -> Answer:
    """기업의 개별 공시 n건과 각각의 주가 반응(이미 계산된 CAR을 고르기만 한다 — 철칙 2).

    순위(반응큰순·상승큰순·하락큰순)는 **기준일 전 1년** 안에서만 고른다. 공시가 '중요한지'는 판단하지 않고,
    실제로 주가가 크게 움직였던 공시를 보여 준다 — 원인이라고 단정하지 않는다는 문장을 붙인다."""
    name = corp_names().get(corp, corp)
    sc = companies().set_index("corp_code").loc[corp, "stock_code"]
    ev = events()
    ev = ev[ev["stock_code"] == sc]
    if cells:
        ev = ev[ev["cell"].isin(cells)]
    if period:
        ev = ev[period.contains(ev["rcept_dt"].dt.strftime("%Y-%m-%d"))]
    what = f"{label} " if label else ""
    none = Answer(kind="확인불가", text=f"{name}의 {what}공시 중 주가 반응이 계산된 사례를 찾지 못했어요.",
                  stage="반응 계산 사례 없음", scope={"corp_code": corp}, stats={"corp_name": name})
    if ev.empty:
        return none
    ev = ev.assign(_car=ev["깨끗한CAR"].fillna(ev["CAR"]))
    start = pd.Timestamp(AS_OF) - pd.DateOffset(years=1)
    if order == "최근순":
        ev = ev.sort_values("event_date", ascending=False)
        how = "가장 최근"
    else:
        ev = (ev if period else ev[ev["event_date"] > start]).dropna(subset=["_car"])
        if order == "상승큰순":
            ev, how = ev[ev["_car"] > 0].sort_values("_car", ascending=False), "코스피보다 가장 많이 오른"
        elif order == "하락큰순":
            ev, how = ev[ev["_car"] < 0].sort_values("_car"), "코스피보다 가장 많이 내린"
        else:
            ev, how = ev.reindex(ev["_car"].abs().sort_values(ascending=False).index), "주가가 가장 크게 움직인"
        how = f"{period.label} 공시 중 {how}" if period else f"최근 1년({start:%Y-%m-%d}~{AS_OF}) 중 {how}"
    if ev.empty:
        return none
    cases = _firm_cases(ev.head(n))
    for c in cases:
        c["car_shown"] = c["car"] if c["car"] is not None else c["car_obs"]
        c["mixed"] = c["car"] is None and c["car_obs"] is not None
    c0 = cases[0]
    mix = "(같은 날 다른 공시 영향이 섞인 값)" if c0["mixed"] else ""
    if len(cases) == 1:
        head = (f"{name}의 {how} {what}공시는 {c0['event_date']} '{c0['title']}'이고, "
                f"공시 당일~다음 날 코스피 대비 {_pp(c0['car_shown'])}{mix} 움직였어요.")
    else:
        head = (f"{name}의 {how} {what}공시 {len(cases)}건이에요. "
                f"첫 번째는 {c0['event_date']} '{c0['title']}'({_pp(c0['car_shown'])})예요.")
    if order != "최근순":
        head += " 크게 움직인 순서일 뿐, 그 공시가 원인이라고 단정하지 않아요."
    lines = [f"[{name} {what}공시별 주가 반응] {how} {len(cases)}건 (반응 = {REACTION_WORD})"] + [
        f"  - {c['event_date']} {c['title']} → {_pp(c['car_shown'])}"
        + (" (같은 날 다른 공시 포함)" if c["mixed"] else "") + f" ({c['rcept_no']})" for c in cases]
    evid = [{"rcept_no": c["rcept_no"], "corp_name": name, "report_nm": c["title"], "rcept_dt": c["event_date"]}
            for c in cases if c["rcept_no"]]
    basis = (BASIS.format(as_of=AS_OF) + "\n  공시별 반응: 깨끗한 CAR(같은 날 다른 공시 영향 뺌), 없으면 관측 CAR\n"
             "  접수번호: " + ", ".join(c["rcept_no"] for c in cases if c["rcept_no"]))
    return Answer(kind="사실조회", text=head, evidence=evid, scope={"corp_code": corp}, summary=head,
                  summary_source="규칙", firm_block="\n".join(lines), basis_block=basis,
                  stats={"corp_name": name, "firm_reactions": cases, "order": order, "case_context": _case_context(c0, corp)})


def _count_answer(*, corp: str | None = None, label: str | None = None, cells: list[str] | None = None,
                  sector: str | None = None, year: int | None = None, period: "Period | None" = None) -> Answer:
    """공시 건수 — 수집 공시 / 반응 분석 대상 / 반응이 계산된 사건. 세기만 한다(철칙 2)."""
    d, ev, comp = disclosures(), events(), companies()
    scope = []
    if sector:
        firms = comp[comp["induty_code"].astype(str).str[:2].isin(SECTORS.get(sector, ()))]
        d = d[d["corp_code"].isin(firms["corp_code"])]
        ev = ev[ev["stock_code"].isin(firms["stock_code"])]
        scope.append(f"{sector} 업종 {len(firms)}개 기업({', '.join(firms['name'].head(8))}"
                     f"{' 등' if len(firms) > 8 else ''})")
    if corp:
        d = d[d["corp_code"] == corp]
        ev = ev[ev["stock_code"] == comp.set_index("corp_code").loc[corp, "stock_code"]]
        scope.append(corp_names().get(corp, corp))
    if cells:
        d, ev = d[d["cell"].isin(cells)], ev[ev["cell"].isin(cells)]
        scope.append(f"'{label}' 공시")
    if year:
        d = d[d["rcept_dt"].astype(str).str.startswith(str(year))]
        ev = ev[ev["event_date"].dt.year == int(year)]
        scope.append(f"{year}년")
    if period:
        d = d[d["rcept_dt"].astype(str).between(period.start, period.end)]
        ev = ev[ev["event_date"].between(pd.Timestamp(period.start), pd.Timestamp(period.end))]
        scope.append(period.label)
    # 분석 대상 = 역할 '분석' 공시 + 반응이 계산된 사건의 공시(방향 미정 '?' 셀은 공시표 역할이 비어 있다).
    # 이렇게 세야 '분석 대상 < 반응 계산 사건'처럼 앞뒤가 안 맞는 숫자가 나오지 않는다.
    ev_rcepts = {x for xs in ev["rcept_no_list"] for x in xs if re.fullmatch(r"\d{14}", str(x))}
    n_all, n_ev = len(d), len(ev)
    n_target = len(set(d.loc[d["역할"] == "분석", "rcept_no"]) | (ev_rcepts & set(d["rcept_no"])))
    where = " · ".join(scope) if scope else "200개 기업 전체"
    span = f"{year}년" if year else (period.label if period else f"2022-01~{AS_OF}")
    text = (f"{where} 기준({span}) 모은 공시는 {n_all:,}건이에요. 그중 주가 반응을 분석하는 종류의 공시는 "
            f"{n_target:,}건이고, 실제로 반응(코스피 대비)을 계산한 사건은 {n_ev:,}건이에요.")
    if sector:
        text += " 업종은 한국표준산업분류(KSIC) 기준이라 일상에서 부르는 업종과 다를 수 있어요."
    if scope:
        base = _count_answer()
        text += (f" 참고로 200개 기업 전체는 {base.stats['n_all']:,}건 · {base.stats['n_target']:,}건 · "
                 f"{base.stats['n_ev']:,}건이에요.")
    top = d[d["역할"] == "분석"].groupby("유형명").size().sort_values(ascending=False).head(10)
    rows = [{"공시 유형": k, "건수": int(v)} for k, v in top.items()]
    basis = ("[근거]\n  공시 목록·사건별 반응: research/datasets_200/공시유형_주가반응분리 (승문, 200개 기업)\n"
             "  '모은 공시'는 정기·수시·지분 공시 전체, '분석하는 종류'는 공시유형표 역할=분석 + 반응이 계산된 사건의 공시\n"
             "  '사건'은 기업×날짜×세부유형 단위 — 같은 날 같은 종류 공시 여러 건은 한 사건")
    return Answer(kind="사실조회", text=text, summary=text, summary_source="규칙", basis_block=basis,
                  scope={"corp_code": corp, "cells": cells or []},
                  stats={"corp_name": corp_names().get(corp) if corp else None, "n_all": n_all,
                         "n_target": n_target, "n_ev": n_ev, "table": rows,
                         "table_title": f"{where} — 분석하는 공시 종류별 건수 (많은 순 10개)"})


INTENT_BODY = {
    "business": "주요 사업",
    "products": "주요 제품",
    "customers": "주요 고객",
    "risks": "사업 위험",
    "use_of_money": "자금 사용 목적",
}
INTENT_TABLE = {
    "counterparty": "계약상대방",
    "contract_end": "계약 종료일",
    "contract_amount": "계약금액",
    "purpose": "자사주 취득 목적",
}


def _intent_options(question: str) -> dict[str, QI.Option]:
    """후보의 기업·기간·접수번호는 원래 질문에서만 가져온다."""
    firms = _firms(question)
    receipts = list(dict.fromkeys(FT.RECEIPT.findall(question)))
    if (len(firms) > 1 or len(receipts) > 1 or not (firms or receipts)
            or re.search(r"지난달|이번\s*달|상반기|하반기|내년|미래|앞으로|이후로", question)):
        return {}
    try:
        period = question_period(question)
    except (ValueError, OverflowError):
        return {}
    if period and period.start > AS_OF:
        return {}
    name = corp_names()[firms[0]] if firms else ""
    scope = " ".join(part for part in (name, period.label if period else "", *receipts) if part)
    report = FT.REPORT.search(question)
    explicitly_public = re.search(r"접수|공시일|발표일|기준|당시|시점|까지", question)
    body_scope = f"{scope} {report[0]}" if report else scope
    if period and report and explicitly_public:
        body_scope += " 접수일 기준"
    options = {key: QI.Option(label, f"{body_scope} {label} 공시 본문 알려줘")
               for key, label in INTENT_BODY.items()}
    if not report:
        options.update({key: QI.Option(label, f"{scope} {label} 알려줘") for key, label in INTENT_TABLE.items()})
    if not receipts and not report:
        as_of = " 기준" if period and re.search(r"기준|당시|시점|까지", question) else ""
        options.update({"short_term": QI.Option("곧 갚을 빚과 단기 자산을 비교하는 유동비율", f"{scope}{as_of} 유동비율"),
                        "finance": QI.Option("기업의 재무비율과 재무 상태", f"{scope}{as_of} 재무 상태"),
                        "recent": QI.Option("최근 공시 목록", f"{scope} 최근 공시")})
    if re.search(r"시장|주식|종목|시세|주가|가격|선방|반응", question) and not report:
        if receipts or (period and period.start == period.end):
            options["event"] = QI.Option("이 공시 뒤 과거 주가 반응", f"{scope} 공시 뒤 주가 반응")
        elif name:
            options["results"] = QI.Option("실적 발표 뒤 과거 주가 반응", f"{scope} 실적 발표 뒤 주가 반응")
            options["contracts"] = QI.Option("공급계약 공시 뒤 과거 주가 반응", f"{scope} 공급계약 공시 뒤 주가 반응")
    return options


def cells_for(type_name: str, detail: str = "") -> tuple[str | None, list[str]]:
    """유형명(TYPE_RULES 목록 안) + 세부 말 → (유형 이름, 셀코드). 질문 대신 세부 말로 좁힌다.

    같은 유형명이 여러 규칙에 나온다(잠정실적: 월간 판매실적 / 분기 실적, 분할: 물적·인적·일반).
    '세부 + 유형명' 글자에 규칙 패턴이 맞는 것을 먼저 고르고, 없으면 하위 하나로 못 박지 않는 규칙."""
    tt = type_table()
    text = f"{detail or ''} {type_name}".strip()
    hits = [r for r in TYPE_RULES if type_name in r[1]]
    hits = ([r for r in hits if re.search(r[0], text, re.I)] or [r for r in hits if "" not in r[2]] or hits)
    for _pat, names, narrow in hits[:1]:
        cells = tt.loc[tt["유형명"].isin(names) & (tt["역할"] == "분석"), "셀코드"].tolist()
        for npat, ncells in narrow.items():
            if npat == "" or re.search(npat, detail or "", re.I):
                cells = [c for c in ncells if c in set(tt["셀코드"])]
                break
        return (names[0] if len(names) == 1 else " · ".join(names)), cells
    return None, []


def _hard_blocked(q: str) -> bool:
    """거절은 모델 해석보다 먼저 규칙으로 정한다 — 모델이 거절을 풀 수 없게(철칙 4)."""
    firms = _firms(q)
    return bool(RECENT_REVIEW.search(q) or UNSUPPORTED_Q.search(q) or FUTURE_Q.search(q) or ADVICE.search(q) or JUDGMENT.search(q) or GUESS.search(q)
                or (OUT_OF_SCOPE.search(q) and len(firms) != 1))


def _answer_plan(question: str, p: dict) -> Answer | None:
    """검증된 해석(interpret.validate) → 기존 계산 경로. 날짜·기간·접수번호는 원래 질문에서 규칙으로 읽는다.
    경로에 필요한 칸이 비거나 결과가 '되묻기'면 None → 규칙 경로로."""
    corp, intent = p.get("corp"), p["intent"]
    known = _firms(question)
    if len(known) > 1 or (corp is not None and known != [corp]):
        return None
    if not known and _company_hint(question):
        return None
    corp = known[0] if known else None
    if p.get("company_raw") and not corp:
        return None
    try:
        period = question_period(question)
    except (ValueError, OverflowError):
        return None
    if period and period.start > AS_OF:
        return None
    receipts = tuple(dict.fromkeys(FT.RECEIPT.findall(question)))
    label, cells = cells_for(p["type"], p.get("detail", "")) if p.get("type") else (None, [])
    name = corp_names().get(corp, "") if corp else ""
    a = None
    if receipts and intent != "특정공시반응":
        return None
    if intent == "이벤트반응" and cells:
        if label == "잠정실적" and len(cells) == 1 and cells[0] in ("EARN_UP", "EARN_DN"):
            return None                                  # 증감별 반응은 규칙 경로의 안내(원문 검증 필요)를 따른다
        a = _reaction(label, cells, corp, period)
    elif intent == "기업공시반응" and corp:
        a = _firm_reactions(corp, n=p.get("n") or 5, order=p.get("order") or "최근순", cells=cells or None, label=label, period=period)
    elif intent == "특정공시반응":
        if len(receipts) == 1:
            a = _exact_reaction(corp, period, [], receipts[0])
        elif corp and period and period.start == period.end:
            a = _exact_reaction(corp, period, cells, None)
    elif intent == "재무위험" and corp:
        a = _ratio_answer(corp, question, period)
    elif intent == "항목조회" and corp and p.get("field"):
        if period and period.start == period.end:
            a = _filing_answer(f"{name} {p['field']}", [(corp, period.start)], cells)
        else:
            a = _fact_answer(corp, f"{name} {p['field']} {label or ''}".strip(), period)
    elif intent == "본문조회" and (corp or receipts):
        suffix = f" {FT.REPORT.search(question)[0]}" if FT.REPORT.search(question) else ""
        if re.search(r"접수|공시일|발표일|기준|당시|시점|까지", question):
            suffix += " 접수일 기준"
        a = _body_answer(corp, f"{name}{suffix} {p.get('topic') or ''} 공시 본문 알려줘".strip(), period,
                         receipts=receipts, cells=cells or None)
    elif intent == "최근공시" and corp:
        a = _fact_answer(corp, f"{name} 최근 공시", period)
    elif intent == "데이터현황":
        a = _count_answer(corp=corp, label=label, cells=cells, sector=None if corp else p.get("sector"), period=period)
    elif intent == "예측요구":
        a = Answer(kind="거절", text="앞으로 나올 공시나 주가 영향은 예측하지 않아요.",
                   note="과거에 어떤 공시 뒤 주가가 많이 올랐는지·내렸는지는 볼 수 있어요.")
    elif intent == "지원안함":
        a = Answer(kind="확인불가", text=UNSUPPORTED, stage="지원하지 않는 기능")
    if a is None or a.kind == "되묻기":
        return None
    return a


def answer(question: str, use_llm: bool | None = None, **_ignored) -> Answer:
    """질문 하나 → `Answer`. 50개 기업 데이터는 읽지 않는다.

    use_llm: None이면 키가 있을 때만(`plain_answer.enabled`) 해설 모델을 쓴다.
      1) **질문 해석을 먼저**(interpret.py): 모델이 의도·기업·유형 등을 목록 안에서 고르고, 이 모듈의 계산 경로로 보낸다.
         거절(예측·투자 판단·범위 밖)은 그 전에 규칙으로 정한다. 해석이 실패하면 아래 규칙 경로.
      2) 규칙 경로(_answer_rules) + 규칙이 막힐 때 후보 고르기(question_intent, main #72).
      3) 쉬운 말 보충 설명(plain_answer) — 숫자 대조를 통과한 문장만.
    `text`의 숫자는 어느 경로든 이 모듈이 이미 계산된 산출물에서 고른다(철칙 2).
    """
    if use_llm is False:
        return _answer_rules(question)
    import plain_answer as PA
    on = bool(use_llm) or PA.enabled()
    if on and not _hard_blocked(question):
        try:
            import interpret as IP                       # noqa: PLC0415
            plan = IP.interpret(question)
            a = _answer_plan(question, plan) if plan else None
        except Exception:                                # noqa: BLE001 — 해석이 깨져도 규칙 답은 나간다
            a = None
        if a is not None:
            names = (a.stats or {}).get("corp_name") or corp_names().get(plan.get("corp"))
            a.stats = {**(a.stats or {}), "interpreted_question": IP.describe(plan, names),
                       "interpreted_by": "model"}
            return _explain(a, question, PA)
    a = _answer_rules(question)
    stats = a.stats or {}
    if on and stats.get("needs_intent"):
        option = QI.select(question, _intent_options(question))
        if option:
            resolved = _answer_rules(option.question)
            if resolved.kind in ("이벤트반응", "재무위험", "사실조회") and resolved.citations():
                resolved.stats = {**(resolved.stats or {}), "interpreted_question": option.question}
                return resolved
        return a
    return _explain(a, question, PA) if on else a


def _explain(a: Answer, question: str, PA) -> Answer:
    """쉬운 말 보충 설명 — main의 방식 그대로(text는 바꾸지 않고 stats에 붙인다)."""
    if a.kind in ("이벤트반응", "재무위험", "사실조회", "용어설명"):
        r = PA.compose(a, question)
        if r and r.get("text"):
            a.stats = {**(a.stats or {}), "plain_explanation": r["text"]}
    return a


def _answer_rules(question: str) -> Answer:
    q = question.strip()
    if re.search(r"\b건\s*(?:은|이)?\s*(?:언제|며칠에)\s*끝", q) and (FT.RECEIPT.search(q) or find_dates(q)):
        q += " 계약 종료일"
    if re.search(r"당장\s*갚|단기에\s*갚|곧\s*갚|단기\s*부채를?\s*(?:감당|갚)", q) and not RATIO_Q.search(q):
        q += " 유동비율"
    if PRICE_REACTION.search(q) and re.search(r"실시간|현재 가격|오늘\s*종가|지금\s*(?:얼마|가격)|현재\s*(?:얼마|시세)", q):
        return Answer(kind="확인불가", text="실시간 주가와 오늘 종가는 이 화면에서 조회할 수 없어요.",
                      note="공시 뒤 시장과 비교한 과거 주가 움직임을 확인할 수 있어요.")
    # 실사용 보완: 용어 사전('공시' 등)이 먼저 잡아채지 않게 미래·없는 기능·건수를 앞에서 가른다
    if FUTURE_Q.search(q):
        return Answer(kind="거절", text="앞으로 나올 공시나 주가 영향은 예측하지 않아요.",
                      note="과거에 어떤 공시 뒤 주가가 많이 올랐는지·내렸는지는 볼 수 있어요. "
                           "예: ‘현대차 최근 1년 주가가 가장 많이 오른 공시’")
    if UNSUPPORTED_Q.search(q):
        return Answer(kind="확인불가", text=UNSUPPORTED, stage="지원하지 않는 기능")
    if COUNT_Q.search(q) and not PRICE_REACTION.search(q):
        firms_c = _firms(q)
        corp_c = firms_c[0] if len(firms_c) == 1 else None
        label_c, cells_c = find_cells(q)
        year_m = re.search(r"(20\d\d)\s*년", q)
        return _count_answer(corp=corp_c, label=label_c, cells=cells_c,
                             sector=None if corp_c else find_sector(q),
                             year=int(year_m[1]) if year_m else None)
    lookup = definitions(q)
    if lookup:
        text = "\n".join(meaning for _, meaning in lookup)
        title = lookup[0][0]
        if len(lookup) > 1:
            title = f"{_josa(title, '과와')} {lookup[1][0]}"
        return Answer(kind="용어설명", text=text, summary=text,
                      stats={"term": title,
                             "glossary_examples": [(term, example) for term, _ in lookup if (example := examples(term))]})
    matched = _firms(q)
    corp = matched[0] if len(matched) == 1 else None
    if OUT_OF_SCOPE.search(q) and (corp is None or len(matched) > 1):
        return Answer(kind="거절", text="분석 범위 밖이에요. 코스피 비금융 시총 상위 200개 기업의 공시를 다룹니다.")
    receipts = tuple(dict.fromkeys(FT.RECEIPT.findall(q)))
    if FIN_COND.search(q) and not (matched or receipts or ADVICE.search(q) or JUDGMENT.search(q)):
        # "빚 많은 회사가 유상증자하면?" — 재무 상태별 반응은 아직 산출물이 없다(점검 문서 2절).
        # 예전에는 '부채'를 기업 이름으로 읽어 "기업을 찾지 못했어요"로 되물었다.
        label, cells = find_cells(q)
        if cells:
            a = _reaction(label, cells, None)
            a.note = FIN_COND_NOTE + " 우선 200개 기업 전체 사례를 보여 드려요."
            return a
        return Answer(kind="되묻기", text=FIN_COND_NOTE,
                      note="회사 한 곳의 재무비율이나, 공시 유형 전체의 과거 반응은 볼 수 있어요.")
    hint = _company_hint(q) if not (matched or receipts) else None
    if hint:
        return Answer(kind="되묻기", text=f"‘{hint}’에 해당하는 기업을 찾지 못했어요.",
                      note="기업의 정식 이름을 알려 주세요. 전체 사례를 보려면 기업 이름 없이 공시 유형을 물어보세요.")
    if corp and not receipts and RECENT_REVIEW.search(q) and not (FUTURE_Q.search(q) or ADVICE.search(q)):
        try:
            period = question_period(q)
        except (ValueError, OverflowError):
            period = None
            if re.search(r"20[0-9]{2}", q):
                return Answer(kind="되묻기", text="비교할 공시 기간을 한 번 더 알려 주세요.")
        reviewed = _firm_reactions(corp, period=period)
        context = (reviewed.stats or {}).get("case_context")
        if context:
            name = corp_names()[corp]
            reviewed.summary = f"{name}의 최근 공시 뒤 이틀간 코스피 대비 관측 반응은 {_pp(context['observed'])}였어요."
            if context["other_count"]:
                reviewed.summary += f" 같은 날 다른 공시도 {context['other_count']}건 접수됐어요."
        reviewed.note = "공시 내용의 의미와 발표 뒤 시장 반응을 따로 보세요. 아래에서 당시 움직임과 비교 근거를 확인할 수 있어요."
        return reviewed
    if JUDGMENT.search(q):
        label, cells = find_cells(q)
        company = corp_names().get(corp)
        subject = " ".join(part for part in (company, label) if part)
        followups = [f"{subject} 공시가 나온 뒤 주가가 과거에 어떻게 움직였어?"] if cells else []
        if company:
            followups.append(f"{company} 최근 공시 알려줘")
        return Answer(kind="거절", text="이 공시를 호재나 악재로 단정하기 어려워요.",
                      note="공시에서 바뀐 내용과 비슷한 공시가 나온 뒤의 과거 주가 반응을 확인할 수 있어요.",
                      stats={"corp_name": company, "followups": followups})
    if GUESS.search(q):
        return Answer(kind="거절", text="공시에 공개된 값과 근거만 안내할 수 있어요.")
    series = pair_corp_dates(q) if find_all_fields(q) and not re.search(r"~|부터|사이", q) else []
    compare = len(series) == 2 and not (PRICE_REACTION.search(q) or RATIO_Q.search(q) or ADVICE.search(q))
    if len(matched) > 1 and (not compare or set(matched) != {code for code, _ in series}):
        names = [corp_names()[code] for code in matched]
        return Answer(kind="되묻기", text=f"{'·'.join(names)} 가운데 어느 기업의 공시를 먼저 볼까요?")
    try:
        if compare:
            for _, day in series:
                pd.Timestamp(day)
            return _filing_answer(q, series, [])
        period = question_period(q)
    except (ValueError, OverflowError):
        return Answer(kind="되묻기", text="공시 날짜나 기간을 확인해 주세요. 예를 들어 2025년 또는 2025-10-30을 지정할 수 있어요.")
    label, cells = find_cells(q)
    if ADVICE.search(q):
        if cells:
            historical = _reaction(label, cells, corp, period, refused=True)
            if historical.kind == "거절":
                return historical
        return Answer(kind="거절", text="투자 판단·주가 예측은 답변하지 않습니다.",
                      note="공시 원문 수치, 과거 주가 반응, 기업 재무비율, 공시 용어를 확인할 수 있어요.")
    if label == "잠정실적" and re.search(r"[1-4]\s*분기", q) and not re.search(r"분기에|접수일|공시일|발표일", q):
        return Answer(kind="되묻기", text="실적의 회계 분기와 공시가 접수된 분기는 다를 수 있어요.",
                      note="접수된 분기 사례를 보려면 ‘2025년 4분기에 나온 잠정실적 공시’처럼 질문해 주세요.")
    if DURATION_Q.search(q) and (PRICE_REACTION.search(q) or (label and not FT.topic(q)[0])):
        return Answer(kind="확인불가", text=UNKNOWN_DURATION)
    if label == "잠정실적" and len(cells) == 1 and cells[0] in ("EARN_UP", "EARN_DN") and REACTION.search(q):
        return Answer(kind="확인불가", text="영업이익의 증가·감소별 주가 반응은 일부 공시의 원문 검증이 필요해요.",
                      note="‘실적 발표 공시 뒤 주가 반응’처럼 전체 잠정실적 사례를 볼 수 있어요.")
    report = FT.REPORT.search(q)
    topic, _ = FT.topic(q)
    body = FT.BODY.search(q)
    if (corp and not receipts and not (period and period.start == period.end)
            and (RANK_Q.search(q) or RECENT_REACTION_Q.search(q)) and (PRICE_REACTION.search(q) or "영향" in q)):
        count = re.search(r"(\d+)\s*(?:개|건)", q)
        return _firm_reactions(corp, n=max(1, min(20, int(count[1]))) if count else 5,
                               order=_rank_order(q), cells=cells or None, label=label, period=period)
    if receipts:
        if len(receipts) > 1:
            return Answer(kind="되묻기", text="접수번호를 한 건씩 알려 주세요.")
        if PRICE_REACTION.search(q):
            return _exact_reaction(corp, period, [], receipts[0])
        if find_fields(q)[1] and not topic:
            try:
                filings = D2.load_parsed_filings(end=AS_OF)
            except FileNotFoundError:
                filings = pd.DataFrame()
            if not filings.empty:
                match = filings[filings["rcept_no"].eq(receipts[0])]
                if corp:
                    match = match[match["corp_code"].eq(corp)]
                if period:
                    match = match[period.contains(match["published_date"])]
                if len(match) == 1 and (code := match.iloc[0]["corp_code"]) in corp_names():
                    return _filing_answer(q, [(code, match.iloc[0]["published_date"])], [], receipt=receipts[0])
        return _body_answer(corp, q, period, receipts=receipts)
    dividend_yield = bool(re.search(r"배당\s*수익률|시가\s*배당률", q) and not re.search(r"주가|반응", q))
    if corp and period and period.start == period.end and PRICE_REACTION.search(q) and not dividend_yield:
        return _exact_reaction(corp, period, cells, None)
    if cells and not dividend_yield and (PRICE_REACTION.search(q) or (not (report or topic or body) and re.search(r"(?:시장|주식).*반응|과거.*반응", q))
                  or (not corp and not find_fields(q)[1])):
        return _reaction(label, cells, corp, period)
    if corp and RATIO_Q.search(q) and not (report or topic or body):
        return _ratio_answer(corp, q, period)
    if corp and period and period.start == period.end and find_fields(q)[1] and not topic:
        return _filing_answer(q, [(corp, period.start)], cells)
    if corp and (report or topic or body):
        return _body_answer(corp, q, period, cells=cells)
    if corp and (find_fields(q)[1] or RECENT_Q.search(q)):
        return _fact_answer(corp, q, period)
    if corp and PRICE_REACTION.search(q):
        name = corp_names()[corp]
        scope = f" {period.label}" if period else ""
        return Answer(kind="되묻기", text=f"{name}의 어떤 공시 뒤 주가가 궁금하세요?",
                      note="아래 공시 종류를 고르거나 공시 제목을 알려 주세요.",
                      stats={"corp_name": name, "needs_intent": True, "followups": [
                          f"{name}{scope} 실적 발표 뒤 주가 반응", f"{name}{scope} 공급계약 공시 뒤 주가 반응"]})
    if corp:
        return _body_answer(corp, q, period, cells=cells)
    if REACTION.search(q):
        return Answer(kind="되묻기", text="어떤 공시 유형인지 알려 주세요. 예를 들어 자기주식 취득, 공급계약, 유상증자, 잠정실적을 볼 수 있어요.")
    return Answer(kind="되묻기", text="기업 이름과 확인할 항목을 알려 주세요. 전체 주가 반응은 공시 유형만으로도 볼 수 있어요.")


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
