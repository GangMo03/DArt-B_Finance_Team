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
    r"주가\s*전망|앞으로|미칠|미치게|(?:될|나올|생길)\s*(?:소식|공시|호재|악재)|추천|목표\s*주가|얼마까지|수익\s*날|보장|급등|"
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

# 업종: 한국표준산업분류(KSIC) 앞 2자리 → 질문 말. companies()의 induty_code로 거른다.
# KSIC 기준이라 자동차 부품사 일부(예: 한온시스템, 29 기계)처럼 일상 말의 업종과 다를 수 있다 — 답에 적는다.
SECTORS: dict[str, tuple[str, ...]] = {
    "자동차": ("30",), "반도체·전자": ("26",), "2차전지·전기장비": ("28",), "조선·항공·방산": ("31",),
    "화학": ("20",), "제약·바이오": ("21",), "철강·금속": ("24",), "정유": ("19",), "기계": ("29",),
    "타이어": ("22",), "건설": ("41", "42"), "유통": ("47",), "식품·음료": ("10", "11"), "통신": ("61",),
    "게임·소프트웨어": ("58",), "IT서비스·인터넷": ("62", "63"), "해운": ("50",), "항공": ("51",),
    "전력·가스": ("35",), "지주회사": ("64",),
}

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


COUNT_Q = re.compile(r"몇\s*(?:개|건)|건수|개수|얼마나\s*많")


def find_sector(q: str) -> str | None:
    """질문 속 업종 말 → SECTORS 키. '반도체·전자'는 '반도체'·'전자' 어느 쪽으로도 찾는다."""
    for key in SECTORS:
        if any(w and w in q for w in key.split("·")):
            return key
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
        out.append({"event_date": f"{r['event_date']:%Y-%m-%d}", "title": _title_short(r.get("title") or r["cell"]),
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
        out.append({"desc": _short(r["desc"]) or r["desc"], "n": r.get("n"), "n_cases": int(len(x)),
                    "median": float(x.median()) if show else None,
                    "pos_pct": round(float((x > 0).mean()) * 100) if show else None,
                    "effect": r.get("effect") if lvl in (1, 2) else None,
                    "verdict": (_sig_plain(r["sig"]) if lvl == 1 else
                                "사례가 적어 참고만" if lvl == 2 else "검증 미통과 — 숫자를 쓰지 않음" if lvl == 3
                                else "사례가 적어 숫자를 쓰지 않음"),
                    "usable": lvl == 1, "sig": r.get("sig")})
    return out


def _overall_sentence(label: str, usable: list[dict], firm_first: bool) -> str:
    """전체 200개 기업 기준 한두 문장. 기업 질문이면 '참고로'로 시작해 기업 통계와 헷갈리지 않게 한다."""
    if not usable:
        return ""
    parts = [f"'{_short(r['desc'])}' 공시는 평균 {_pc(r['effect'])}({r['n']:,}건, {_sig_plain(r['sig'])})"
             for r in sorted(usable, key=lambda r: -r["n"])]
    head = "참고로 200개 기업 전체로 넓혀 보면 " if firm_first else (f"200개 기업의 과거 '{label}' 공시 뒤 이틀 동안 "
                                                                    "주가가 코스피 지수와 비교해 어땠는지 보면 ")
    return head + ", ".join(parts) + "였습니다."


def _firm_sentence(name: str, label: str, fs: dict) -> str:
    s = (f"{_josa(name, '이가')} {label} 공시를 낸 {fs['n']}번 중, 공시 직후 이틀 동안 주가가 코스피보다 더 오른 때는 "
         f"{fs['up']}번, 덜 오르거나 내린 때는 {fs['down']}번이었습니다(가운데 값 {_pc(fs['median'])}).")
    if "earn_up" in fs or "earn_dn" in fs:
        bits = []
        if "earn_up" in fs:
            g = fs["earn_up"]
            bits.append(f"영업이익이 늘었다고 발표한 {g['n']}번은 가운데 값 {_pc(g['median'])}")
        if "earn_dn" in fs:
            g = fs["earn_dn"]
            bits.append(f"줄었다고 발표한 {g['n']}번은 {_pc(g['median'])}")
        s += " " + ", ".join(bits) + "였습니다."
    if fs["n"] < 30:
        s += f" 다만 {fs['n']}번뿐이라 '{_josa(name, '은는')} 보통 이렇다'고 단정하기는 어렵습니다."
    return s


def _firm_takeaway(name: str, label: str, fs: dict) -> str:
    """화면 맨 위 결론 1~2문장 — **해석만**. 개별 숫자는 바로 아래 카드가 보여 주므로 되풀이하지 않는다.

    방향 말은 사전에 정한 규칙으로만 고른다(가운데 값의 부호 비교). 사례가 30번 미만이면 '우연일 수 있다'를 붙인다."""
    n, up, down = fs["n"], fs["up"], fs["down"]
    lean = ("덜 오르거나 내린 경우가 더 많았습니다" if down > up else
            "더 오른 경우가 더 많았습니다" if up > down else "오른 날과 아닌 날이 반반이었습니다")
    s1 = f"{name}의 {label} 공시 {n}번 중 코스피보다 더 오른 날은 {up}번({fs['up_pct']}%)으로, {lean}."
    gu, gd = fs.get("earn_up"), fs.get("earn_dn")
    if not (gu and gd):
        return s1
    small = n < 30
    if gu["median"] > 0 > gd["median"]:
        s2 = "영업이익이 늘었을 때는 플러스, 줄었을 때는 마이너스로 반응 방향이 갈렸습니다"
    elif gu["median"] < 0 < gd["median"]:
        s2 = "오히려 영업이익이 늘었을 때 마이너스, 줄었을 때 플러스여서 실적 방향과 주가 반응이 엇갈렸습니다"
    else:
        s2 = "영업이익이 늘었을 때와 줄었을 때의 반응 방향은 갈리지 않았습니다"
    return s1 + " " + s2 + (" — 사례가 적어 우연일 수도 있습니다." if small else ".")


def _reaction(q: str, label: str, cells: list[str], corp: str | None, refused: bool = False) -> Answer:
    ev = events()
    ev = ev[ev["cell"].isin(cells)]
    lines, rows = _cell_lines(cells)
    dist = _dist(ev)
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
    if overall:
        sents.append(overall)
    elif dist["n_calc"]:
        sents.append(f"200개 기업의 과거 '{label}' 공시 {dist['n_calc']:,}건이 있지만, 검증을 통과한 평균이 없어 "
                     "'보통 이렇다'고 말하지 않습니다.")
    else:
        sents.append(f"'{label}' 공시의 과거 사례가 데이터에서 확인되지 않습니다.")
    text = " ".join(sents)
    # 화면 맨 위는 짧은 해석만(기업 질문). 숫자를 다 적은 `text`는 채점·터미널용으로 그대로 둔다
    summary = _firm_takeaway(corp_name, label, fs) if firm_first else text
    if refused:
        text = "투자 판단·주가 예측은 답변하지 않습니다. 대신 과거 사례가 어땠는지 보여 드립니다. " + text

    # ── 터미널용 블록 (화면은 stats를 읽어 따로 그린다) ────────────────────────────────
    firm_block = ""
    if corp and not cases:
        firm_block = f"[{corp_name}의 {label} 공시 사례]\n  0건 — 200개 기업 전체 사례로 대신 보여 드립니다."
    elif cases:
        fl = [f"[{corp_name}의 {label} 공시 {fs['n']}건 한눈에] 오른 때 {fs['up']}번 · 덜 오르거나 내린 때 "
              f"{fs['down']}번 · 가운데 값 {_pc(fs['median'])}",
              f"  (반응 = {REACTION_WORD}. 같은 날 나온 다른 공시 영향은 뺐습니다)"]
        for c in cases:
            earn = f" · {c['earn_text']}" if c["earn_text"] else ""
            fl.append(f"  - {c['event_date']} {c['title']}{earn} → 반응 {_pc(c['car'])}")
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
    basis = BASIS.format(as_of=AS_OF)
    if cases:
        basis += f"\n  {corp_name} 사례 접수번호: " + ", ".join(c["rcept_no"] for c in cases if c["rcept_no"])
        if any(c["earn_label"] for c in cases):
            basis += ("\n  영업이익 증감: 잠정실적 본문 표의 당기·전년동기 금액(본문_방향판정_200기업.csv). "
                      "전년동기 칸을 증감률로 읽은 공시는 같은 기업 1년 전 공시의 당기 금액으로 보완")
    basis += "\n  대표 사례 접수번호: " + ", ".join(r["rcept_no"] for r in rep if r["rcept_no"])
    stats = {"category": label, "cells": cells, "window": "0_1", "corp_name": corp_name,
             "representative": rep, "cell_rows": _cell_plain(rows, ev), "overall_sentence": overall,
             "firm_cases": cases, "firm_summary": fs, **dist}
    if fs:
        stats["firm_n"] = fs["n"]
    return Answer(kind="거절" if refused else "이벤트반응", text=text, evidence=evid, stats=stats,
                  scope={"corp_code": corp, "cells": cells}, summary=summary, summary_source="규칙",
                  stats_block=stats_block, firm_block=firm_block, direction_block="", basis_block=basis)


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
    # 화면용 표 — firm_block과 같은 값을 행 단위로 (계산 없음, 표시만)
    ratio_rows = [{"기간": f"{x['분석연도']} {_period(x['기간'])}", "공시일": str(x["available_from"]),
                   **{c: (round(float(x[c]), 1) if pd.notna(x[c]) else None) for c in RATIO_COLS},
                   "위험점수": (round(float(x["재무위험상대점수"]), 1) if pd.notna(x["재무위험상대점수"]) else None),
                   "접수번호": str(x["rcept_no"])} for _, x in r.iterrows()]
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
                  stats={"corp_name": name, "ratios": ratio_vals, "ratio_year": str(last["분석연도"]),
                         "ratio_period": _period(last["기간"]), "ratio_rows": ratio_rows},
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


def _firm_reactions(corp: str, *, n: int = 5, order: str = "최근순", cells: list[str] | None = None,
                    label: str | None = None) -> Answer:
    """기업의 개별 공시 n건과 각각의 주가 반응(이미 계산된 CAR을 고르기만 한다 — 철칙 2).

    '반응큰순'은 **기준일 전 1년** 안에서 반응 절댓값이 큰 순이다. 공시가 '중요한지'는 판단하지 않고,
    실제로 주가가 크게 움직였던 공시를 보여 준다는 뜻을 문장에 적는다."""
    name = corp_names().get(corp, corp)
    sc = companies().set_index("corp_code").loc[corp, "stock_code"]
    ev = events()
    ev = ev[ev["stock_code"] == sc]
    if cells:
        ev = ev[ev["cell"].isin(cells)]
    what = f"{label} " if label else ""
    if ev.empty:
        return Answer(kind="확인불가", text=f"{name}의 {what}공시 중 주가 반응이 계산된 사례가 {AS_OF} 기준 확인되지 않습니다.",
                      stage="반응 계산 사례 없음", scope={"corp_code": corp}, stats={"corp_name": name})
    ev = ev.assign(_car=ev["깨끗한CAR"].fillna(ev["CAR"]))
    if order in ("반응큰순", "상승큰순", "하락큰순"):
        start = pd.Timestamp(AS_OF) - pd.DateOffset(years=1)
        ev = ev[ev["event_date"] > start].dropna(subset=["_car"])
        if order == "상승큰순":
            ev = ev[ev["_car"] > 0].sort_values("_car", ascending=False)
            how = f"최근 1년({start:%Y-%m-%d}~{AS_OF}) 중 코스피보다 가장 많이 오른"
        elif order == "하락큰순":
            ev = ev[ev["_car"] < 0].sort_values("_car")
            how = f"최근 1년({start:%Y-%m-%d}~{AS_OF}) 중 코스피보다 가장 많이 내린"
        else:
            ev = ev.reindex(ev["_car"].abs().sort_values(ascending=False).index)
            how = f"최근 1년({start:%Y-%m-%d}~{AS_OF}) 중 주가 반응(오르내림)이 가장 컸던"
    else:
        ev = ev.sort_values("event_date", ascending=False)
        how = "가장 최근"
    if ev.empty:
        return Answer(kind="확인불가", text=f"{name}의 최근 1년 {what}공시 중 반응이 계산된 사례가 없습니다.",
                      stage="반응 계산 사례 없음", scope={"corp_code": corp}, stats={"corp_name": name})
    cases = _firm_cases(ev.head(n))
    for c in cases:
        c["car_shown"] = c["car"] if c["car"] is not None else c["car_obs"]
        c["mixed"] = c["car"] is None and c["car_obs"] is not None
    c0 = cases[0]
    mix = " — 같은 날 다른 공시 영향이 섞인 값" if c0["mixed"] else ""
    head = (f"{name}의 {how} {what}공시는 {c0['event_date']} '{c0['title']}'이며, "
            f"공시 당일~다음 날 코스피 대비 반응은 {_pc(c0['car_shown'])}였습니다{mix}.")
    if len(cases) > 1:
        head = (f"{name}의 {how} {what}공시 {len(cases)}건과 주가 반응입니다. "
                f"첫 번째는 {c0['event_date']} '{c0['title']}'({_pc(c0['car_shown'])})입니다.")
    if order != "최근순":
        head += " 반응이 컸던 순서일 뿐, 공시가 그 반응의 원인이라고 단정하지 않습니다."
    lines = [f"[{name} {what}공시별 주가 반응] {how} {len(cases)}건 (반응 = {REACTION_WORD})"] + [
        f"  - {c['event_date']} {c['title']} → {_pc(c['car_shown'])}"
        + (" (같은 날 다른 공시 포함)" if c["mixed"] else "") + f" ({c['rcept_no']})" for c in cases]
    evid = [{"rcept_no": c["rcept_no"], "corp_name": name, "report_nm": c["title"], "rcept_dt": c["event_date"]}
            for c in cases if c["rcept_no"]]
    basis = (BASIS.format(as_of=AS_OF) + "\n  공시별 반응: 깨끗한 CAR(같은 날 다른 공시 영향 뺌), 없으면 관측 CAR\n"
             "  접수번호: " + ", ".join(c["rcept_no"] for c in cases if c["rcept_no"]))
    return Answer(kind="사실조회", text=head, evidence=evid, scope={"corp_code": corp}, summary=head,
                  summary_source="규칙", firm_block="\n".join(lines), basis_block=basis,
                  stats={"corp_name": name, "firm_reactions": cases, "order": order})


def cells_for(type_name: str, detail: str = "") -> tuple[str | None, list[str]]:
    """유형명(TYPE_RULES 목록 안) + 세부 말 → (유형 이름, 셀코드). 질문 대신 세부 말로 좁힌다."""
    tt = type_table()
    # 같은 유형명이 여러 규칙에 나온다(잠정실적: 월간 판매실적 / 분기 실적, 분할: 물적·인적·일반).
    # '세부 + 유형명' 글자에 규칙 패턴이 맞는 것을 먼저 고르고, 없으면 그 유형의 첫 규칙.
    text = f"{detail or ''} {type_name}".strip()
    hits = [r for r in TYPE_RULES if type_name in r[1]]
    hits = ([r for r in hits if re.search(r[0], text, re.I)]
            or [r for r in hits if "" not in r[2]]           # 세부가 없으면 하위 하나로 못 박지 않는 규칙
            or hits)
    for _pat, names, narrow in hits[:1]:
        cells = tt.loc[tt["유형명"].isin(names) & (tt["역할"] == "분석"), "셀코드"].tolist()
        for npat, ncells in narrow.items():
            if npat == "" or re.search(npat, detail or "", re.I):
                cells = [c for c in ncells if c in set(tt["셀코드"])]
                break
        return (names[0] if len(names) == 1 else " · ".join(names)), cells
    return None, []


def _blocked(q: str) -> bool:
    """거절(범위 밖·투자 판단)은 모델 해석보다 먼저 규칙으로 정한다 — 모델이 거절을 풀 수 없게."""
    return bool((OUT_OF_SCOPE.search(q) and find_corp(q) is None) or ADVICE.search(q))


def _answer_plan(question: str, p: dict) -> Answer | None:
    """검증된 해석(interpret.validate) → 기존 계산 경로. 경로에 필요한 칸이 비면 None(규칙으로)."""
    corp, intent = p.get("corp"), p["intent"]
    label, cells = cells_for(p["type"], p.get("detail", "")) if p.get("type") else (None, [])
    if p.get("company_raw") and not corp:
        return None                                      # 200개 밖 기업이면 규칙 경로(거절·되묻기)로
    if intent == "이벤트반응" and cells:
        return _reaction(question, label, cells, corp)
    if intent == "기업공시반응" and corp:
        return _firm_reactions(corp, n=p.get("n") or 5, order=p.get("order") or "최근순",
                               cells=cells or None, label=label)
    if intent == "재무위험" and corp:
        return _ratio_answer(corp, question)
    if intent in ("항목조회", "최근공시") and corp:
        # _fact_answer는 질문 글자에서 항목·유형·연도를 읽는다 — 해석 결과로 그 글자를 다시 만든다
        q2 = " ".join(x for x in (p.get("field") if intent == "항목조회" else None, label,
                                   f"{p['year']}년" if p.get("year") else None) if x)
        return _fact_answer(corp, q2)
    if intent == "데이터현황":
        return _count_answer(corp=corp, label=label, cells=cells, sector=p.get("sector"), year=p.get("year"))
    if intent == "예측요구":
        return Answer(kind="거절", text="앞으로 나올 공시나 주가 영향은 예측하지 않습니다. 대신 과거에 어떤 공시 뒤 주가가 "
                                       "많이 올랐는지·내렸는지는 보여 드릴 수 있습니다(예: '현대차 최근 1년 많이 오른 공시').")
    if intent == "지원안함":
        return Answer(kind="확인불가", text=UNSUPPORTED, stage="지원하지 않는 기능")
    return None


UNSUPPORTED = ("그 기능은 아직 없습니다. 이 에이전트는 2026-10-30까지 공개된 공시로 ① 공시 유형별 과거 주가 반응, "
               "② 기업의 공시별 주가 반응, ③ 재무비율, ④ 공시에 적힌 값(계약금액·배당금 등), ⑤ 공시 건수를 답합니다. "
               "새 공시 알림이나 실시간 요약은 하지 않습니다.")


def _count_answer(*, corp: str | None = None, label: str | None = None, cells: list[str] | None = None,
                  sector: str | None = None, year: int | None = None) -> Answer:
    """공시 건수 — 수집 공시 / 반응 분석 대상 유형 / 반응이 계산된 사건. 세기만 한다(철칙 2)."""
    d = disclosures()
    ev = events()
    comp = companies()
    scope = []
    if sector:
        codes = SECTORS.get(sector, ())
        firms = comp[comp["induty_code"].astype(str).str[:2].isin(codes)]
        d = d[d["corp_code"].isin(firms["corp_code"])]
        ev = ev[ev["stock_code"].isin(firms["stock_code"])]
        scope.append(f"{sector} 업종 {len(firms)}개 기업({', '.join(firms['name'].head(8))}"
                     f"{' 등' if len(firms) > 8 else ''})")
    if corp:
        d = d[d["corp_code"] == corp]
        sc = comp.set_index("corp_code").loc[corp, "stock_code"]
        ev = ev[ev["stock_code"] == sc]
        scope.append(corp_names().get(corp, corp))
    if cells:
        d = d[d["cell"].isin(cells)]
        ev = ev[ev["cell"].isin(cells)]
        scope.append(f"'{label}' 공시")
    if year:
        d = d[d["rcept_dt"].str.startswith(str(year))]
        ev = ev[ev["event_date"].dt.year == int(year)]
        scope.append(f"{year}년")
    n_all = len(d)
    # 분석 대상 = 역할이 '분석'인 공시 + 반응이 계산된 사건의 공시(방향 미정 '?' 셀은 공시표 역할이 비어 있다).
    # 이렇게 세야 '분석 대상 공시 < 반응 계산 사건'처럼 앞뒤가 안 맞는 숫자가 나오지 않는다.
    ev_rcepts = {x for xs in ev["rcept_no_list"] for x in xs if re.fullmatch(r"\d{14}", str(x))}
    n_target = len(set(d.loc[d["역할"] == "분석", "rcept_no"]) | (ev_rcepts & set(d["rcept_no"])))
    n_ev = len(ev)
    where = " · ".join(scope) if scope else "200개 기업 전체"
    period = f"{year}년" if year else f"2022-01~{AS_OF}"
    text = (f"{where} 기준({period}) 수집한 공시는 {n_all:,}건이고, 그중 주가 반응을 분석하는 유형에 속한 공시는 "
            f"{n_target:,}건, 실제로 반응(코스피 대비)이 계산된 사건은 {n_ev:,}건입니다.")
    if sector:
        text += " 업종은 한국표준산업분류(KSIC) 기준이라 일상에서 부르는 업종과 다를 수 있습니다."
    if scope:
        all_d = disclosures()
        text += (f" 참고로 200개 기업 전체는 수집 공시 {len(all_d):,}건, 분석 대상 유형 "
                 f"{_count_answer().stats['n_target']:,}건, 반응 계산 사건 {len(events()):,}건입니다.")
    top = (d[d["역할"] == "분석"].groupby("유형명").size().sort_values(ascending=False).head(10))
    rows = [{"공시 유형": k, "건수": int(v)} for k, v in top.items()]
    lines = [f"[{where} 공시 건수] 수집 {n_all:,} · 분석 대상 유형 {n_target:,} · 반응 계산 사건 {n_ev:,}"] + [
        f"  - {r['공시 유형']}: {r['건수']:,}건" for r in rows]
    basis = ("[근거]\n  공시 목록: research/datasets_200/공시유형_주가반응분리 (승문, 200개 기업)\n"
             f"  반응 계산 사건: 같은 데이터셋의 사건별 반응 · {AS_OF}까지\n"
             "  '수집'은 정기·수시·지분 공시 전체, '분석 대상'은 공시유형표의 역할=분석 + 반응이 계산된 사건의 공시\n"
             "  '사건'은 기업×날짜×세부유형 단위 — 같은 날 같은 종류 공시 여러 건은 한 사건")
    return Answer(kind="사실조회", text=text, summary=text, summary_source="규칙", firm_block="\n".join(lines),
                  basis_block=basis, scope={"corp_code": corp, "cells": cells or []},
                  stats={"corp_name": corp_names().get(corp) if corp else None, "n_target": n_target,
                         "table": rows, "table_title": f"{where} — 분석 대상 공시 유형별 건수 (많은 순 10개)"})


def answer(question: str, use_llm: bool | None = None, **_ignored) -> Answer:
    """질문 하나 → `Answer`. 50개 기업 데이터는 읽지 않는다.

    use_llm: None이면 키가 있을 때만(`plain_answer.enabled`) 해설 모델을 쓴다. 두 군데다.
      1) 질문 해석(interpret.py) — 규칙이 못 알아듣는 말투를 정해진 경로로 보낸다. 거절은 그 전에 규칙으로.
      2) 쉬운 말 요약(plain_answer.py) — 숫자 대조를 통과한 문장만.
    숫자는 어느 경우든 이 모듈이 이미 계산된 산출물에서 고른다(철칙 2).
    """
    q = question.strip()
    a = None
    try:
        import plain_answer as PA                        # noqa: PLC0415
        llm_on = PA.enabled() if use_llm is None else use_llm
    except Exception:                                    # noqa: BLE001
        llm_on = False
    if llm_on and not _blocked(q):
        try:
            import interpret as IP                       # noqa: PLC0415
            p = IP.interpret(q)
            if p:
                a = _answer_plan(q, p)
                if a is not None:
                    a.note = ((a.note + "\n") if a.note else "") + \
                        "질문을 이렇게 이해했어요: " + IP.describe(p, corp_names().get(p.get("corp")))
        except Exception:                                # noqa: BLE001 — 해석이 깨져도 규칙 답은 나간다
            a = None
    if a is None:
        a = _answer_rules(question)
    return _rewrite(a, question, use_llm)


def _rewrite(a: Answer, question: str, use_llm: bool | None) -> Answer:
    if a.kind in ("이벤트반응", "재무위험") or (a.kind == "거절" and (a.stats or {}).get("category")):
        try:
            import plain_answer as PA                    # noqa: PLC0415
            on = PA.enabled() if use_llm is None else use_llm
            if on:
                r = PA.compose(a, question)
                if r and r.get("text"):
                    a.summary, a.summary_source = r["text"], f"해설모델 {r['provider']}/{r['model']}"
                    a.summary_badge = "(숫자 대조 통과)"
                elif r:
                    a.note = (a.note + "\n" if a.note else "") + "해설 모델 답을 쓰지 않았습니다(검사 미통과·호출 실패) — 규칙 문장입니다."
        except Exception:                                # noqa: BLE001 — 해설이 없어도 숫자·근거는 나간다
            pass
    return a


def _answer_rules(question: str) -> Answer:
    q = question.strip()
    corp = find_corp(q)
    label, cells = find_cells(q)
    if OUT_OF_SCOPE.search(q) and corp is None:
        return Answer(kind="거절", text="분석 범위 밖(금융·보험업 또는 코스피 비금융 시총 상위 200개 외)이라 답하지 않습니다.")
    if ADVICE.search(q):
        if cells:
            return _reaction(q, label, cells, corp, refused=True)
        return Answer(kind="거절", text="투자 판단·주가 예측은 답변하지 않습니다. 과거 공시 유형별 반응은 물어보실 수 있습니다.")
    if COUNT_Q.search(q):
        return _count_answer(corp=corp, label=label, cells=cells, sector=None if corp else find_sector(q),
                             year=int(m.group(1)) if (m := re.search(r"(20\d\d)\s*년", q)) else None)
    if cells and (REACTION.search(q) or corp is None):
        return _reaction(q, label, cells, corp)
    if corp and RATIO_Q.search(q):
        return _ratio_answer(corp, q)
    if corp:
        return _fact_answer(corp, q)
    if REACTION.search(q):
        return Answer(kind="되묻기", text="어떤 공시 유형인지 알려 주세요. 예: 자기주식 취득, 공급계약, 유상증자, 잠정실적.")
    return Answer(kind="되묻기", text="기업 이름(코스피 비금융 시총 상위 200개)이나 공시 유형을 함께 알려 주세요. "
                                     "예: '현대차 실적 발표 나오면 주가 어땠어?', '자사주 사들이면 주가 어땠어?', "
                                     "'아시아나항공 재무 상태 어때?', '자동차 업종 공시 몇 개야?'")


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
