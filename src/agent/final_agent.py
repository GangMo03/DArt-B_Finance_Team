"""공시그널의 최종 자료 질의. 공시별 CAR와 전체 공시 목록은 최종자료들 폴더만 읽는다."""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from contextvars import ContextVar
from collections import Counter
from pathlib import Path

import pandas as pd
from decimal import Decimal

import agent200 as language
import aliases
import filing_summary
import final_financials
import financial_ratios
import guard
import interpret
import parsed_evidence as parsed_source
import plain_answer
import reaction_context
import reviewed_evidence
from answer import Answer
from consumer_terms import definitions, examples
from final_data import AS_OF, DEFAULT_WINDOW, WINDOWS, Dataset, FinalDataError, load
from fetch_final_data import COMMAND, FOLDER_URL

# 엑셀 ③·④의 그룹 코드. 제목 필터는 질문과 공시명 모두에서 확인 가능한 세부 조건에만 쓴다.
GROUPS = {
    "R01": r"잠정\s*실적|실적\s*(?:발표|공시)|영업\s*실적|실적이|분기\s*실적|실적\s*(?:내용|어때|어땠|요약)",
    "R02": r"손익\s*구조|매출액\s*또는\s*손익",
    "R03": r"(?:영업\s*)?실적\s*(?:등\s*에\s*대한\s*)?전망|가이던스", "R04": r"사업\s*계획|경영\s*계획|밸류\s*업|기업\s*가치\s*제고",
    "R05": r"공급\s*계약|공급·서비스|단일\s*판매|계약\s*(?:을\s*)?(?:따|체결|맺)", "R06": r"수주|우선\s*협상",
    "R07": r"기술\s*계약|기술료|기술\s*이전", "R08": r"타법인|지분\s*(?:거래|취득|처분)",
    "R09": r"시설\s*투자|유형\s*자산", "R10": r"합병|회사\s*분할|영업\s*양수",
    "R43": r"피보증.{0,15}(?:부도|부실|해산)",
    "R11": r"채무\s*보증|담보", "R12": r"차입|금전\s*대여|돈\s*(?:을\s*)?빌리|빌려\s*주", "R13": r"선급금",
    "R14": r"유상\s*증자|유증", "R15": r"채무\s*증권|사채\s*발행|전환\s*사채|교환\s*사채|\b(?:cb|eb)\b",
    "R18": r"(?<!주식)배당(?:\s*결정|금|을|이|은|이후|하면|공시|했|한|하는|해|소식|발표|\s|$)", "R19": r"배당\s*기준일",
    "R20": r"자사주|자기\s*주식", "R21": r"소각|분할|병합",
    "R22": r"무상\s*증자|무증|감자", "R23": r"계열(?:사|회사)?\s*(?:편입|변동|제외)", "R24": r"최대\s*주주|경영권",
    "R25": r"임원.*거래\s*계획", "R26": r"스톡\s*옵션|주식\s*매수\s*선택권",
    "R27": r"공개\s*매수", "R28": r"이사회|주주총회|정관",
    "R29": r"소송|가처분|판결", "R30": r"거래\s*정지|거래소\s*조치|불성실\s*공시",
    "R31": r"횡령|배임|벌금", "R32": r"회생|파산|해산",
    "R33": r"생산\s*중단|영업\s*정지|거래처\s*(?:와의\s*)?(?:거래\s*)?중단", "R34": r"재해|산업\s*안전",
    "R35": r"파생상품\s*손실", "R36": r"풍문|조회\s*공시|보도\s*해명",
    "R37": r"임상|연구\s*개발", "R38": r"인허가|인증|(?:품목|제품|판매)\s*허가|허가\s*(?:받|획득|취득)", "R39": r"특허|지식\s*재산",
    "R40": r"상장\s*폐지|해외\s*상장", "R41": r"출연|기부",
    "R44": r"(?i:대표\s*이사|대표집행임원|ceo|사장).{0,16}(?:변경|교체|선임|사임|바뀌|바꾸|새로)",
}
RECEIPT = re.compile(r"(?<!\d)\d{14}(?!\d)")
# 이어 묻는 말머리 — '그러면 …', '근데 …'의 앞말을 기업 이름으로 읽어 되묻던 문제(2026-11-24 화면 점검)
LEAD_WORDS = re.compile(r"^\s*(?:(?:그럼|그러면|그러면은|그렇다면|그러니까|그리고|그래서|그런데|근데|그럼에도|아니면|아니|또는|또|또한|혹시|참|아|음|그냥|"
                        r"그\s*다음|다음으로|이번엔|이번에는|마지막으로|추가로)(?:요)?\s*[,，.…]*\s+)+")
CORRECTION_Q = re.compile(r"정정")
# 앞 답을 탓하는 말(요구 아님) — '5건만 가져온거잖아', '이거 틀렸는데', '왜 이렇게 적어'
COMPLAINT = re.compile(r"(?:잖아|잖아요|거든|거든요|는데|던데|네|네요|군요)\s*[.!…~]*\s*$|틀렸|이상해|이상한데|왜\s*(?:이렇게|이것만|이거|\d+\s*(?:건|개))"
                       r"|^\s*(?:이게|이거|그게|이것)\s*(?:다|전부|끝)\s*(?:야|예요|에요|임|냐|인가요)?\s*[?？.!]*\s*$|^\s*(?:너무|왜\s*이렇게)\s*(?:적|짧)")


def drop_complaints(text: str) -> str:
    """'이게 다야? 3주치로 가져와줘' → '3주치로 가져와줘' — 앞 답을 탓하는 문장·말을 뗀다(남는 게 없으면 그대로)."""
    pieces = [x for x in re.split(r"(?<=[?？.!])\s+", text) if x.strip()]
    kept = [x for x in pieces if not COMPLAINT.search(x.strip())]
    out = " ".join(kept).strip() if kept else text
    out = re.sub(r"^\s*(?:이거|이게)?\s*너무\s*(?:적은데|짧은데|적네)\s*", "", out)
    return out or text
# 목록을 다 보여 달라는 말 — '전부·모두·다 보여줘·나머지·빠짐없이'
ALL_Q = re.compile(r"더\s*(?:보여|가져|알려|줘)|전부|모두|모든\s*공시|다\s*(?:보여|가져|알려|줘|뽑)|싹\s*다|빠짐\s*없이|모조리|나머지|전체\s*(?:목록|다|보여|리스트)")
ORDINAL_WORDS = {"첫": 1, "두": 2, "세": 3, "네": 4, "다섯": 5, "여섯": 6, "일곱": 7, "여덟": 8, "아홉": 9, "열": 10}
ORDINAL = re.compile(r"^\s*(?:그\s*중\s*(?:에)?\s*)?(?:(첫|두|세|네|다섯|여섯|일곱|여덟|아홉|열|\d{1,2})\s*(?:번\s*)?째|맨\s*(?:위|처음)|제일\s*위|가장\s*위)"
                     r"\s*(?:꺼|거|것|공시|건)?\s*(?:의|는|은|에서|가|이)?\s*(.*)$")
LIST_ALL = 100                       # 목록을 한 번에 보여 줄 최대 줄 수
FULL_DATE = re.compile(r"(?<!\d)20\d{2}\s*[-./년]\s*\d{1,2}\s*[-./월]\s*\d{1,2}(?!\d)")
SHORT_DATE = re.compile(r"(?<![\d./-])(?:0?[1-9]|1[0-2])[-/](?:0?[1-9]|[12]\d|3[01])(?![\d./-])")
TITLE_FIELDS = re.compile(r"내용|본문|원문|항목|요약|핵심만|핵심\s*정리|간단히|얼마|상대방|금액|목적|사유|언제.*(?:끝|종료)|영업이익|주요\s*사업|계약\s*(?:시작|종료|개시|일자|기간)|배당금")
CONTRACT_COMPARISON = re.compile(r"규모|매출.{0,3}대비|대형|소형|(?:큰|작은)\s*(?:공급\s*)?계약")
BASELINE_Q = re.compile(r"평소.{0,10}(?:대비|보다|비교|움직|변동|컸)|이례|공시\s*없는\s*날")
RECOVERY_Q = re.compile(r"정상화|복귀|진정|안정\s*(?:됐|되었|되기)|평소.{0,12}돌아|(?:주가|반응|영향|변동|여파|효과|충격).{0,16}(?:며칠|얼마나\s*오래|지속)"
                        r"|얼마나\s*(?:오래\s*)?(?:갔|이어|가\b|가\?|가요|갈|지속)|얼마\s*동안.{0,12}(?:이어|지속|갔)"
                        r"|(?:영향|효과|충격|반응)\S*\s*(?:언제\s*)?(?:사라|없어지|없어졌|없어질|끝나)|회복\s*(?:기간|까지|하는\s*데)|며칠이나\s*(?:갔|이어|가)")
CONTRACT_CONTEXT_Q = re.compile(r"매출\s*(?:대비|에\s*비해).{0,16}(?:큰|컸|작|규모|순위|수준|비교)"
                                r"|(?:이|그)\s*계약.{0,12}(?:큰|컸|규모)")
EVENT_FINANCE_Q = re.compile(r"(?:당시|그때|공시\s*전|기준).{0,12}재무\s*(?:상태|비율)|재무\s*(?:상태|비율).{0,12}(?:당시|그때)")
# 소비자 화면에서만 쓰는 줄임말·영문 이름. 공유 별칭표(aliases.py)는 '근거 있는 별칭만' 원칙이라 거기 넣지 않는다.
CONSUMER_ALIASES = {"삼전": "삼성전자", "현차": "현대차", "하닉": "SK하이닉스", "엘솔": "LG에너지솔루션",
                    "samsung electronics": "삼성전자", "sk hynix": "SK하이닉스", "hynix": "SK하이닉스",
                    "hyundai motor": "현대차", "lg energy solution": "LG에너지솔루션", "kakao": "카카오",
                    "posco holdings": "POSCO홀딩스", "celltrion": "셀트리온", "kia": "기아"}
# 영어로 물은 말 → 이 화면이 아는 한국어(질문 해석용, 숫자·이름은 바꾸지 않는다)
ENGLISH_WORDS = ((r"\bbuy\s*backs?\b|\bshare\s+repurchases?\b", "자사주 매입"), (r"\bdividends?\b", "배당"),
                 (r"\bearnings\b|\bresults\b", "실적"), (r"\bdisclosures?\b|\bfilings?\b|\bannouncements?\b", "공시"),
                 (r"\bstock\s*price\b|\bshare\s*price\b", "주가"), (r"\brecent\b|\blatest\b", "최근"),
                 (r"\bsupply\s+contracts?\b", "공급계약"), (r"\brights\s+offering\b|\bcapital\s+increase\b", "유상증자"),
                 (r"\bwhat\s+happens\s+to\b|\bafter\b", " 뒤 "))
# 투자 판단을 묻는 말 — 공유 규칙(agent200.ADVICE)이 놓친 소비자 말투
CONSUMER_ADVICE = re.compile(r"사는\s*게\s*(?:좋|나아|맞)|사도\s*(?:돼|될|되나|괜찮)|살까|사야\s*(?:돼|할|하나)|팔아야|팔까|"
                             r"매수\s*(?:해야|할까|추천|타이밍)|매도\s*(?:해야|할까|타이밍)|(?:주가|시세)\S*\s*예측|예측\s*해\s*줘|"
                             r"(?:오를|내릴|떨어질|오를지|내릴지)\s*(?:까|것|지|거)|손절|익절|물타기|존버|들어가도\s*(?:돼|될|되나|괜찮)")
# 공시·주가와 상관없는 질문(범위 밖) — 막연한 되묻기 대신 무엇을 하는 화면인지 알려 준다
OFF_TOPIC = re.compile(r"금리|환율|비트코인|(?<![가-힣])코인|암호\s*화폐|부동산|날씨|(?<!보)유가(?!증권)|물가|ETF|펀드|채권\s*금리|미국\s*주식|나스닥|S&P", re.I)
GREETING = re.compile(r"^\s*(?:안녕|하이(?![가-힣])|hi|hello|반가워|고마워|감사|땡큐|thanks?|thank\s*you)\S*\s*[!.?~]*\s*$", re.I)
FAQ = (   # 방법·데이터에 대한 질문 — 짧고 정확한 고정 설명(숫자는 자료에서 그때그때 센다)
    (r"(?:코스피\s*대비|비정상\s*수익률|시장\s*모형|car)\S*\s*(?:이|가|은|는)?\s*(?:뭐|무슨|뜻|설명|어떻게\s*계산|계산\s*방법|란)",
     "‘코스피 대비’ 값", "공시 전 기간에 그 종목이 코스피와 함께 움직인 정도로 ‘평소대로라면 주가가 얼마나 움직였을지’를 먼저 계산하고, "
     "실제 움직임과의 차이를 공시 날부터 정해진 날까지 더한 값이에요(시장모형 누적 비정상수익률, CAR). "
     "플러스면 코스피만으로 설명되는 것보다 더 올랐다는 뜻이고, 공시 하나만의 효과는 아니에요."),
    (r"왜\s*코스피(?:랑|와|하고)?\s*비교", "왜 코스피와 비교하나요?",
     "같은 날 시장 전체가 오르거나 내린 만큼을 빼야 그 회사 공시 때문에 달라진 부분을 볼 수 있어서예요. 주가가 내려도 코스피보다 덜 내렸다면 ‘코스피 대비’는 플러스예요."),
    (r"(?:데이터|자료)\S*\s*(?:어디|출처)|어디서\s*(?:나온|가져)", "자료 출처", None),
    (r"(?:몇\s*개|몇\s*곳)\s*(?:기업|회사)|기업\s*(?:몇|수(?![주익출입요준]))|표본\S*\s*(?:몇|크기|수)|언제까지\s*(?:데이터|자료)|(?:데이터|자료)\S*\s*(?:언제까지|기간)", "자료 범위", None),
    (r"(?:결과|숫자|답)\S*\s*(?:믿을|신뢰)|믿을\s*수\s*있", "이 결과를 어떻게 읽어야 하나요?",
     "과거 기록을 정리한 값이라 앞으로도 그렇게 된다는 뜻은 아니에요. 같은 날 다른 공시가 함께 나온 경우가 많아 공시 하나의 효과로 단정할 수 없고, "
     "사례가 30건 미만이면 경향을 말하지 않아요. 숫자는 모두 공시 원문·주가 자료에서 계산했고 AI가 지어내지 않아요."),
)
NOT_COMPANY = re.compile(r"^(?:주식|분기|반기|연간|대량|현금|무상|유상|자기|단일|영업|시설|기술|임상|품목|대표|최대|경영|생산|풍문|조회|계열|채무|금전|전환|교환|신주|타법인|매출|작은|큰|대형|소형|금액|규모|계약|공시|주가|최근|전체|모든|올해|작년|지난|이번|과거|평균|보통|우리|회사|기업|"
                         r"\d+\s*(?:억|조|만|%)?|[0-9.]+)")
AMOUNT_COND = re.compile(r"\d[\d,.]*\s*(?:억|조|만)\s*(?:원)?\s*(?:넘|이상|초과|이하|미만|보다)|\d+\s*%\s*(?:넘|이상|초과|이하|미만)")
INVEST_PLAN_Q = re.compile(r"(?:시설\s*)?투자\s*(?:금액|계획|규모|얼마)|설비\s*투자\s*(?:금액|계획)|캐펙스|capex", re.I)
FINANCIAL_FIRM = re.compile(r"[A-Za-z가-힣]{1,8}(?:금융지주|금융|은행|뱅크|생명|화재|손해보험|보험|증권|카드|캐피탈)(?=\s|의|은|는|이|가|도|$)")
# 질문 속 업종 말 → 최종 자료 sector 칸 패턴(자료 그대로의 업종 이름에서 찾는다)
SECTORS = (   # (화면 이름, 질문 속 말, 자료 업종 패턴)
    ("반도체", r"반도체", r"반도체"), ("이차전지", r"2차\s*전지|이차\s*전지|배터리", r"이차전지"),
    ("바이오·제약", r"바이오|제약", r"바이오|제약"), ("조선", r"조선", r"조선"), ("방산", r"방산|방위\s*산업", r"방산"),
    ("자동차부품", r"자동차\s*부품", r"자동차부품"), ("자동차", r"자동차|완성차", r"^자동차$"), ("건설", r"건설", r"건설"),
    ("게임", r"게임", r"게임"), ("화학", r"화학", r"화학"), ("철강", r"철강", r"철강"), ("통신", r"통신", r"통신"),
    ("인터넷·플랫폼", r"인터넷|플랫폼", r"인터넷|플랫폼"), ("뷰티·화장품", r"화장품|뷰티", r"뷰티|화장품"),
    ("식품", r"식품", r"식품"), ("엔터테인먼트", r"엔터", r"엔터"), ("전력기기", r"전력\s*기기|전선", r"전력기기|전선"),
    ("에너지", r"에너지|정유", r"에너지|정유"), ("항공", r"항공", r"항공"), ("해운·물류", r"해운|물류", r"해운|물류"),
    ("유통", r"유통", r"유통"), ("디스플레이", r"디스플레이", r"디스플레이"), ("지주회사", r"지주\s*회사|지주사", r"지주"),
    ("전자부품", r"전자\s*부품", r"전자부품"),
)
UNAVAILABLE_SPLIT = re.compile(
    r"대형|소형|대규모|소규모|규모.{0,10}(?:다르|따라|비교|별)|(?:큰|작은)\s*(?:공급\s*)?계약|매출\s*대비|주주\s*배정|제\s*3자|"
    r"실적.{0,12}(?:증가|감소|개선|악화|흑자|적자)|(?:승소|패소|피소)|(?:부채|빚).{0,5}(?:많|높)"
)
MIN_CASES = 30
# 기본 창 = CAR(0,+1) 공시 당일~다음 날(CLAUDE.md 표준 사건창의 주 결과). 2026-11-23까지는 [-1,+1]이 기본이라
# "공시 뒤"라고 하면서 공시 **전날** 움직임까지 담았다 — '가장 크게 움직인 공시' 1위가 전날 +30% 오른 사례였다.
# [-1,+1]은 선행연구 비교용으로 질문에 적으면 그대로 쓴다.
METHOD_NOTE = ("시장모형 CAR는 공시 전 거래로 추정한 주가 움직임과 실제 움직임의 차이를 더한 값이에요. "
               "같은 종목의 사건일이 겹칠 수 있어 공시 자체의 효과를 뜻하지는 않아요.")
DART_URL = "https://dart.fss.or.kr/dsaf001/main.do?rcpNo={}"


# 같은 대화 안에서 기업 이름을 이어 쓰기(화면이 쓴다). 질문에 범위를 넓히는 말이 있으면 이어 쓰지 않는다
GLOBAL_SCOPE = re.compile(r"전체|모든|전\s*기업|200\s*개|다른\s*(?:기업|회사)|업종|시장\s*전체|기업들|회사들|어느\s*(?:기업|회사)")


TYPE_DEF_Q = re.compile(r"(?:이|가|은|는|란|이란)?\s*(?:뭐야|뭔가요|뭐예요|뭐에요|뭐지|뭔데|무엇인가요|무슨\s*뜻이야|무슨\s*뜻|뜻\s*(?:이\s*)?(?:뭐야|알려\s*줘))\s*[?？]*\s*$")


def type_definition(question: str) -> tuple[str, str] | None:
    """'공급계약이 뭐야?'처럼 용어 사전에 없는 공시 종류의 뜻 — (종류 이름, 한 문장). 기업·접수번호가 있으면 None.
    용어 사전에 없어서 주가 반응 통계로 답하던 문제(2026-11-24 연속 질문 점검)."""
    q = strip_lead(question)
    if not TYPE_DEF_Q.search(q) or RECEIPT.search(q) or company_in(q) or not (group := _group(q)):
        return None
    try:
        label = _group_label(load(), group)
    except FinalDataError:
        return None
    text = filing_summary.LABEL_MEANING.get(label)
    return (label, text) if text else None


def strip_lead(question: str) -> str:
    """'그러면 삼성전자 배당은?' → '삼성전자 배당은?' — 말머리만 떼고 나머지는 그대로."""
    out = LEAD_WORDS.sub("", question or "")
    return out if out.strip() else question


def company_in(question: str) -> str | None:
    """질문에 적힌 기업 하나(최종 목록 이름). 없거나 둘 이상이면 None."""
    try:
        data = load()
    except FinalDataError:
        return None
    firms = _company_names(data, question)
    return label_of(data, firms[0]) if len(firms) == 1 else None


def needs_company(question: str) -> bool:
    """앞 질문의 기업을 이어 붙여도 되는 질문인가 — 기업이 없고, 범위를 넓히지 않고, 용어·거절 질문이 아닐 때."""
    q = strip_lead(question).strip()
    hint = language._company_hint(q)
    if hint and (NOT_COMPANY.search(hint) or _group(hint)):   # '분기 실적', '주식 소각'의 앞말은 기업 이름이 아니다
        hint = None
    if (company_in(q) or RECEIPT.search(q) or GLOBAL_SCOPE.search(q) or hint
            or definitions(q) or type_definition(q) or guard.check(q).injection):
        return False
    return True


def _month_period(year: int, month: int, end_month: int | None = None):
    if not 1 <= month <= 12 or not 1 <= (end_month or month) <= 12:
        raise ValueError("월을 확인해 주세요.")
    start = pd.Timestamp(year=year, month=month, day=1)
    end = pd.Timestamp(year=year, month=end_month or month, day=1) + pd.offsets.MonthEnd()
    label = f"{year}년 {month}월" + (f"~{end_month}월" if end_month and end_month != month else "")
    return language.Period(start.date().isoformat(), end.date().isoformat(), label)


_DAY = r"(?:(20\d{2}|\d{2})\s*(?:년|[.\-/])\s*)?(\d{1,2})\s*(?:월|[.\-/])\s*(\d{1,2})\s*일?"
_RANGE_SEP = r"\s*(?:부터|에서|~|∼|-|–)\s*(?:~\s*)?"
# '3개월치·한 달 치·2주어치·3개월간 공시' — '공시 후 한 달 동안 주가'(사건창)는 기간이 아니다
_REL = re.compile(r"(\d{1,2}|한|두|세|네|다섯|여섯)\s*(개월|달|주|일|년)\s*(?:치|어치|분량|간(?=\s*(?:공시|나온|올라온|목록)))")
_REL_LEAD = re.compile(r"(?:최근|지난|직전)\s*(\d{1,2}|한|두|세|네|다섯|여섯)\s*(개월|달|주일?|일|년)(?!\s*(?:뒤|후|전\s*주가|기준으로\s*(?:주가|반응)))")
_KNUM = {"한": 1, "두": 2, "세": 3, "네": 4, "다섯": 5, "여섯": 6}


def _date_range(q: str):
    """기간 범위·상대 기간 — '7월 29일부터 10월 30일까지'(연도 없음), '2025-11-01~2026-01-31', '3개월치', '지난 2주',
    '최근 1년'. 첫 날만 읽어 하루치로 답하던 문제(2026-11-24 화면 점검)."""
    base = pd.Timestamp(AS_OF)
    m = re.search(_DAY + _RANGE_SEP + _DAY + r"\s*(?:까지)?", q)
    if m:
        def year(y):
            return None if y is None else int(y) + (2000 if len(y) == 2 else 0)
        y1, y2 = year(m[1]), year(m[4])
        mo1, d1, mo2, d2 = int(m[2]), int(m[3]), int(m[5]), int(m[6])
        try:
            if y2 is None:
                y2 = y1 if y1 is not None and (mo2, d2) >= (mo1, d1) else (
                    y1 + 1 if y1 is not None else
                    base.year if pd.Timestamp(year=base.year, month=mo2, day=d2) <= base else base.year - 1)
            end = pd.Timestamp(year=y2, month=mo2, day=d2)
            if y1 is None:
                y1 = y2 if (mo1, d1) <= (mo2, d2) else y2 - 1
            start = pd.Timestamp(year=y1, month=mo1, day=d1)
        except ValueError:
            raise ValueError("날짜를 확인해 주세요.")
        if start > end:
            raise ValueError("시작 날짜가 끝 날짜보다 늦어요.")
        a, b = start.date().isoformat(), end.date().isoformat()
        return language.Period(a, b, f"{a}~{b}")
    m = _REL.search(q) or _REL_LEAD.search(q)
    if m:
        n = _KNUM.get(m[1]) or int(m[1])
        unit = m[2]
        if unit in ("개월", "달"):
            start = base - pd.DateOffset(months=n) + pd.Timedelta(days=0)
        elif unit.startswith("주"):
            start = base - pd.Timedelta(days=7 * n - 1)
        elif unit == "년":
            start = base - pd.DateOffset(years=n)
        else:
            start = base - pd.Timedelta(days=n - 1)
        a = start.date().isoformat()
        return language.Period(a, AS_OF, f"{a}~{AS_OF}")
    return None


def question_period(q: str):
    """기간 읽기 — 연구용 규칙(agent200.question_period)에 소비자 말투를 더한다.
    '10월'(연도 없음 → 기준일 {AS_OF} 기준 가장 가까운 지난 10월), '26년 10월', '2026.10', '이번 달', '지난달', '8월~10월'.
    연도 없는 날짜를 못 읽으면 최근 공시로 바꿔 답하던 문제(10월을 물었는데 7월 공시가 나옴)를 막는다."""
    if (ranged := _date_range(q)) is not None:
        return ranged
    span = re.search(r"(20\d{2}|(?<!\d)\d{2})\s*년\s*(\d{1,2})\s*월\s*(?:~|부터|-)\s*(\d{1,2})\s*월", q)
    if span:
        y = int(span[1]) + (2000 if len(span[1]) == 2 else 0)
        if int(span[2]) > int(span[3]):
            raise ValueError("시작 월과 끝 월을 확인해 주세요.")
        return _month_period(y, int(span[2]), int(span[3]))
    half = re.search(r"(20\d{2}|(?<!\d)\d{2})\s*년?\s*(상|하)\s*반기", q)
    if half and not re.search(r"재무|비율|보고서", q):   # '2025년 하반기 공시' — 재무 질문의 '상반기'는 보고 기간이라 제외
        y = int(half[1]) + (2000 if len(half[1]) == 2 else 0)
        return _month_period(y, 1, 6) if half[2] == "상" else _month_period(y, 7, 12)
    found = language.question_period(q)
    month_only = re.search(r"(?<![\d년.\-/])(\d{1,2})\s*월\s*(?:~|부터|-)\s*(\d{1,2})\s*월", q)
    if found is not None and not (month_only and re.fullmatch(r"\d{4}년", found.label)):
        return found
    base = pd.Timestamp(AS_OF)
    if re.search(r"(?<!\S)(?:오늘|어제)(?!\S*\s*(?:종가|주가|시세))", q):
        when = base - pd.Timedelta(days=1 if "어제" in q else 0)
        iso = when.date().isoformat()
        return language.Period(iso, iso, f"{iso}(자료 마지막 날 기준)")
    m = re.search(r"(?<![\d.])(\d{2})\.(\d{1,2})\.(\d{1,2})(?![\d.])", q)            # '25.3.15'
    if m:
        iso = pd.Timestamp(year=2000 + int(m[1]), month=int(m[2]), day=int(m[3])).date().isoformat()
        return language.Period(iso, iso, iso)
    m = re.search(r"최근\s*(?:(일주일|한\s*주|1\s*주)|(한\s*달|1\s*달)|(\d{1,2})\s*일)", q)
    if m:
        days = 7 if m[1] else 30 if m[2] else int(m[3])
        start = (base - pd.Timedelta(days=days - 1)).date().isoformat()
        return language.Period(start, AS_OF, f"{start}~{AS_OF}")
    day = re.search(r"(?<![\d년.\-/])(\d{1,2})\s*월\s*(\d{1,2})\s*일", q)
    if day and found is None:                  # '10월30일'(연도 없음) → 기준일에서 가장 가까운 지난 그날
        month, d = int(day[1]), int(day[2])
        when = pd.Timestamp(year=base.year, month=month, day=d)
        when = when if when <= base else pd.Timestamp(year=base.year - 1, month=month, day=d)
        iso = when.date().isoformat()
        return language.Period(iso, iso, iso)
    m = re.search(r"(?<!\d)(\d{2})\s*년\s*(\d{1,2})\s*월", q)
    if m:
        return _month_period(2000 + int(m[1]), int(m[2]))
    m = re.search(r"(?<!\d)(20\d{2})\s*[.\-/]\s*(\d{1,2})(?!\s*[.\-/]?\s*\d)", q)
    if m:
        return _month_period(int(m[1]), int(m[2]))
    if re.search(r"이번\s*주|금주", q) or re.search(r"지난\s*주|저번\s*주", q):
        monday = base - pd.Timedelta(days=base.weekday())
        if re.search(r"지난\s*주|저번\s*주", q):
            monday -= pd.Timedelta(days=7)
        start, end = monday.date().isoformat(), (monday + pd.Timedelta(days=6)).date().isoformat()
        return language.Period(start, end, f"{start}~{end}")
    if re.search(r"이번\s*달|이달", q):
        return _month_period(base.year, base.month)
    if re.search(r"지난\s*달|저번\s*달|전\s*달", q):
        prev = base - pd.offsets.MonthBegin(2)
        return _month_period(prev.year, prev.month)
    year = int(found.label[:4]) if found is not None else None
    if month_only:
        a, b = int(month_only[1]), int(month_only[2])
        y = year or (base.year if b <= base.month else base.year - 1)
        return _month_period(y, a, b)
    m = re.search(r"(?<![\d.\-/])(\d{1,2})\s*월(?!\s*결산)", q)
    if m:
        month = int(m[1])
        return _month_period(year or (base.year if month <= base.month else base.year - 1), month)
    return found


WHEN_Q = re.compile(r"언제|날짜|며칠|나왔|냈|목록|있었|있어|알려|보여|찾아")
_STOP = {"공시", "언제", "나왔어", "나왔나요", "나왔지", "알려줘", "알려", "보여줘", "목록", "최근", "있어", "있었어",
         "날짜", "며칠", "찾아줘", "냈어", "관련", "내용"}


def _titled_filings(catalog: pd.DataFrame, q: str, group: str | None, name: str | None, period=None,
                    strict: bool = False) -> Answer | None:
    """질문 속 공시 이름(유형 말 또는 제목 단어)으로 기업의 전체 공시 목록을 거른다. 찾을 말이 없으면 None."""
    titles = catalog["title"].fillna("")
    keyword, hit = None, None
    if group:
        mask = titles.str.contains(GROUPS[group], regex=True, case=False)
        if mask.any():
            keyword, hit = re.search(GROUPS[group], q, re.I), catalog[mask]
            keyword = keyword[0].strip() if keyword else group
            try:
                keyword = _group_label(load(), group)          # '차입' → '차입·금전대여'처럼 화면의 종류 이름으로
            except FinalDataError:
                pass
    if hit is None and strict and group:       # 종류로 거르라고 했는데 그 종류가 없으면 다른 낱말('기간')로 찾지 않는다
        return None
    if hit is None:
        names = set((name or "").split())
        tokens = sorted({re.sub(r"(?:은|는|이|가|을|를|의|도|만|요)$", "", t) for t in re.findall(r"[가-힣A-Za-z0-9]{2,}", q)},
                        key=len, reverse=True)
        for t in tokens:
            if len(t) < 2 or t in _STOP or t in names or (name and t in name) or t.isdigit():   # '2026.08'의 2026은 날짜
                continue
            mask = titles.str.contains(re.escape(t), regex=True)
            if mask.any():
                keyword, hit = t, catalog[mask]
                break
    if hit is None:
        return None
    rows = hit.sort_values(["date", "receipt"], ascending=False)
    first = rows.iloc[0]
    when = pd.Timestamp(first["date"]).date().isoformat()
    scope = period.label if period else "2022년 이후"
    msg = (f"{name}의 '{keyword}' 공시는 {scope + ' 중 ' if period else ''}가장 최근 {when}에 나왔어요"
           + f"({scope} 모두 {len(rows)}건).")
    _t("규칙", f"기업의 특정 공시 시점 → 제목에 '{keyword}'가 든 공시 {len(rows)}건")
    shown = rows.head(LIST_ALL if ALL_Q.search(q) or re.search(r"만\s*(?:보여|골라|알려|뽑)|관련만|만\s*$", q) else 10)
    return Answer("사실조회", msg, _evidence(shown), summary=msg,
                  stats={"corp_name": name, "final_result": {"kind": "list", "label": f"{name} · {keyword} 공시",
                                                             "rows": _display_rows(shown)}})


def _corrections(data, q: str, stock: str | None, period, group: str | None) -> Answer:
    """'… 공시에서 어떤 게 기재정정 됐어?' — 그 기업·종류의 정정 공시 목록. 정정 전후 값은 비교하지 않고
    원문의 '정정사항' 표(정정 전·후)를 보라고 안내한다."""
    catalog = data.catalog
    titles = catalog["title"].fillna("")
    rows = catalog[titles.str.contains(r"^\[[^\]]*정정[^\]]*\]", regex=True)]
    name = label_of(data, stock)
    if stock:
        rows = rows[rows["stock"].eq(stock)]
    if period:
        rows = rows[rows["date"].between(pd.Timestamp(period.start), pd.Timestamp(period.end))]
    kind = None
    rows = rows.assign(title=rows["title"].str.strip())
    core = rows["title"].str.replace(r"^\[[^\]]*\]\s*", "", regex=True)
    compact = re.sub(r"\s+", "", q)
    # 끝의 괄호(공정공시 등)만 뗀다 — '영업(잠정)실적'의 속 괄호를 떼면 '영업실적'이 되어 전망 질문에 잘못 걸렸다
    words = core.str.replace(r"(?:\([^()]*\)\s*)+$|\s+", "", regex=True).str.replace(r"^연결재무제표기준|^연결", "", regex=True)
    hit = words.map(lambda w: len(w) >= 4 and w in compact)
    if hit.any():                                           # 질문에 공시 제목이 그대로 있으면 그 제목으로
        kind = max(words[hit], key=len)
        rows = rows[hit]
    elif group:
        mask = core.str.contains(GROUPS[group], regex=True, case=False)
        if group == "R01":                                  # '영업실적등에대한전망'은 실적 전망(R03)
            mask &= ~core.str.contains(GROUPS["R03"], regex=True)
        kind = _group_label(data, group)
        rows = rows[mask]
    scope = (f"{period.label} " if period else "") + (f"{name}의 " if name else "200개 기업의 ")
    subject = f"{scope}{f'‘{kind}’ ' if kind else ''}정정 공시"
    _t("규칙", f"정정 공시 질문 → {subject} {len(rows)}건")
    if rows.empty:
        return Answer("확인불가", f"{subject}는 최종 공시 목록에 없어요.", stats={"corp_name": name},
                      note="정정 공시는 제목 앞에 [기재정정]·[첨부정정]이 붙은 공시예요.")
    rows = rows.sort_values(["date", "receipt"], ascending=False)
    first = rows.iloc[0]
    msg = (f"{subject}는 {len(rows):,}건이에요. 가장 최근은 {first['date'].date().isoformat()} ‘{first['title']}’이에요."
           " 무엇이 바뀌었는지는 정정 공시 원문 맨 앞 ‘정정사항’ 표(정정 전·정정 후)에 적혀 있어요.")
    shown = rows.head(10)
    return Answer("사실조회", msg, _evidence(shown), summary=msg,
                  note="이 화면은 정정 전·후 값을 직접 비교하지 않아요. 아래 원문 링크에서 정정사항을 확인해 주세요.",
                  stats={"corp_name": name, "final_result": {"kind": "list", "label": subject,
                                                             "rows": _display_rows(shown)}})


def label_of(data, stock) -> str | None:
    if not stock:
        return None
    hit = data.companies.loc[data.companies["stock"].eq(stock), "name"]
    return hit.iloc[0] if len(hit) else None


def readiness() -> str | None:
    try:
        load()
    except FinalDataError as exc:
        return str(exc)
    return None


def _company_names(data: Dataset, query: str) -> list[str]:
    return list(dict.fromkeys(stock for _, _, stock in _company_spans(data, query)))


def _company_spans(data: Dataset, query: str) -> list[tuple[int, int, str]]:
    names = {name.casefold(): stock for stock, name in data.companies.itertuples(index=False, name=None)
             if isinstance(name, str) and name.strip()}
    for alias, official in {**aliases.ALIASES, **CONSUMER_ALIASES}.items():
        left, right = alias.casefold(), official.casefold()
        if right in names:
            names.setdefault(left, names[right])
        if left in names:
            names.setdefault(right, names[left])
    # 'SK 하이닉스'·'삼성 전자'처럼 띄어 써도 같은 기업으로 — 세 글자 이상 이름은 글자 사이 공백 하나를 허용한다.
    # 긴 이름부터 맞추므로 'SK 하이닉스'가 'SK'(SK㈜)로 먼저 잡히지 않는다
    def spaced(name: str) -> str:
        return r"\s?".join(re.escape(c) for c in name) if len(name) >= 3 and " " not in name else re.escape(name)
    pattern = "|".join(spaced(name) for name in sorted(names, key=len, reverse=True))
    folded = query.casefold()
    out = []
    for match in re.finditer(rf"(?<![a-z0-9])(?:{pattern})(?![a-z0-9])", folded):
        if language.OUT_OF_SCOPE.match(folded, match.end()):
            continue
        name = match[0] if match[0] in names else re.sub(r"\s", "", match[0])
        out.append((match.start(), match.end(), names[name]))
    return out


def _group(query: str) -> str | None:
    if re.search(r"(?:자사주|자기\s*주식)\s*(?:을\s*)?소각", query):       # '자사주 소각'은 소각 공시(R21)
        return "R21"
    matches = [(m.start(), -len(m[0]), key) for key, pattern in GROUPS.items()
               if (m := re.search(pattern, query, re.I))]
    if not matches and re.search(r"실적", query):     # '화장품 회사 실적', '실적 안 좋게 나오면' — 실적만 말해도 잠정실적
        return "R01"
    return min(matches)[2] if matches else None


def _subtype(query: str, group: str | None) -> tuple[str, str] | None:
    if group == "R15":                         # 사채 발행 중 전환·교환·신주인수권부만 따로 물으면 그 제목만
        for word, title in ((r"전환\s*사채|\bcb\b", ("전환사채 발행", r"전환사채")),
                            (r"교환\s*사채|\beb\b", ("교환사채 발행", r"교환사채")),
                            (r"신주\s*인수권|\bbw\b", ("신주인수권부사채 발행", r"신주인수권부사채"))):
            if re.search(word, query, re.I):
                return title
        return None
    if group == "R20":
        if re.search(r"신탁", query):
            return "신탁", r"신탁"
        if re.search(r"처분|매각", query):
            return "자기주식 처분", r"자기주식처분결정"
        if re.search(r"취득|매입|사들|사면|산다|사는|매수", query):
            return "자기주식 직접 취득", r"자기주식취득결정"
    return None


def _evidence(rows: pd.DataFrame) -> list[dict]:
    return [{"rcept_no": row.receipt, "rcept_dt": row.date.date().isoformat(), "report_nm": row.title,
             "stock_code": row.stock}
            for row in rows.itertuples()]


def _display_rows(rows: pd.DataFrame) -> list[dict]:
    return [{"접수일": row.date.date().isoformat(), "기업명": row.name, "공시": row.title,
             "원문": DART_URL.format(row.receipt)} for row in rows.itertuples()]


def _metrics(values: pd.Series) -> dict:
    if values.empty:
        return {"n": 0}
    return {"n": len(values), "median": float(values.median()), "magnitude": float(values.abs().median()),
            "positive": float(values.gt(0).mean()), "lo": float(values.quantile(.10)), "hi": float(values.quantile(.90))}


def _frequency(rows: pd.DataFrame, title: str, *, selected: bool) -> Answer:
    by_year = rows.groupby(rows["date"].dt.year).size()
    source = "최종 엑셀 선별 공시" if selected else "FULL_FINAL 전체 공시 목록"
    msg = f"{title}에서 {len(rows):,}건을 확인했어요."
    return Answer("사실조회", msg, summary=msg, note=f"{source}에서 접수번호 단위로 셌어요.",
                  stats={"table_title": "접수 연도별 건수", "table": [
                      {"접수 연도": int(y), "공시 수": int(n)} for y, n in by_year.items()]})


def _add_overall(result: Answer, data: Dataset, group: str, subtype, window: str, n_own: int) -> None:
    """그 기업 사례가 적으면(30건 미만) 전체 기업의 같은 유형 반응을 한 문장으로 덧붙인다 —
    '과거 시장이 어떻게 반응했나'를 물은 사람에게 2건만 보여 주고 끝내지 않는다."""
    everyone = data.car[data.car["group"].eq(group)]
    if subtype:
        everyone = everyone[everyone["title"].str.contains(subtype[1], regex=True, na=False)]
    col = f"same_{window}"
    alone = _alone_mask(everyone, data.catalog)
    solo = _metrics(everyone.loc[alone, col].dropna()) if alone is not None else {"n": 0}
    use_solo = solo.get("n", 0) >= MIN_CASES       # 단독 공시가 충분하면 그것으로(ADR-016)
    stat = solo if use_solo else _metrics(everyone[col].dropna())
    if stat.get("n", 0) < MIN_CASES:
        return
    type_label = subtype[0] if subtype else (everyone["label"].iloc[0] if not everyone.empty else _group_label(data, group))
    extra = (f"전체 기업으로 넓히면 같은 ‘{type_label}’ 공시" + (" 중 같은 날 다른 공시가 없던" if use_solo else "")
             + f" {stat['n']:,}건의 가운데 값은 {stat['median'] * 100:+.2f}%p, 코스피보다 더 오른 경우는 {stat['positive']:.0%}였어요.")
    result.text = f"{result.text} {extra}"
    result.summary = f"{result.summary or result.text} {extra}".strip() if result.summary else result.text
    final = (result.stats or {}).get("final_result")
    if isinstance(final, dict):
        final["overall"] = {**stat, "label": f"전체 기업 · {type_label}", "text": extra}
    _t("규칙", f"기업 사례 {n_own}건 < {MIN_CASES} → 전체 기업 같은 유형 {stat['n']}건 함께")


PATH_WINDOWS = (("공시 날~다음 날", "[0,+1]"), ("1주 뒤", "[0,+5]"), ("1달 뒤", "[0,+20]"))


def _reaction_path(rows: pd.DataFrame) -> list[dict]:
    """시간이 지나며 — 같은 유형 공시의 이틀·1주·1달 코스피 대비 값(엑셀 CAR)의 가운데와 25~75% 범위.
    출발점(공시 전날까지 0)은 그림용 기준선이다. 기간마다 값이 있는 공시 수가 달라 n을 같이 준다."""
    out = [{"label": "공시 전", "median": 0.0, "q25": 0.0, "q75": 0.0, "n": None}]
    for name, w in PATH_WINDOWS:
        v = rows[f"same_{w}"].dropna()
        if len(v) >= MIN_CASES:
            out.append({"label": name, "median": float(v.median()), "q25": float(v.quantile(.25)),
                        "q75": float(v.quantile(.75)), "n": int(len(v)), "positive": float(v.gt(0).mean())})
    return out if len(out) > 1 else []


def _by_year(rows: pd.DataFrame, col: str) -> list[dict]:
    """연도별 — 같은 유형 공시의 가운데 값과 코스피보다 앞선 비율. 사례 10건 미만인 해는 뺀다."""
    out = []
    for year, g in rows.dropna(subset=[col]).groupby(rows["date"].dt.year):
        if len(g) >= 10:
            out.append({"year": int(year), "n": int(len(g)), "median": float(g[col].median()),
                        "positive": float(g[col].gt(0).mean())})
    return out if len(out) >= 2 else []


def _alone_mask(rows: pd.DataFrame, catalog: pd.DataFrame | None) -> pd.Series | None:
    """같은 기업·같은 날 다른 공시가 없던(최종 전체 목록 기준) 공시인가 — ADR-016 '유형별 결과는 단독 사건으로'."""
    if catalog is None or rows.empty:
        return None
    day_count = catalog.groupby(["stock", "date"]).size().rename("n_day")
    keys = pd.MultiIndex.from_frame(rows[["stock", "date"]])
    return pd.Series(day_count.reindex(keys).fillna(1).le(1).to_numpy(), index=rows.index)


def _solo(rows: pd.DataFrame, catalog: pd.DataFrame | None, col: str) -> dict | None:
    alone = _alone_mask(rows, catalog)
    if alone is None:
        return None
    v = rows.loc[alone, col].dropna()
    return {**_metrics(v), "share": float(len(v) / max(rows[col].notna().sum(), 1))}


# 연구(승문 겹침 분리 · 시장조정모형, research/datasets_200/공시유형_주가반응분리)의 유형 — 화면 공시 종류와 잇는다.
# 결론은 보고 단계 ①만 쓴다(CLAUDE.md). 화면 종류 하나에 연구 유형이 여럿일 수 있다.
RESEARCH_TYPES = {
    "R01": ("잠정실적",), "R02": ("손익구조 30%(15%) 변동",), "R03": ("실적 전망",),
    "R04": ("장래사업·경영계획", "기업가치 제고계획"), "R05": ("공급계약 체결", "공급계약 해지"),
    "R08": ("타법인주식 취득", "타법인주식 처분"), "R09": ("신규 시설투자", "유형자산 취득", "유형자산 처분"),
    "R10": ("합병",), "R11": ("채무보증·담보",), "R12": ("단기차입 증가", "금전 대여"), "R13": ("선급금 지급",),
    "R14": ("유상증자",), "R18": ("현금·현물배당",),
    "R20": ("자기주식 취득(직접)", "자기주식 취득 신탁 체결", "자기주식 취득 신탁 해지", "자기주식 처분"),
    "R21": ("주식 소각",), "R22": ("감자",), "R29": ("소송 판결",), "R30": ("불성실공시·제재",), "R31": ("횡령·배임",),
    "R33": ("영업·생산 차질",), "R35": ("파생손실·회계위반",), "R36": ("풍문·보도 해명", "조회공시 답변"), "R44": ("대표이사 변경",),
}
RESEARCH_SUBTYPES = {"자기주식 직접 취득": ("자기주식 취득(직접)",), "신탁": ("자기주식 취득 신탁 체결", "자기주식 취득 신탁 해지"),
                     "자기주식 처분": ("자기주식 처분",)}


def _research_link(group: str | None, subtype=None) -> dict | None:
    """화면 공시 종류에 해당하는 연구 결과 — 통계적으로 확인된(BH 보정 후 유의) 세부 유형과 그 효과. 없으면 '확인되지 않음'."""
    names = RESEARCH_SUBTYPES.get(subtype[0]) if subtype else None
    names = names or RESEARCH_TYPES.get(group or "")
    if not names:
        return None
    try:
        e = language.effects()
    except Exception:                                    # noqa: BLE001
        return None
    cells = e[e["유형명"].isin(names) & e["보고단계_번호"].astype(str).eq("1")]
    if cells.empty:
        return None
    sig = cells[cells["유의성"].astype(str).eq("유의")]
    return {"types": list(names), "cells": int(len(cells)),
            "significant": [{"name": f"{r['유형명']} — {r['셀설명']}", "effect": float(r["③효과"]),
                             "q": float(r["③q(BH)"]), "n": int(r["깨끗한사건수"])} for _, r in sig.iterrows()]}


WINDOW_WORDS = {"[0,+1]": "공시 당일~다음 날", "[-1,+1]": "공시 전날~다음 날", "[0,+5]": "공시 후 일주일",
                "[-5,+5]": "공시 앞뒤 일주일", "[0,+20]": "공시 후 한 달"}


def _won(row: dict) -> str:
    """원 단위 금액은 '2,055,748,546,653 원' 대신 '약 2조 557억 원'처럼 읽기 쉽게(값은 그대로, 표기만)."""
    if row.get("unit") == "KRW":
        try:
            return filing_summary.korean_amount(Decimal(str(row["value"])))
        except Exception:                          # noqa: BLE001
            pass
    return row["값"]


def _obj(text: str) -> str:
    """목적격 조사 — '한국가스공사을' 같은 오류를 막는다. 숫자·%로 끝나면 읽는 소리로 고른다."""
    t = text.rstrip()
    if t.endswith("%"):
        return t + "를"
    if t[-1:].isdigit():
        return t + ("를" if t[-1] in "2459" else "을")
    return filing_summary.josa(t, "을를")


RANK_WORDS = {"반응큰순": "주가가 가장 크게 움직인", "상승큰순": "코스피보다 가장 많이 앞선",
              "하락큰순": "코스피보다 가장 많이 뒤처진"}


def _rank_order(q: str) -> str:
    """순위 방향 — 연구용 규칙에 소비자 말('코스피보다 뒤처진', '앞선', '부진')을 더한다.
    (2026-11-24 생성 질문 점검: '제일 많이 뒤처진 건'이 '가장 크게 움직인' 순서로 나왔다.)"""
    if re.search(r"뒤처|뒤쳐|부진|못\s*(?:했|한)|약세", q):
        return "하락큰순"
    if re.search(r"앞선|앞섰|앞서|강세", q):
        return "상승큰순"
    return language._rank_order(q)


def _distribution(rows: pd.DataFrame, title: str, window: str, catalog: pd.DataFrame | None = None,
                  group: str | None = None, subtype=None) -> Answer:
    """같은 종류 공시의 과거 반응. 같은 날 다른 공시가 없던 단독 공시가 30건 이상이면 그것을 주 값으로 쓴다(2026-11-24 결정,
    ADR-016 — 선별 공시의 약 60%가 같은 날 다른 공시와 겹쳐 전체 값에는 다른 공시의 영향이 섞인다). 전체 값은 함께 준다."""
    if rows.empty:
        return Answer("확인불가", f"{title}에 해당하는 선별 공시를 찾지 못했어요.")
    same, nxt = f"same_{window}", f"next_{window}"
    all_stat = _metrics(rows[same].dropna())
    alone = _alone_mask(rows, catalog)
    solo_rows = rows[alone] if alone is not None else rows.iloc[0:0]
    use_solo = solo_rows[same].notna().sum() >= MIN_CASES
    base = solo_rows if use_solo else rows
    values = base[same].dropna()
    paired = base.dropna(subset=[same, nxt])
    stat = _metrics(values)
    n = stat["n"]
    basis = "단독" if use_solo else "전체"
    # 기본 창이 아니면 어느 기간 값인지 문장에 밝힌다(화면 제목은 따로 기간을 붙이므로 label은 그대로)
    named = f"{title}({WINDOW_WORDS[window]})" if window != "[0,+1]" and window in WINDOW_WORDS else title
    if use_solo:
        msg = (f"{named}의 선별 공시 {len(rows):,}건 중 같은 날 다른 공시가 없던 {n:,}건을 기준으로 봤어요.")
    else:
        msg = f"{named}의 선별 공시 {len(rows):,}건 중 {n:,}건의 CAR를 확인했어요."
    if n >= MIN_CASES:
        msg += f" 가운데 값은 {stat['median'] * 100:+.2f}%p, 플러스는 {stat['positive']:.1%}였어요."
        if use_solo and all_stat.get("n"):
            msg += f" (다른 공시와 겹친 날까지 넣은 전체 {all_stat['n']:,}건은 가운데 {all_stat['median'] * 100:+.2f}%p)"
    elif n:
        msg += f" 유효 사례가 {MIN_CASES}건 미만이라 개별 공시를 참고해 주세요."
    sample = rows.sort_values(["date", "receipt"], ascending=False).head(5)
    result = {"kind": "distribution", "window": window, "label": title, "stat": stat, "basis": basis,
              "all_stat": all_stat, "solo": _solo(rows, catalog, same),
              "research": _research_link(group, subtype),
              "path": _reaction_path(base), "by_year": _by_year(base, same),
              "total": len(rows), "cars": values.tolist(), "paired": [_metrics(paired[col]) for col in (same, nxt)],
              "dates": (rows["date"].min().date().isoformat(), rows["date"].max().date().isoformat()),
              "rows": _display_rows(sample)}
    return Answer("이벤트반응", msg, _evidence(sample), summary=msg, note=METHOD_NOTE,
                  stats={"final_result": result})


def _filing_reactions(selected: pd.DataFrame, catalog: pd.DataFrame, full: pd.DataFrame, title: str,
                      window: str, *, order: str, limit: int, exact: bool, scaled: pd.Series | None = None) -> Answer:
    if catalog.empty:
        return Answer("확인불가", f"{title}에 해당하는 공시를 최종 목록에서 찾지 못했어요.",
                      stats={"corp_name": title.split(" · ")[0] if " · " in title else None})
    rows = (catalog if exact and order == "최근순" else selected).sort_values(["date", "receipt"], ascending=False)
    same = f"same_{window}"
    if order != "최근순":
        basis = same
        day_key = "date"
        if scaled is not None:
            basis, day_key = "scaled_movement", "same_day"
            rows = rows.assign(scaled_movement=rows["receipt"].map(scaled))
        rows = rows.dropna(subset=[basis])
        # 같은 기업·같은 날 공시는 주가 하나를 같이 쓴다 — 순위에서는 한 줄로(첫 공시를 대표로, 몇 건 더인지 표시)
        bundle = rows.groupby(["stock", day_key])["receipt"].transform("size")
        rows = rows.assign(same_day_count=bundle).sort_values(["date", "receipt"]).drop_duplicates(["stock", day_key])
        if order == "반응큰순":
            rows = rows.assign(market_size=rows[basis].abs()).sort_values("market_size", ascending=False, kind="stable")
        elif order == "상승큰순":
            rows = rows[rows[basis].gt(0)].sort_values(basis, ascending=False, kind="stable")
        else:
            rows = rows[rows[basis].lt(0)].sort_values(basis, kind="stable")
        if rows.empty:
            return Answer("확인불가", "해당 조건에서 평소 대비 이틀 반응을 계산한 공시가 없어요." if scaled is not None else
                          "해당 조건에서 계산된 CAR를 찾지 못했어요.")
    if rows.empty:
        return Answer("확인불가", "해당 조건의 선별 공시가 없어요.", _evidence(catalog.head(3)))
    rows = rows.head(limit)
    details = selected.set_index("receipt")
    display = _display_rows(rows)
    for row, out in zip(rows.itertuples(), display):
        source = details.loc[row.receipt] if row.receipt in details.index else {}
        out["당일 기준 CAR (%p)"] = round(float(source[same]) * 100, 2) if pd.notna(source.get(same)) else None
        out["다음 거래일 기준 CAR (%p)"] = (round(float(source[f"next_{window}"]) * 100, 2)
                                      if pd.notna(source.get(f"next_{window}")) else None)
        out["상태"] = source.get("same_status", "선별 표본 밖")
        if out["상태"] == "계산 완료" and out["당일 기준 CAR (%p)"] is None:
            out["상태"] = "해당 거래일 구간의 값 없음"
        out["사건 기준 거래일"] = (source["same_day"].date().isoformat()
                             if pd.notna(source.get("same_day")) else "")
        if getattr(row, "same_day_count", 1) > 1:
            out["같은 날 묶음"] = f"이 공시 외 {int(row.same_day_count) - 1}건"
        if scaled is not None:
            out["평소 대비 반응 (배)"] = round(float(row.scaled_movement), 2)
    recent = rows.iloc[0]
    others = int((full["stock"].eq(recent["stock"]) & full["date"].eq(recent["date"])
                  & full["receipt"].ne(recent["receipt"])).sum())
    msg = f"{title}의 공시 {len(rows)}건을 찾았어요." if exact else f"{title}의 선별 공시 {len(rows)}건을 보여드려요."
    if len(rows) == 1:
        value = display[0]["당일 기준 CAR (%p)"]
        msg = (f"{recent['name']} 공시의 당일 기준 CAR는 {value:+.2f}%p였어요." if value is not None
               else f"{recent['name']} 공시를 찾았어요. 해당 구간의 CAR는 {display[0]['상태']} 상태예요.")
    focus = details.loc[recent["receipt"]] if recent["receipt"] in details.index else {}
    timeline = []
    if order == "최근순" and selected["stock"].nunique() == 1:
        # 이 기업 선별 공시 전체의 반응 — 타임라인 점 그림용(최근 200건까지, 같은 날 묶음은 대표 한 건)
        t = selected.dropna(subset=[same]).sort_values(["date", "receipt"]).drop_duplicates(["date"], keep="first").tail(200)
        timeline = [{"date": r.date.date().isoformat(), "title": str(r.title).strip(), "label": str(r.label),
                     "car": float(r[same])} for _, r in t.iterrows()]
    focus_windows = []
    for w in WINDOWS:
        same_value, next_value = focus.get(f"same_{w}"), focus.get(f"next_{w}")
        if pd.notna(same_value) or pd.notna(next_value):
            focus_windows.append({"window": w, "same": float(same_value) if pd.notna(same_value) else None,
                                  "next": float(next_value) if pd.notna(next_value) else None})
    result = {"kind": "filings", "window": window, "label": title, "rows": display, "focus": focus_windows, "timeline": timeline,
              "focus_source": _evidence(rows.head(1))[0], "order": order}
    if scaled is not None:
        result["normalized_rank"] = True
    extra = (f"첫 공시의 접수일에 이 종목의 다른 공시도 {others}건 있었어요. " if others else "")
    return Answer("기업공시반응", msg, _evidence(rows), summary=msg, note=extra + METHOD_NOTE,
                  stats={"corp_name": recent["name"], "final_result": result})


def _matched_records(parsed: parsed_source.Parsed, rows: pd.DataFrame, groups: set[str]) -> pd.DataFrame:
    ids = []
    for filing in rows.itertuples():
        record = parsed.records.get(filing.receipt)
        if parsed_source.matches(record, filing) and (not groups or record["group_code"] in groups):
            ids.append(filing.receipt)
    return rows[rows["receipt"].isin(ids)]


def _parsing_coverage(rows: pd.DataFrame, group: str | None) -> Answer:
    parsed = parsed_source.load()
    if parsed is None:
        return Answer("확인불가", "11개 유형 파싱 자료를 열 수 없어요.")
    matched = _matched_records(parsed, rows, {group} if group else set())
    coverage = [{"유형": spec["name"], "대상 공시": 0, "핵심 항목 확인": 0, "일부 항목 확인": 0, "항목 미확인": 0}
                for code, spec in parsed.definitions.items() if group is None or code == group]
    counts = {row["유형"]: row for row in coverage}
    for receipt in matched["receipt"]:
        record = parsed.records[receipt]
        row = counts[record["group_name"]]
        row["대상 공시"] += 1
        key = {"structured": "핵심 항목 확인", "partial": "일부 항목 확인"}.get(record["parse_status"], "항목 미확인")
        row[key] += 1
    msg = f"조회 범위에서 11개 유형 파싱 자료와 연결된 공시는 {len(matched):,}건이에요."
    return Answer("사실조회", msg, summary=msg, stats={"table": coverage},
                  note="핵심 항목 확인은 공시별 핵심 항목을 하나 이상 읽었다는 뜻이에요.")


def _contract_comparison(catalog: pd.DataFrame, car: pd.DataFrame, window: str) -> Answer:
    parsed = parsed_source.load()
    if parsed is None:
        return Answer("확인불가", "공급계약 파싱 자료를 열 수 없어요.")
    matched = _matched_records(parsed, catalog, {"H04"})
    rows = car[car["receipt"].isin(matched["receipt"])]
    feature = parsed.contracts
    feature = feature[~feature["is_termination"].astype(str).str.lower().eq("true")].copy()
    feature["ratio"] = pd.to_numeric(feature["reported_sales_ratio_pct"], errors="coerce")
    feature = feature[feature["ratio"].ge(0) & feature["ratio"].lt(float("inf"))]
    ratio = rows.set_index("receipt")[[f"same_{window}"]].join(feature[["ratio"]])
    observed = ratio.dropna()
    if len(observed) < MIN_CASES * 2:
        return Answer("확인불가", f"계약금액의 매출 대비 비율과 CAR가 함께 있는 사례는 {len(observed):,}건이에요.",
                      note="규모 구간마다 30건 이상일 때 분포를 비교해요.")
    boundary = observed["ratio"].median()
    splits = [observed[observed["ratio"].lt(boundary)], observed[observed["ratio"].ge(boundary)]]
    groups = [_metrics(split[f"same_{window}"]) for split in splits]
    if min(g["n"] for g in groups) < MIN_CASES:
        return Answer("확인불가", "매출 대비 비율의 두 구간을 비교할 만큼 사례가 충분하지 않아요.")
    msg = f"공시된 매출 대비 비율과 CAR를 함께 확인한 공급계약은 {len(observed):,}건이에요."
    table = [{"매출 대비 비율 구간": name, "유효 공시": g["n"],
              "CAR 가운데 값 (%p)": round(g["median"] * 100, 2),
              "CAR 크기 가운데 값 (%p)": round(g["magnitude"] * 100, 2),
              "플러스 비율 (%)": round(g["positive"] * 100, 1)}
             for name, g in zip((f"{boundary:g}% 미만", f"{boundary:g}% 이상"), groups)]
    result = {"kind": "contract_comparison", "table": table, "window": window,
              "base_count": len(rows)}
    return Answer("이벤트반응", msg, summary=msg, stats={"final_result": result},
                  note="해지 공시를 제외하고 유효 표본의 매출 대비 비율 중앙값으로 나눴어요. 이 표는 과거 사례를 비교하며, "
                       "계약 규모만으로 주가 차이의 원인을 판단하기는 어려워요.")


def _parsed_answer(catalog: pd.DataFrame, car: pd.DataFrame, question: str, fields: set[str], *,
                   group: str | None, window: str, exact: bool, report_period: str | None = None) -> Answer:
    parsed = parsed_source.load()
    candidates = catalog.sort_values(["date", "receipt"], ascending=False)
    if parsed is None:
        return Answer("확인불가", "11개 유형 파싱 자료를 찾을 수 없어요.", _evidence(candidates.head(3)))
    groups = {group} if group else parsed_source.eligible_groups(parsed, fields) if not exact else set()
    if fields and not groups and not exact and not report_period:
        return Answer("확인불가", "요청한 항목은 공시 유형과 접수번호를 지정해 주세요.", _evidence(candidates.head(3)))
    if not group and not fields and re.search(r"최근|최신", question):
        candidates = candidates.head(1)
    matched = _matched_records(parsed, candidates, groups)
    condition = re.search(r"해지|체결", question)
    if (group == "H04" or "contract_amount" in fields) and "is_termination" in parsed.contracts.columns:
        terminations = parsed.contracts.index[parsed.contracts["is_termination"].astype(str).str.lower().eq("true")]
        is_termination = matched["receipt"].isin(terminations)
        if condition:
            matched = matched[is_termination.eq(condition[0] == "해지")]
        elif (~is_termination).any():          # '공급계약 금액'을 물으면 해지 공시가 아니라 체결 공시를 먼저
            matched = matched[~is_termination]
    if report_period:
        receipts = [r for r in matched["receipt"] if any(f.get("report_period") == report_period
                    and (not fields or f["field_id"] in fields) for f in parsed.records[r]["fields"])]
        matched = matched[matched["receipt"].isin(receipts)]
    if matched.empty:
        if report_period:                      # 그 분기 실적 공시는 있지만 숫자를 읽어 두지 않은 경우 — 그 공시 원문을 근거로
            year, quarter = int(report_period[:4]), int(report_period[-1])
            q_end = pd.Timestamp(year=year, month=quarter * 3, day=1) + pd.offsets.MonthEnd()
            near = candidates[candidates["date"].between(q_end, q_end + pd.Timedelta(days=100))
                              & candidates["title"].fillna("").str.contains("실적", regex=False)]
            if not near.empty:
                return Answer("확인불가", f"{year}년 {quarter}분기 실적 공시는 있지만, 숫자를 파싱 자료에서 읽어 두지 않았어요. "
                                         "아래 원문에서 확인할 수 있어요.", _evidence(near.head(3)))
        if len(candidates) == 1:               # 접수번호 하나를 물었는데 읽어 둔 항목이 없음 — 어떤 공시인지는 말해 준다
            one = candidates.iloc[0]
            return Answer("확인불가", f"{one['name']}의 {one['date'].date().isoformat()} ‘{str(one['title']).strip()}’ 공시는 "
                                     "항목을 읽어 둔 자료가 없어요. 아래 원문에서 내용을 확인할 수 있어요.",
                          _evidence(candidates.head(1)), stats={"corp_name": one["name"]})
        return Answer("확인불가", "해당 공시의 요청 항목은 11개 유형 파싱 자료에서 확인할 수 없어요.",
                      _evidence(candidates.head(3)))
    has_recent = bool(re.search(r"최근|최신|가장\s*새", question))
    wants_summary = bool(SUMMARY_Q.search(question)) and not exact and not report_period
    same_quarter = bool(report_period) and not exact and len(matched) > 1
    if len(matched) > 1 and not has_recent and not wants_summary and not same_quarter and (exact or report_period or not groups):
        sample = matched.head(5)
        return Answer("되묻기", f"조건에 맞는 공시가 {len(matched):,}건 있어요. 접수번호나 날짜로 한 건을 골라 주세요.",
                      _evidence(sample), stats={"final_result": {"kind": "list", "label": "해당 공시 목록",
                                                                "rows": _display_rows(sample)}})
    picked = matched.head(1)
    filing = next(picked.itertuples())
    case = parsed_source.evidence_case(parsed, filing, question, fields, report_period=report_period)
    fallback_note = (f"조건에 맞는 공시 {len(matched):,}건 중 가장 최근 공시로 정리했어요. 다른 공시는 날짜를 붙여 물어봐 주세요."
                     if wants_summary and len(matched) > 1 and not has_recent else "")
    if same_quarter:                           # 같은 분기 실적을 두 번(초순 속보·말일 상세) 내는 회사 — 가장 최근 공시로
        earlier = ", ".join(d.date().isoformat() for d in matched["date"].iloc[1:4])
        fallback_note = f"같은 분기 실적 공시가 {len(matched)}건 있어 가장 최근({case['date']}) 공시로 답했어요. 앞선 공시: {earlier}."
    if not case["rows"] and fields and not (exact or has_recent or report_period):
        for earlier in matched.iloc[1:].itertuples():
            earlier_case = parsed_source.evidence_case(parsed, earlier, question, fields)
            if earlier_case["rows"]:
                fallback_note = f"가장 최근 대상 공시({case['date']})에서는 이 값을 확인할 수 없어, 값이 확인된 최근 공시를 보여드려요."
                filing, case = earlier, earlier_case
                picked = matched[matched["receipt"].eq(filing.receipt)]
                break
    items = case["rows"]
    if not items:
        return Answer("확인불가", "해당 공시에서 요청한 항목이나 비교 기준의 값을 확인할 수 없어요.", _evidence(picked),
                      stats={"corp_name": filing.name})

    # 동일 항목에 기간·범위가 여러 개면 어느 하나를 확정값처럼 말하지 않는다.
    headline = items if fields else case["core"]
    by_field = Counter(row["field_id"] for row in headline)
    simple = [r for r in headline if by_field[r["field_id"]] == 1]
    short = [f"{r['항목']} {_won(r)}" for r in simple if len(r["값"]) <= 45][:3]
    if not short and (fields or case.get("group") in {"실적", "잠정실적", "손익구조 변경"} or
                      any(r["field_id"] in {"sales", "operating_profit"} for r in headline)):
        # 실적처럼 한 항목에 기간·비교 기준이 여럿이면 '이번 기간(해당 기간)' 값을 대표로, 전년 동기 대비 증감을 괄호로
        for fid in [f for f in dict.fromkeys(r["field_id"] for r in headline) if by_field[f] > 1][:2]:
            rows_f = [r for r in headline if r["field_id"] == fid]
            now = next((r for r in rows_f if "이번 기간" in r["범위"] and "해당 기간" in r["범위"]), None) or \
                next((r for r in rows_f if "이번 기간" in r["범위"]), None)
            if now is None:
                continue
            value = now["값"]
            if now.get("unit") == "KRW":
                try:
                    value = filing_summary.korean_amount(Decimal(str(now["value"])))
                except Exception:                  # noqa: BLE001
                    pass
            yoy = next((r for r in rows_f if "전년 동기 대비" in r["범위"] and "해당 기간" in r["범위"]), None)
            short.append(f"{now['항목']} {value}" + (f"(1년 전 같은 기간보다 {yoy['값']})" if yoy else ""))
    desc = f"{filing.name} {case['date']} 공시"
    msg = f"{desc}에서 {_obj(', '.join(short))} 확인했어요." if short else f"{desc}의 항목을 범위별로 정리했어요."
    key = filing_summary.key_result(case.get("original_text") or [])
    if key and filing_summary.AMOUNT.search(key["value"]):       # 숫자로 못 바꾼 원문 금액(예: 시설투자 84.4조원)을 첫 줄에
        parts = ", ".join(f"{p['name']} {p['value']}" for p in key["parts"])
        msg = f"{desc}: {filing_summary.josa(key['label'], '은는')} {key['value']}이에요" + (f"({parts})." if parts else ".")
    joined = car[car["receipt"].eq(filing.receipt) & car["stock"].eq(filing.stock) & car["date"].eq(filing.date)]
    reaction = None
    if not joined.empty:
        row = joined.iloc[0]
        reaction = {"window": window, **{mode: float(row[f"{mode}_{window}"]) if pd.notna(row[f"{mode}_{window}"])
                                        else None for mode in ("same", "next")}}
    if reaction and reaction["same"] is not None and language.PRICE_REACTION.search(question):
        msg += f" 같은 공시의 {window} 구간 CAR는 {reaction['same'] * 100:+.2f}%p였어요."
    # 쉬운 요약은 물어본 항목만이 아니라 그 공시의 전체 항목으로 쓴다(누가·누구와·얼마·언제)
    result = {"kind": "parsed", "case": case, "reaction": reaction,
              "full_case": parsed_source.evidence_case(parsed, filing)}
    review = ("일부 항목은 자료의 검토 목록에도 올라 있어요. 표에 표시된 범위와 DART 원문을 확인해 주세요."
              if case["review"] or case["label_review"] else "")
    subsidiary = not joined.empty and "자회사" in str(joined.iloc[0]["filer"])
    values, fields = parsed_source.answer_entries(items, subsidiary=subsidiary)
    return Answer("사실조회", msg, _evidence(picked), summary=msg, stats={"corp_name": filing.name, "final_result": result},
                  values=values, fields=fields,
                  note=" ".join(filter(None, (fallback_note, review))))


def _market_context() -> reaction_context.Market | None:
    try:
        return reaction_context.load_market()
    except (OSError, ValueError, KeyError):
        return None


def _add_event_context(result: Answer, data: Dataset, question: str) -> None:
    stats = (result.stats or {}).get("final_result", {})
    kind = stats.get("kind")
    if kind not in {"filings", "parsed"} or not result.evidence:
        return
    receipt = result.evidence[0]["rcept_no"]
    filing = next(data.catalog[data.catalog["receipt"].eq(receipt)].itertuples(index=False))
    if finance := final_financials.snapshot(data.catalog, filing.stock, filing.date,
                                            history_path=data.root / final_financials.HISTORY_FILE):
        stats["financial_context"] = finance
    if (parsed := parsed_source.load()) is not None:
        if contract := parsed_source.contract_context(parsed, filing, data.catalog):
            stats["contract_context"] = contract
            if CONTRACT_CONTEXT_Q.search(question) and "at_least" in contract:
                result.text += (f" 앞선 계약 공시 {contract['n']:,}건 중 {contract['at_least']:,}건이 "
                                f"이 공시에 기재된 {contract['ratio']:g}% 이상이었어요.")
    related = bool(kind == "filings" or language.PRICE_REACTION.search(question) or BASELINE_Q.search(question)
                   or RECOVERY_Q.search(question))
    if not related:
        return
    rows = data.car[data.car["receipt"].eq(receipt)]
    if rows.empty:
        comparison = {"reason": "이 공시의 사건 거래일이 선별 자료에 없어요."}
    elif (market := _market_context()) is None:
        comparison = {"reason": "최종 200개 기업의 주가·지수 자료를 읽을 수 없어요."}
    else:
        event_day = rows.iloc[0]["same_day"]
        pos = market.calendar.searchsorted(filing.date, side="left")
        if pos == len(market.calendar) or event_day != market.calendar[pos]:
            comparison = {"reason": "공시 접수일과 사건 거래일을 같은 기준으로 연결하지 못했어요."}
        else:
            comparison = reaction_context.episode(market, data.catalog, filing.stock, event_day)
    stats["reaction_context"] = comparison
    if "impact" in comparison:
        _t("주가 비교", "최종200 수정주가 · 해당 공시의 사건 거래일 · 공시 전 변동성")
    if BASELINE_Q.search(question):
        impact = comparison.get("impact", comparison)
        if "multiple" in impact:
            result.text += f" 이틀 움직임은 그 기업의 공시 전 변동성 기준 {impact['multiple']:.2f}배였어요."
        if "at_least" in impact:
            result.text += f" 공시 없던 비교 구간 {impact['n']}개 중 {impact['at_least']}개가 이만큼 이상 움직였어요."
        elif impact.get("reason"):
            result.text += f" {impact['reason']}"
    if RECOVERY_Q.search(question):
        recovery = comparison.get("recovery", comparison)
        day = recovery.get("recovered")
        if day is not None:
            result.text += f" 공시 후 {day}거래일째에 평소 범위 안 움직임이 3거래일 연속 확인됐어요."
        elif "observed" in recovery:
            result.text += f" 공시 후 {recovery['observed']}거래일까지 기준 충족을 확인하지 못했어요."
        elif recovery.get("reason"):
            result.text += f" {recovery['reason']}"


def _type_recovery(data: Dataset, selected: pd.DataFrame, title: str) -> Answer:
    market = _market_context()
    if market is None:
        return Answer("확인불가", "최종 200개 기업의 주가·지수 자료를 읽을 수 없어요.")
    estimate = reaction_context.recovery_summary(market, data.catalog, selected)
    if not estimate["eligible"]:
        return Answer("확인불가", "유형별 복귀 비교는 2023~2025년 선별 공시 중 조건이 맞는 사례로 제공해요.",
                      note="2026년 공시 한 건의 움직임을 보려면 기업명과 공시일 또는 접수번호를 알려 주세요.")
    points = [f"{p['day']}거래일 이내 {p['rate']:.1%}" for p in estimate["milestones"] if p["rate"] is not None]
    msg = (f"{title}의 2023~2025년 반응 추적은 {estimate['n']:,}건을 썼어요. "
           + (f"평소 범위 복귀 추정 비율은 {' · '.join(points)}였어요." if points else
              "추적 가능한 표본이 부족해 복귀 비율을 제시하기 어려워요."))
    sample = selected[selected["receipt"].isin(estimate["examples"])].sort_values(["date", "receipt"], ascending=False)
    result = {"kind": "recovery", "label": title, **estimate}
    return Answer("이벤트반응", msg, _evidence(sample), summary=msg,
                  stats={"final_result": result})


def _event_finance(data: Dataset, catalog: pd.DataFrame, stock: str | None, period, receipts: list[str]) -> Answer:
    if receipts:
        if catalog.empty:
            return Answer("확인불가", "지정한 공시를 최종 목록에서 찾지 못했어요.")
        stock, before = catalog.iloc[0][["stock", "date"]]
    elif stock and period and period.start == period.end:
        before = pd.Timestamp(period.start)
    else:
        return Answer("되묻기", "당시 재무상태를 찾을 수 있도록 기업명과 날짜 또는 공시 접수번호를 알려 주세요.")
    finance = final_financials.snapshot(data.catalog, stock, before, history_path=data.root / final_financials.HISTORY_FILE)
    if finance is None:
        return Answer("확인불가", f"{before.date()}보다 먼저 공개된 재무비율을 확인하지 못했어요.",
                      note="2023년 이전 재무이력은 원문에서 확인된 보고서가 있을 때 제공해요.")
    name = label_of(data, stock)
    source = finance["source"]
    ratios = " · ".join(f"{key} {value:.2f}%" for key, value in finance["ratios"].items())
    msg = f"{name}의 당시 공개 자료는 {finance['year']}년 {finance['period']} {finance['basis']} 기준이에요."
    return Answer("사실조회", f"{msg} {ratios}", [source], summary=msg,
                  stats={"corp_name": name, "final_result": {"kind": "financial_context", "financial_context": finance}})


# ── 판단 과정 기록(think_trace) ──────────────────────────────────────────────────
# 답 하나가 만들어지는 동안 어떤 규칙·해석·자료를 거쳤는지 순서대로 남긴다. 화면의 '어떻게 답을 만들었나요?'와
# 평가 로그가 읽는다. 모델이 쓴 문장이 아니라 코드가 남긴 기록이라 같은 질문이면 같은 기록이 나온다.
_TRACE: ContextVar[list | None] = ContextVar("think_trace", default=None)


def _t(step: str, detail: str = "") -> None:
    trace = _TRACE.get()
    if trace is not None:
        trace.append({"단계": step, "내용": detail})


# 한 질문에 요구가 둘 이상인지(완결성 검사, 제안서 L3). 이 화면은 한 번에 한 가지를 답하므로 남은 요구를 알려 준다.
MULTI_ASK = re.compile(r"[?？]\s*\S.*[?？]|(?:그리고|또한|또|아울러|추가로)\s.*(?:몇|어땠|알려|뭐|어떻|얼마)")


ASK_SPLIT = re.compile(r"\s*(?:[,，]\s*)?(?:그리고|또한|아울러|추가로|그다음에?|그 다음에?)\s+|(?<=[?？])\s+(?=\S)"
                       r"|(?<=[가-힣])\.\s+(?=\S)")
# '…알려주고 …도 알려줘', '…반응하고 재무 상태도', '…몇 건이고 …' — 동사 뒤 '고'로 이어 붙인 요구(2026-11-24 생성 질문 점검)
ASK_GLUE = re.compile(r"(알려|보여|설명해|찾아|정리해)\s*주고\s*[,，]?\s+|(?<=반응)\s*하고\s+|(?<=건)\s*이고\s+|(?<=개)\s*고\s+"
                      r"|(?<=[가-힣])\s*뜻(?:이랑|하고|과)\s+")
ASK_VERB = re.compile(r"알려|어땠|어떻|얼마|뭐|뭔|몇|보여|비교|찾아|있어|됐|돼|나왔|줘|요\s*[?？]?$|[?？]\s*$")


def split_asks(question: str) -> list[str]:
    """한 질문에 요구가 둘 이상이면 나눠서 각각 답한다(예: '자사주 매입 반응 알려줘, 그리고 현재 재무비율도 알려줘').
    뒤 요구에 기업 이름이 없으면 앞 요구의 기업을 붙인다. 나눌 게 없으면 [질문] 그대로."""
    q = question.strip()
    # '알려주고'처럼 이어 붙인 요구는 앞 요구를 '알려줘'로 끝맺고 나눈다
    glued = ASK_GLUE.sub(lambda m: (f"{m[1]}줘 그리고 " if m[1] else (" 뜻 알려줘 그리고 " if "뜻" in m[0] else " 그리고 ")), q)
    parts = [x.strip(" ,，") for x in ASK_SPLIT.split(glued) if x and x.strip(" ,，")]
    parts = [x for x in parts if len(x) >= 2 and (ASK_VERB.search(x) or company_in(x)
                                                  or re.search(r"공시|주가|재무|비율|현금|부채|반응", x))]
    if len(parts) >= 2:      # '이거는 5건만 가져온거잖아. 기간을 …로 가져와줘' — 앞 답을 탓하는 말은 요구가 아니다
        kept = [x for x in parts if not COMPLAINT.search(x)]
        parts = kept or parts
    if len(parts) >= 2 and _bare_company(parts[0]) and company_in(parts[1]):   # '대웅제약 그리고 유한양행 임상 반응'
        return _split_companies(f"{parts[0]}와 {' '.join(parts[1:])}")
    if len(parts) < 2:
        by_year = _split_years(q)
        if len(by_year) > 1:
            return by_year
        by_type = _split_types(q)
        return by_type if len(by_type) > 1 else _split_companies(q)
    first = company_in(parts[0]) or company_in(q)
    topic = next((m[0] for g in [_group(parts[0])] if g for m in [re.search(GROUPS[g], parts[0], re.I)] if m), None)
    out = []
    for part in parts[:3]:
        other = company_in(part)
        if first and other and other != first and re.fullmatch(
                rf"\s*{re.escape(other)}\s*(?:은|는|도|의)?\s*(?:경우는?|경우도)?\s*(?:어때|어땠어|알려\s*줘|보여\s*줘)?\s*[?？.]?\s*", part):
            part = parts[0].replace(first, other) if first in parts[0] else f"{other} {parts[0]}"   # '기아는?' → 같은 질문을 기아로
        else:
            if (topic and out and not _group(part) and not definitions(part)
                    and re.search(r"반응|주가|어땠|올랐|떨어", part) and not re.search(r"최근\s*공시|공시\s*(?:목록|몇)", part)):
                part = f"{topic} {part}"           # '합병이 뭐야? 그리고 공시 뒤 주가는?' → 앞 요구의 공시 종류
            if first and not other and out and needs_company(part):
                part = f"{first} {part}"
        out.append(part)
    return out


def _group_label(data, group: str) -> str:
    """'R18' 같은 코드 대신 화면 이름('배당 결정')."""
    hit = data.car.loc[data.car["group"].eq(group), "label"]
    return str(hit.iloc[0]) if not hit.empty else group


def _bare_company(part: str) -> bool:
    """'대웅제약'·'삼성전자는'처럼 기업 이름만 있는 조각인가."""
    c = company_in(part)
    return bool(c) and not re.sub(r"(?:은|는|이|가|와|과|랑|이랑|하고|도)?\s*[,，]?\s*$", "", part.replace(c, "")).strip()


MODIFIER = re.compile(r"1\s*달|한\s*달|일주일|1\s*주|앞뒤|이틀|하루|당일|기준|단독|"
                      r"신탁|처분|매입|취득|소각|주주\s*배정|제\s*3자|일반\s*공모|대형|소형|큰|작은|규모|"
                      r"현금|부채|유동|영업\s*이익률|매출\s*성장|자산|비율|"
                      r"20\d{2}\s*년|올해|작년|지난\s*(?:달|해|주)|이번\s*(?:달|주)|상반기|하반기|분기")


def continue_query(prev_query: str | None, previous, prompt: str) -> str | None:
    """앞 질문의 주제를 이어받는다 — 화면 대화용(앞 질문이 있을 때만). 이어받을 게 아니면 None.
      · 기업만 바꿈: '삼성전자 배당 공시 반응은?' → '그럼 SK하이닉스는?' → 'SK하이닉스 배당 공시 반응은?'
      · 조건만 더함: '현대차 최근 공시 뒤 주가' → '1달 기준으로는?' / '공급계약 반응' → '대형 계약만 보면?', '반도체 기업은?'
      · 같은 종류: 공시 하나를 본 뒤 '비슷한 공시는 보통 어땠어?' → 그 공시 종류의 반응"""
    if not prev_query:
        return None
    p = re.sub(r"^\s*(?:그럼|그러면|그리고|또)\s+", "", prompt).strip()
    core = re.sub(r"\s*(?:은|는|도|만|의\s*경우는?)?\s*(?:보면|봐|보여\s*줘|알려\s*줘|어때|어땠어|요)?\s*[?？.!]*\s*$", "", p).strip()
    if len(core) > 20 or not core:
        return None
    if getattr(previous, "kind", None) == "용어설명":                 # 뜻을 물은 뒤의 '삼성전자는?'·'1달 기준으로는?'은 새 질문
        return None
    if RECEIPT.search(prev_query) and not re.search(r"비슷한|같은\s*(?:종류|유형)", prompt):
        return None                                                   # 공시 하나(접수번호)에 '2025년만'을 붙이면 뜻이 없다
    stats = getattr(previous, "stats", None) or {}
    final = stats.get("final_result") or {}
    if re.search(r"비슷한|같은\s*(?:종류|유형)", core):           # 공시 하나를 본 뒤 → 그 종류 전체
        focus = final.get("focus_source") or {}
        case = final.get("case") or stats.get("parsed_case") or {}
        title = focus.get("report_nm") or case.get("title") or ""
        if title:
            return f"{re.sub(r'[(\[].*?[)\]]', '', str(title)).strip()} 공시 뒤 주가"
        return None
    try:
        data = load()
    except FinalDataError:
        return None
    spans = _company_spans(data, core)
    if spans and len(spans) == 1 and re.fullmatch(r"\s*\S+\s*", core):   # 기업만 바꿈
        new = label_of(data, spans[0][2])
        old = _company_spans(data, prev_query)
        if old:
            s0, e0, _ = old[0]
            return prev_query[:s0] + new + prev_query[e0:]
        return f"{new} {prev_query}"
    residual = re.sub(r"\s|기준|으로|로|만|은|는|도|이|가|을|를|의|계약|기업|회사", "", MODIFIER.sub("", core))
    standalone = bool(re.search(r"공시|주가|반응|몇|건수|뭐|어떻|알려|보여", core)) or len(residual) > 4
    if not spans and not _group(core) and MODIFIER.search(core) and not standalone:   # 조건만 더함(새 질문은 제외)
        base = prev_query.rstrip(" ?？.!")
        finance = re.search(r"현금|부채|유동|영업\s*이익률|매출\s*성장|자산|비율", core)
        if finance:                                                   # 재무 항목: 재무비율 질문으로(기업·기준일은 이어받음)
            if "재무비율" in base:
                return f"{base[:base.index('재무비율') + 4]} {core}"
            prev_firm = company_in(prev_query)
            return f"{prev_firm} {core}" if prev_firm else None
        if re.search(r"재무|비율|현금|부채", base) and re.search(r"달|주일|거래일|기준|동안|뒤", core):
            return None                                               # 재무비율 질문에 '1달 기준'을 붙이면 뜻이 없다
        if re.search(r"신탁|처분|매입|취득|소각|주주\s*배정|제\s*3자|일반\s*공모", core) and not _group(prev_query):
            return None                                               # 세부 종류는 앞 질문에 공시 종류가 있을 때만
        return f"{base} {core}"
    if not spans and not _group(core) and not company_in(prev_query):   # 업종만 말함: '반도체 기업은?'(앞이 기업 질문이 아닐 때)
        if any(re.search(rf"(?:{w})", core) for _, w, _ in SECTORS):
            return f"{core} {prev_query}".strip()
    return None


def _split_years(question: str) -> list[str]:
    """'2023년이랑 2025년 자사주 반응 비교' — 연도가 둘 이상이고 '~부터/~' 구간이 아니면 연도마다 같은 질문으로."""
    years = list(dict.fromkeys(re.findall(r"(20\d{2})\s*년", question)))
    if len(years) < 2 or re.search(r"부터|~|(?:년|월)\s*사이|까지", question):   # 'SK바이오사이언스'의 '사이'는 구간이 아니다
        return [question]
    rest = re.sub(r"20\d{2}\s*년\s*(?:이랑|랑|하고|와|과|,|및|vs\.?)?\s*", "", question).strip()
    rest = re.sub(r"\s*비교\s*해?\s*줘?\s*[?？]?\s*$", "", rest)
    return [f"{y}년 {rest}" for y in years[:3]]


def _split_types(question: str) -> list[str]:
    """'공급계약 공시 반응이랑 유상증자 공시 반응 비교해줘' — 공시 종류가 둘이면 종류마다 나눈다."""
    pieces = [x.strip(" ,，") for x in re.split(r"(?<=[가-힣])\s*(?:이랑|랑|하고|vs\.?|와|과)\s+|\s*,\s*|\s+그리고\s+", question)
              if x.strip(" ,，")]
    if len(pieces) < 2 or not all(_group(x) for x in pieces[:3]) or len({_group(x) for x in pieces[:3]}) < 2:
        return [question]
    lead = company_in(pieces[0])
    out = []
    for x in pieces[:3]:
        if lead and not company_in(x):
            x = f"{lead} {x}"                          # 'GS리테일 시설투자 공시하고 소송 공시' → 둘 다 GS리테일
        x = re.sub(r"\s*비교\s*해?\s*줘?\s*[?？]?\s*$", "", x)
        if not re.search(r"반응|주가|어땠|어때", x):
            x = re.sub(r"\s*공시$", "", x) + " 공시 뒤 주가 반응"
        out.append(x)
    return out


def _split_companies(question: str) -> list[str]:
    """'삼성전자와 하이닉스 자사주 매입 반응 비교'처럼 기업을 둘 이상 적으면 기업마다 같은 질문으로 나눈다.
    (한 번에 한 기업만 계산하므로 '한 곳을 지정해 주세요'로 되돌리지 않는다.)"""
    try:
        data = load()
    except FinalDataError:
        return [question]
    spans = _company_spans(data, question)
    if len(spans) < 2:
        return [question]
    rest = question
    for start, end, _ in sorted(spans, reverse=True):
        rest = rest[:start] + " " + rest[end:]
    rest = re.sub(r"^\s*(?:(?:이랑|랑|와|과|하고|및|,|그리고|vs\.?|VS\.?|대)\s*)+", "", re.sub(r"\s+(?:이랑|랑|와|과|하고|및|,|vs\.?|VS\.?)\s+", " ", rest))
    rest = re.sub(r"\s+", " ", re.sub(r"(?<=\s)(?:이랑|랑|와|과|하고|및)(?=\s)", " ", " " + rest)).strip(" ,")
    rest = re.sub(r"^(?:을|를|의|은|는|이|가)\s+", "", rest)
    rest = re.sub(r"(?<=\s)(?:도|는|은)(?=\s|$)", "", rest).strip()   # '…알려주고 하이닉스도' → 기업을 뺀 뒤 남은 '도'
    rest = re.sub(r"\s*(?:알려\s*주고|보여\s*주고)\s*$", " 알려줘", rest)
    labels = list(dict.fromkeys(label_of(data, stock) for _, _, stock in spans))
    if not re.sub(r"비교\s*(?:해\s*(?:줘|주세요|봐)|하면|해)?|어때|어떻게|알려\s*줘|[?？.\s]", "", rest):
        return [question]                      # 무엇을 비교할지 없으면 나누지 않고 한 번 되묻는다
    return [f"{name} {rest}".strip() for name in labels[:3]]


def answer(question: str, *, use_llm: bool | None = None, root: Path | None = None) -> Answer:
    """입력 방어 → 규칙·해석·계산(_answer) → 완결성 검사. 모든 단계를 think_trace에 남긴다."""
    trace: list = []
    token = _TRACE.set(trace)
    started = time.perf_counter()
    try:
        g = guard.check(question)
        if g.injection:
            _t("입력 방어", "질문 속 지시문(프롬프트 공격) 감지 → 해설 모델을 부르지 않고 거절")
            a = Answer("거절", guard.INJECTION_REPLY, note="공시 이름이나 기업 이름으로 다시 물어봐 주세요.")
        else:
            if g.pii:
                _t("입력 방어", f"개인정보({', '.join(g.pii)})를 가리고 계속")
            else:
                _t("입력 방어", "통과")
            a = _answer(g.question, use_llm=use_llm, root=root)
            final = (a.stats or {}).get("final_result") or {}
            if final.get("kind") == "distribution" and re.search(
                    r"주주\s*배정|제\s*3\s*자|일반\s*공모|(?:실적|이익)\S*\s*(?:감소|악화|적자|줄|안\s*좋|나쁘|부진)", g.question):
                a.note = ("화면 자료는 이 조건(유상증자 방식·실적 증감)으로 나누지 않아 같은 종류 전체로 보여 드려요. "
                          "조건별 결과는 아래 ‘연구에서 확인된 세부 유형’을 보세요. " + (a.note or ""))
            if AMOUNT_COND.search(g.question) and a.kind == "이벤트반응" and \
                    ((a.stats or {}).get("final_result") or {}).get("kind") == "distribution":
                a.note = ("금액 조건으로 나눈 값은 없어서 같은 종류 전체로 보여 드려요. "
                          "공급계약은 ‘매출 대비 큰 공급계약’처럼 물으면 크기별로 비교해요. " + (a.note or ""))
            _attach_summary(a, g.question, use_llm, root)
            if g.pii:
                a.note = guard.PII_NOTE + (f" {a.note}" if a.note else "")
            if MULTI_ASK.search(g.question) and a.kind not in ("거절", "되묻기"):
                _t("완결성 검사", "질문에 요구가 둘 이상 → 첫 요구만 답했다고 알림")
                a.note = ((a.note + " ") if a.note else "") + \
                    "질문에 궁금한 점이 두 가지 이상 있어 하나만 답했어요. 나머지는 따로 물어봐 주세요."
        _t("답 종류", f"{a.kind} · 근거 공시 {len(a.citations())}건")
        _t("완료", f"{time.perf_counter() - started:.2f}초")
        a.stats = {**(a.stats or {}), "think_trace": list(trace)}
        return a
    finally:
        _TRACE.reset(token)


SUMMARY_Q = re.compile(r"요약|내용|설명|무슨|어떤\s*(?:공시|내용|일)|뭐라고|정리|핵심|간단히|한\s*줄")
REVIEWED_Q = re.compile(r"내용|본문|요약|무슨\s*(?:공시|일)|어떤\s*공시|공시\s*(?:종류|유형)|뭐라고")
FILING_TYPE_Q = re.compile(r"무슨\s*공시|어떤\s*공시|공시\s*(?:종류|유형)")


def _reviewed_filing(data: Dataset, rows: pd.DataFrame, window: str, *, with_reaction: bool) -> Answer | None:
    filing = next(rows.itertuples(index=False))
    reviewed = reviewed_evidence.case(data.root, filing)
    if reviewed is None:
        return None
    if reviewed["quote"]:
        lead = f"{filing.name}의 {reviewed['date']} 공시는 ‘{reviewed['group']}’에 해당해요."
        text = f"{lead} 공시 원문 발췌\n{reviewed['quote']}"
    else:
        lead = f"{filing.name}의 {reviewed['date']} 공시는 유형을 검토 중이에요."
        text = lead
    reaction = None
    if with_reaction:
        joined = data.car[data.car["receipt"].eq(filing.receipt) & data.car["stock"].eq(filing.stock)
                          & data.car["date"].eq(filing.date)]
        if len(joined) == 1 and pd.notna(joined.iloc[0][f"same_{window}"]):
            reaction = {"window": window, "same": float(joined.iloc[0][f"same_{window}"])}
            text += f"\n이 공시의 {window} 구간 시장모형 CAR는 {reaction['same'] * 100:+.2f}%p였어요."
        else:
            text += "\n이 공시에 연결된 시장 반응 수치는 없어요."
    _t("33개 유형 검토", "접수번호와 원문 인용문 일치" if reviewed["quote"] else "유형 검토 대기")
    return Answer("사실조회" if reviewed["quote"] else "확인불가", text, _evidence(rows), summary=lead,
                  stats={"corp_name": filing.name, "final_result": {
                      "kind": "reviewed_filing", "case": reviewed, "reaction": reaction,
                      "reaction_requested": with_reaction}})


def _ratio_source(catalog: pd.DataFrame, snap) -> pd.DataFrame:
    """재무비율의 근거 보고서(사업보고서·반기보고서) 행 — 답의 근거 공시로 붙인다."""
    form = "반기보고서" if snap.period == "상반기" else "사업보고서"
    mine = catalog[catalog["stock"].eq(snap.stock) & catalog["title"].fillna("").str.contains(
        rf"{form}\s*\({snap.year}\.\d{{2}}\)", regex=True)]
    return mine.sort_values("date").head(1)


RATIO_PENDING = "재무비율"


def follow_up(previous, prompt: str) -> str | None:
    """앞 답이 '어느 날짜 기준으로 볼까요?'(재무비율 되묻기)였고 이번 말이 날짜뿐이면 재무비율 질문으로 이어 붙인다.
    예: '2025-06-30' → '삼성전자 2025-06-30 재무비율'. 이어 붙일 게 아니면 None."""
    stats = getattr(previous, "stats", None) or {}
    if stats.get("pending") != RATIO_PENDING or not stats.get("corp_name"):
        return None
    try:
        period = question_period(prompt)
    except (ValueError, OverflowError):
        return None
    if period is None or language.RATIO_Q.search(prompt):
        return None
    return f"{stats['corp_name']} {prompt.strip()} 재무비율"


def resolve_turn(prompt: str, last_query: str | None, last_answer, active: str | None,
                 global_prefix: str = "", last_list=None) -> tuple[str, str | None]:
    """화면 대화의 이어 묻기 해석 — (실제로 물을 질문, 화면에 적을 '앞 질문의 … 기준') 을 돌려준다.
    순서: 말머리 떼기 → '그 회사 …' → 날짜만 답함(follow_up) → 앞 주제 이어받기(continue_query)
          → 앞 기업 붙이기(needs_company) → '그 공시/계약 …'(앞 답의 근거 공시가 하나일 때)."""
    last_stats = (getattr(last_answer, "stats", None) or {}) if last_answer else {}
    asked = drop_complaints(strip_lead(prompt))
    # 앞 답이 주가 반응이면 '현금배당 했을 때는?', '합병 공시는 어땠어?'도 주가 반응을 묻는 말 — 공시 날짜 목록으로 새던 문제
    if getattr(last_answer, "kind", None) in ("이벤트반응", "기업공시반응") and _group(asked) \
            and not re.search(r"주가|반응|car|언제|몇|목록|보여|내용|요약|금액|얼마|상대방|정정|뭐야|뜻|비율|재무|날짜|최근|있어", asked, re.I):
        core = re.sub(r"\s*(?:공시)?\s*(?:는|은|도)?\s*(?:했을\s*때|할\s*때|하면|나왔을\s*때|어땠어|어때)?\s*(?:는|요)?\s*[?？.!]*\s*$",
                      "", asked)
        asked = f"{core} 공시 뒤 주가는?"
    final = last_stats.get("final_result") or {}
    sources = getattr(last_answer, "evidence", None) or []
    nth = ORDINAL.match(asked)
    if nth and len(sources) < 2 and last_list is not None:      # 앞 답이 공시 하나였으면 그 전에 본 목록에서 고른다
        sources = getattr(last_list, "evidence", None) or sources
    if nth and not sources:
        return asked, None
    if nth and sources:
        # 목록을 본 뒤 '첫 번째 공시 내용 알려줘', '맨 위 거 주가는?' → 그 공시 접수번호로 묻는다
        k = 1 if nth[1] is None else ORDINAL_WORDS.get(nth[1]) or int(re.sub(r"\D", "", nth[1]) or 1)
        if k <= len(sources):
            source = sources[k - 1]
            rest = nth[2].strip() or "공시 내용 알려줘"
            if not re.search(r"공시", rest):
                rest = "공시 " + rest
            return f"{source['rcept_no']} {rest}", source.get("report_nm") or source["rcept_no"]
    firm = last_stats.get("corp_name") or active
    listy = final.get("kind") == "list" and not RECEIPT.search(last_query or "")
    if not listy and firm and last_query and not company_in(asked) and not _group(asked) and not RECEIPT.search(asked) \
            and re.search(r"보여|가져|목록|뽑|(?<=\d)\s*(?:주|개월|달|일)\s*치|달\s*치|(?<!\d)[1-9]\d?\s*(?:건|개)(?!월)", asked) \
            and not re.search(r"주가|반응|뒤|후", asked):
        # 공시 하나·반응을 본 뒤 '10건 보여줘'·'1주치로 보여줘'·'전체 목록' → 그 기업 공시 목록으로
        last_query, listy = f"{firm} 공시 목록", True
    if listy and last_query and not company_in(asked) and not _group(asked) \
            and not RECEIPT.search(asked):
        # 목록을 본 뒤 '전부 보여줘'·'10건만'·'3개월치로'·'7월 29일부터 10월 30일까지' → 앞 목록 질문에 그 조건만 더한다
        more = ALL_Q.search(asked) or re.search(r"(?<!\d)[1-9]\d?\s*(?:건|개)(?!월)|더\s*(?:보여|가져|알려)", asked)
        try:
            new_period = question_period(asked)
        except (ValueError, OverflowError):
            new_period = None
        if more or new_period:
            base = re.sub(r"[?？!.]+", " ", last_query)
            if re.search(r"(?<!\d)[1-9]\d?\s*(?:건|개)(?!월)|더\s*(?:보여|가져|알려)", asked) or ALL_Q.search(asked):
                # 새 개수·'전부'를 물으면 앞 질문의 개수·'전부'·'더 보여줘'는 뺀다('공시 5개만' + '15건 보여줘' → 15건)
                base = re.sub(r"(?<!\d)[1-9]\d?\s*(?:건|개)\s*(?:만|보여\s*줘)?|전부|더\s*보여\s*줘|(?:다|모두)\s*보여\s*줘", " ", base)
            try:
                if new_period and question_period(base):          # 앞 질문의 기간은 새 기간으로 바꾼다
                    base = (company_in(base) or "") + (" " + _group_label(load(), _group(base)) if _group(base) else "")
            except (ValueError, OverflowError, FinalDataError):
                pass
            extra = " 전부" if more and not ALL_Q.search(asked) and not re.search(r"\d\s*(?:건|개)", asked) else ""
            return f"{base.strip()} {asked}{extra}".strip(), "주제"
    previous = last_stats.get("corp_name")
    target = re.match(r"^(?:그럼\s+|그러면\s+)?(?:아까|방금|앞에서|위에서|앞의)?\s*(?:그|이)\s*(?:회사|기업)(?:의|는|은|이|가)?\s*(.+)$",
                      asked)
    if not target:
        target = re.fullmatch(r"(?:그럼|그러면)\s+((?:재무 상태|재무비율|유동비율|부채비율|최근 공시).*)", prompt)
    previous = previous or active
    query = f"{previous} {target[1]}" if previous and target else asked
    context = previous if query != asked else None
    if query == asked and (ratio_q := follow_up(last_answer, asked)):
        query, context = ratio_q, company_in(ratio_q)
    if query == asked and (cont := continue_query(last_query, last_answer, asked)):
        query, context = cont, "주제"
    if query == asked and active and not (global_prefix and asked.startswith(global_prefix)) and needs_company(asked):
        query, context = f"{active} {asked}", active
    ref = re.match(r"^(?:그|이)\s*(?:공시|계약|건)(?:에서|의|는|은|에)?\s*(.+)$", asked)
    sources = getattr(last_answer, "evidence", None) or []
    if len(sources) == 1:
        source = sources[0]
        receipt = source["rcept_no"]
        title = source.get("report_nm") or ""
        contract_end = re.fullmatch(r"(?:언제|며칠에)\s*끝(?:나|나요|났어)\s*[?？.!]?", asked)
        if "계약" in title and contract_end:
            query = f"{receipt} 계약 종료일 알려줘"
        elif ref:
            query = f"{receipt} {f'이 계약 {ref[1]}' if '계약' in title else ref[1]}"
        if ref or ("계약" in title and contract_end):
            context = title or receipt
    return query, context


def _ratio_base(period) -> str:
    """기준일 — 날짜 하나면 그날(그날 접수 보고서는 제외), 기간(월·연도)이면 그 기간 마지막 날까지 포함."""
    if period.start == period.end:
        return period.start
    return (pd.Timestamp(period.end) + pd.Timedelta(days=1)).date().isoformat()


def _ratio_answer(data, stock: str | None, label: str | None, q: str, period=None) -> Answer:
    """재무비율 질문 — 기업이면 기준일 전에 공개된 가장 최근 값과 그때까지의 기간별 추이, 기업이 없으면 상대점수 순위.
    값은 재무비율 엑셀(김기열 정리) 그대로. 계산하지 않는다."""
    try:
        if stock is None:
            metric = financial_ratios.asked_ratio(q)
            if metric:                         # '부채 많은 회사' — 그 비율 자체로 순위
                low = bool(re.search(r"적|낮|작|없", q))
                period, rows = financial_ratios.ranking(ascending=low, metric=metric)
                word = ("낮은" if low else "높은")
                out = [{"순위": i + 1, "기업명": r["기업명"], metric: round(float(r[metric]), 1),
                        "재무위험 상대점수": round(float(r["재무위험상대점수"]), 1) if pd.notna(pd.to_numeric(r["재무위험상대점수"], errors="coerce")) else None}
                       for i, (_, r) in enumerate(rows.iterrows())]
                note = "‘부채비율’은 이 자료에서 부채/총자산(가진 재산 중 빚의 비중)으로 봐요. " if metric == "부채/총자산" else ""
                msg = f"{period} 기준, 200개 기업 중 {metric}이 가장 {word} 곳은 {out[0]['기업명']}({out[0][metric]:,.1f}%)이에요."
                return Answer("사실조회", msg, summary=msg, note=note + financial_ratios.SCORE_NOTE,
                              stats={"corp_name": None, "final_result": {"kind": "ratio_rank",
                                                                        "label": f"{period} {metric} {word} 순", "rows": out}})
            low = bool(re.search(r"낮|안전|건전|튼튼", q))
            period, rows = financial_ratios.ranking(ascending=low)
            word = "낮은" if low else "높은"
            _t("규칙", f"기업 없는 재무 질문 → {period} 재무위험 상대점수 {word} 순")
            out = [{"순위": int(float(r["위험순위"])), "기업명": r["기업명"],
                    "재무위험 상대점수": round(float(r["재무위험상대점수"]), 1),
                    **{x.col: round(float(r[x.col]), 1) if pd.notna(pd.to_numeric(r[x.col], errors="coerce")) else None
                       for x in financial_ratios.RATIOS}} for _, r in rows.iterrows()]
            msg = f"{period} 기준, 200개 기업 중 재무위험 상대점수가 가장 {word} 곳은 {out[0]['기업명']}이에요."
            return Answer("사실조회", msg, summary=msg, note=financial_ratios.SCORE_NOTE,
                          stats={"corp_name": None, "final_result": {"kind": "ratio_rank", "label": f"{period} 재무위험 상대점수 {word} 순",
                                                                    "rows": out}})
        base = _ratio_base(period)
        snaps = [s for s in financial_ratios.history(stock, data.catalog) if s.available < base]
    except financial_ratios.RatioDataError as exc:
        return Answer("확인불가", str(exc), stats={"corp_name": label})
    when = period.label if period.start != period.end else period.start
    if not snaps:
        until = f"{when} 전에" if period.start == period.end else f"{when}까지"
        return Answer("확인불가", f"{until} 공개된 {label}의 재무비율이 없어요.",
                      note="재무비율 자료는 2023년 연간(2024년 3월쯤 공개)부터 있어요.", stats={"corp_name": label})
    latest = snaps[-1]
    _t("자료", f"재무비율 엑셀 · {label} 기준 {when} · {len(snaps)}개 기간 · 최신 {latest.label}(공개 {latest.available})")
    copula = "이에요" if filing_summary.josa(latest.label, "이가").endswith("이") else "예요"
    asked = financial_ratios.asked_accounts(q)
    amounts = financial_ratios.amounts(latest) if asked else {}
    amount_lines = [f"{filing_summary.josa(name, '은는')} {filing_summary.korean_amount(Decimal(str(amounts[name])))}"
                    for name in asked if name in amounts]
    if amount_lines:
        end = latest.period_end
        lead = f"{label}의 {', '.join(amount_lines)}이에요({end} 기준 · {latest.available} 공개 보고서). "
    else:
        lead = ""
    metric = financial_ratios.asked_ratio(q)
    if metric and not lead and latest.values.get(metric) is not None:
        # 소비자용으로 짧게(2026-11-24 휴대폰 점검: 기준 보고서·부채비율 설명이 두 번씩 나왔다) — 값 · 200개 중 위치 · 기준 순서
        extra = " 이 자료의 ‘부채비율’은 부채/총자산이에요." if metric == "부채/총자산" and "부채비율" in q.replace(" ", "") else ""
        lead = (f"{label}의 {metric}은 {latest.values[metric]:,.1f}%예요. "
                f"200개 기업 중 {financial_ratios.level(latest.risk.get(metric))}이에요.{extra} "
                f"({when} 기준 가장 최근인 {latest.label} 보고서 · {latest.available} 공개)")
    msg = lead.strip() if lead else (
        f"{when} 기준으로 {label}의 가장 최근 재무비율은 {latest.label}{copula}({latest.available} 공개 보고서). "
        + (f"200개 기업 중 재무위험 신호가 {financial_ratios.level(latest.score).replace('위험 신호 ', '')}이에요 "
           f"(상대점수 {latest.score:.0f}점)." if latest.score is not None else "6개 비율이 다 계산되지 않아 점수는 없어요."))
    table = [{"기간": s.label, **{x.col: None if s.values[x.col] is None else round(s.values[x.col], 1)
                                  for x in financial_ratios.RATIOS},
              "재무위험 상대점수": None if s.score is None else round(s.score, 1),
              "위험 높은 순": None if s.rank is None else f"{s.rank}위/{s.peers or 200}",
              "공개일": s.available} for s in reversed(snaps)]
    latest_view = [{"col": x.col, "name": x.col, "meaning": x.meaning, "formula": x.formula, "better": x.better,
                    "value": latest.values[x.col], "level": financial_ratios.level(latest.risk[x.col]),
                    "risk": latest.risk[x.col], "trend": [(s.label, s.values[x.col]) for s in snaps]}
                   for x in financial_ratios.RATIOS]
    return Answer("사실조회", msg, _evidence(_ratio_source(data.catalog, latest)), summary=msg,
                  note=financial_ratios.SCORE_NOTE,
                  stats={"corp_name": label, "final_result": {"kind": "ratios", "label": f"{label} 재무비율 · {when} 기준",
                                                              "period": latest.label, "score": latest.score,
                                                              "rank": latest.rank, "peers": latest.peers,
                                                              "formula_note": financial_ratios.FORMULA_NOTE
                                                              if any(x.period == "상반기" for x in snaps) else "",
                                                              "latest": latest_view, "rows": table,
                                                              "amounts": amount_lines}})


def _finance_at(catalog: pd.DataFrame, stock: str, date) -> dict | None:
    """공시 당일까지 공개된 재무비율 — 요약 카드 ① 배경용. 자료가 없으면 None."""
    try:
        snap = financial_ratios.as_of(stock, date, catalog)
    except (financial_ratios.RatioDataError, OSError, ValueError, KeyError):
        return None
    if snap is None:
        return None
    return {"line": financial_ratios.one_line(snap), "more": financial_ratios.lines(snap), "period": snap.label}


def _impact(receipt: str, root: Path | None = None) -> dict | None:
    """주가 영향 분석 재료 — 이 공시의 과거 반응(엑셀 CAR 그대로)과 같은 유형 공시 전체의 분포. 계산은 여기(파이썬)서만.
    같은 유형 = 엑셀 group 코드가 같은 선별 공시, 당일 기준 '계산 완료'만, 이 공시 자신은 뺀다."""
    if not receipt:
        return None
    try:
        d = load(root) if root is not None else load()
    except FinalDataError:
        return None
    own = d.car[d.car.receipt.eq(str(receipt))]
    if own.empty:
        return None
    r = own.iloc[0]
    win = DEFAULT_WINDOW
    # 비교 대상은 이 공시 '이전'에 나온 같은 유형만(철칙 1 — 그때 알 수 없던 나중 공시로 위치를 매기지 않는다)
    peers = d.car[d.car.group.eq(r.group) & d.car.same_status.eq("계산 완료") & d.car.receipt.ne(r.receipt)
                  & d.car.date.lt(r.date)]
    vals = peers[f"same_{win}"].dropna()
    mine = r[f"same_{win}"]
    same_day = int((d.catalog.stock.eq(r.stock) & d.catalog.date.eq(r.date)).sum()) - 1
    mine_all = d.car[d.car.stock.eq(r.stock) & d.car.label.eq(r.label) & d.car.date.le(r.date)].sort_values("date")
    before = mine_all[mine_all.receipt.ne(r.receipt)]
    history = {"nth": len(before) + 1, "last": before.date.iloc[-1].date().isoformat() if len(before) else None}
    return {"label": r.label, "family": r.family, "window": win, "status": r.same_status,
            "own": {w: (None if pd.isna(r[f"same_{w}"]) else float(r[f"same_{w}"])) for w in ("[0,+1]", "[0,+5]", "[0,+20]")},
            "peers": _metrics(vals), "above": None if pd.isna(mine) or vals.empty else float(vals.lt(mine).mean()),
            "same_day_others": max(same_day, 0), "next_error": str(r.next_status).startswith("원본 오류"),
            "history": history, "sector": "" if pd.isna(r.sector) else str(r.sector),
            "finance": _finance_at(d.catalog, r.stock, r.date)}


def _attach_summary(a: Answer, question: str, use_llm: bool | None, root: Path | None = None) -> None:
    """답의 대표 공시 하나에 쉬운 요약(filing_summary)을 붙인다 — 원문 표에서 읽은 값만, 규칙 문장.
    질문이 요약·내용을 물으면 AI 해설로 한 문단 다듬고(숫자 대조 통과분만), 아니면 규칙 문장만."""
    stats = a.stats or {}
    res = stats.get("final_result") or {}
    case = stats.get("parsed_case") or (res.get("full_case") or res.get("case") if res.get("kind") == "parsed" else None)
    if res.get("kind") == "filings" and res.get("focus_source"):
        src = res["focus_source"]
        title, corp = src.get("report_nm") or "", src.get("corp_name") or stats.get("corp_name") or ""
    elif case:
        title, corp = case.get("title") or "", case.get("name") or ""
    else:
        return
    summary = filing_summary.summarize(case, title=str(title).strip(), corp=corp)
    receipt = (case or {}).get("receipt") or (res.get("focus_source") or {}).get("rcept_no")
    summary.update(filing_summary.sections(summary, _impact(receipt, root), group=(case or {}).get("group") or ""))
    on = use_llm if use_llm is not None else plain_answer.enabled()
    if on and SUMMARY_Q.search(question) and summary.get("lead"):
        summary["explained"] = filing_summary.explain(summary)           # 한 줄 결론 + 핵심 정리(숫자 대조 통과분만)
        if not summary["explained"]:
            summary["polished"] = filing_summary.polish(summary, question)
    _t("공시 요약", f"{summary['source']} · 숫자 {len(summary['facts'])}개 · 내용 묶음 {len(summary['groups'])}개"
       + (" · AI가 정리(숫자 대조 통과)" if summary.get("explained") or summary.get("polished") else ""))
    a.stats = {**stats, "filing_summary": summary}


def _data_scope_text(root=None) -> str:
    """자료 출처·범위 — 숫자는 지금 읽은 최종 자료에서 센다."""
    try:
        d = load(root) if root is not None else load()
        firms, total, selected = d.catalog["stock"].nunique(), len(d.catalog), len(d.car)
        start, end = d.catalog["date"].min().date(), d.catalog["date"].max().date()
        nums = (f"코스피 시가총액 상위 {firms}개 비금융 기업의 공시 {total:,}건({start} ~ {end})이 있고, "
                f"그중 주가 반응을 계산한 선별 공시가 {selected:,}건이에요. ")
    except Exception:                                    # noqa: BLE001
        nums = ""
    return (nums + "공시 목록·원문은 금융감독원 전자공시(OpenDART), 주가와 코스피 지수는 공개 시세 자료, "
            "재무비율은 각 회사의 사업·반기보고서 금액으로 팀이 계산했어요. 은행·보험 같은 금융사와 코스닥 기업은 빠져 있어요.")


def _answer(question: str, *, use_llm: bool | None = None, root: Path | None = None) -> Answer:
    q = strip_lead(question).strip()
    # 거절·기능 밖 판정을 용어 사전보다 먼저 — '앞으로 … 공시 … 미칠 소식'이 용어 '공시' 설명으로 새던 문제(route_set R026)
    review = language.RECENT_REVIEW.search(q)
    advice_query = re.sub(r"며칠\s*안", "", q) if re.search(r"(?:복귀|정상화|진정)\s*(?:됐|되었)", q) else q
    for pattern, word in ENGLISH_WORDS:            # 영어 질문을 화면이 아는 말로(기업 영문명은 CONSUMER_ALIASES)
        q = re.sub(pattern, word, q, flags=re.I)
    # '자사주 신탁 했을 때는?' — 공시 뒤에 어땠는지(주가 반응)를 묻는 말. 공시 날짜 목록·항목값으로 새던 문제(2026-11-24 연속 질문 점검)
    if (when := re.search(r"\s*(?:공시\s*)?(?:를|을)?\s*(?:했을|하였을|나왔을|났을)\s*때(?:는|요|는요)?\s*[?？.!]*\s*$", q)) \
            and _group(q) and not re.search(r"주가|반응|car|언제|몇|금액|얼마|내용|요약|정정", q[:when.start()], re.I):
        q = q[:when.start()] + " 공시 뒤 주가는?"
    q = re.sub(r"\b(20\d{2})\s*[ -]?\s*Q([1-4])\b", r"\1년 \2분기", q, flags=re.I)   # '2025 Q2' → '2025년 2분기'
    q = re.sub(r"\bQ([1-4])\b", r"\1분기", q, flags=re.I)
    q = re.sub(r"[ㅋㅎㅠㅜ]{2,}|[!?？]{2,}|[^\w\s.,?!%~·&()\[\]/+:'’‘\-]", lambda m: "?" if "?" in m[0] or "？" in m[0] else " ", q).strip()
    excluded = None
    neg = re.search(r"(\S+?)\s*(?:말고|아니고|대신)\s+", q)      # 'A 말고 B' → A를 빼고 B를 묻는다
    if neg and _group(q[neg.end():]):
        q = q[:neg.start()] + q[neg.end():]
    neg = re.search(r"(\S+?)\s*(?:아닌|빼고|제외한|제외하고)\s*", q)   # 'A 아닌 공시 중' → A 종류를 빼고 전체에서
    if neg and _group(neg[1]):
        excluded = _group(neg[1])
        q = (q[:neg.start()] + q[neg.end():]).strip()
    if language.FUTURE_Q.search(q) or language.ADVICE.search(advice_query) or CONSUMER_ADVICE.search(q) or \
            (not review and language.JUDGMENT.search(q)):
        _t("규칙", "투자 판단·미래 예측·호재악재 판단 질문 → 모델 호출 없이 거절")
        return Answer("거절", "투자 판단과 미래 주가는 답변하지 않아요.",
                      note="공시 뒤 시장과 비교한 과거 주가 움직임을 물어볼 수 있어요.")
    if language.GUESS.search(q):
        return Answer("거절", "공시에 근거가 있는 금액과 범위만 답할 수 있어요.")
    if language.UNSUPPORTED_Q.search(q) or re.search(
            r"오늘\s*종가|현재\s*(?:주가|시세)|실시간|(?:주가|시세|주식)\s*(?:가\s*)?지금\s*(?:얼마|몇)|지금\s*(?:주가|시세)", q):
        return Answer("확인불가", "실시간 시세나 공시 알림은 이 화면에서 조회할 수 없어요.")
    if GREETING.search(q):
        return Answer("용어설명", "안녕하세요! 공시가 나온 뒤 주가가 코스피보다 어땠는지, 과거 기록으로 보여 드려요.",
                      note="예: ‘자사주 매입 공시 뒤 주가는?’, ‘삼성전자 최근 공시 뒤 주가’, ‘SK하이닉스 2026-10-30 재무비율’",
                      stats={"term": "공시 EZ"})
    for pattern, title, text in FAQ:
        if re.search(pattern, q, re.I):
            if text is None:
                text = _data_scope_text(root)
            _t("규칙", f"방법·자료 질문 → 고정 설명({title})")
            return Answer("용어설명", text, summary=text, stats={"term": title})
    if OFF_TOPIC.search(q) and not re.search(r"공시", q) and not company_in(q):
        return Answer("확인불가", "이 화면은 코스피 200개 기업의 공시와 그 뒤 주가 반응만 다뤄요. 금리·환율·코인 같은 시장 지표나 다른 자산은 다루지 않아요.",
                      note="예: ‘유상증자 공시 뒤 주가는?’, ‘현대차 배당 공시 반응’")
    lookup = definitions(q)
    if lookup:
        if re.search(r"\bcar\b|시장\s*대비\s*반응", q, re.I):
            lookup = [(term, METHOD_NOTE if term == "시장 대비 반응" else text) for term, text in lookup]
        _t("규칙", "용어 사전에 있는 말 → 용어 설명")
        msg = "\n".join(text for _, text in lookup)
        return Answer("용어설명", msg, summary=msg, stats={"term": " · ".join(term for term, _ in lookup),
                      "glossary_examples": [(t, example) for t, _ in lookup
                                            if t != "시장 대비 반응" and (example := examples(t))]})
    if (typedef := type_definition(q)):
        _t("규칙", f"용어 사전에 없는 공시 종류의 뜻 → ‘{typedef[0]}’ 공시 설명")
        msg = f"‘{typedef[0]}’ 공시: {typedef[1]}"
        return Answer("용어설명", msg, summary=msg, stats={"term": typedef[0]},
                      note=f"이 공시 뒤 주가가 궁금하면 ‘{typedef[0]} 공시 뒤 주가는?’처럼 물어보세요.")
    if FULL_DATE.search(q) and SHORT_DATE.search(FULL_DATE.sub(" ", q)):
        return Answer("되묻기", "연도가 생략된 공시 날짜가 있어요. 각 날짜의 연도를 포함해서 알려 주세요.")
    try:
        data = load(root) if root is not None else load()
        period = question_period(q)
    except FinalDataError as exc:
        return Answer("확인불가", str(exc), stats={"setup_required": True}, note=f"터미널에서 `{COMMAND}`를 실행해 주세요.")
    except (ValueError, OverflowError):
        return Answer("되묻기", "조회할 날짜나 기간을 다시 확인해 주세요.")
    firms = _company_names(data, q)
    _t("자료", f"최종 자료 적재 · 기업 {', '.join(label_of(data, f) or f for f in firms) or '지정 없음'} · "
              f"기간 {period.label if period else '전체'}")
    if len(firms) > 1:
        names = " · ".join(label_of(data, f) for f in firms[:3])
        return Answer("되묻기", f"{names}의 무엇을 비교할까요?",
                      note=f"예: ‘{label_of(data, firms[0])}와 {label_of(data, firms[1])} 자사주 매입 반응 비교’, "
                           f"‘{label_of(data, firms[0])}와 {label_of(data, firms[1])} 2026-10-30 재무비율’처럼 "
                           "공시 종류나 재무비율을 붙여 주시면 기업마다 나눠서 보여 드려요.")
    stock = firms[0] if firms else None
    if stock is None and not RECEIPT.search(q) and (fin := FINANCIAL_FIRM.search(q)):
        return Answer("확인불가", f"‘{fin[0]}’ 같은 금융사(은행·보험·증권·카드·금융지주)는 이 자료에 없어요.",
                      note="자료는 코스피 시가총액 상위 200개 비금융 기업이에요. 공시 종류만 물으면 200개 기업 전체 사례로 보여 드려요.")
    sector = None
    if stock is None and not RECEIPT.search(q):
        for name, word, pattern in SECTORS:
            if re.search(rf"(?:{word})\s*(?:관련\s*)?(?:회사|기업|업종|종목|주(?![가식])|섹터|업계|쪽)", q, re.I):
                sector = (name, pattern)
                break
        bare = re.search(r"2차\s*전지|이차\s*전지|배터리|바이오|제약|방산|조선주", q)   # 뒤에 '기업'이 없어도 업종인 말
        if sector is None and bare:
            sector = next(((n_, p_) for n_, w_, p_ in SECTORS if re.search(w_, bare[0])), None)
    if (sector is None and stock is None and not RECEIPT.search(q) and (hint := language._company_hint(q))
            and not NOT_COMPANY.search(hint) and not _group(hint)):
        _t("규칙", f"'{hint}'는 200개 기업 목록에 없음 → 전체 사례로 바꿔 답하지 않고 되묻기")
        return Answer("되묻기", f"‘{hint}’에 해당하는 기업을 최종 목록(코스피 200개, 금융사 제외)에서 찾지 못했어요.",
                      note="기업의 정식 이름을 알려 주세요. 전체 사례를 보려면 기업 이름 없이 공시 종류만 물어보세요.")
    if stock is None and language.OUT_OF_SCOPE.search(q):
        return Answer("확인불가", "이 자료에는 코스피 200개 비금융 기업만 있어요. 은행·보험·증권 같은 금융사와 코스닥 기업은 빠져 있어요.")
    group = _group(q)
    if CORRECTION_Q.search(q) and not RECEIPT.search(q):
        return _corrections(data, q, stock, period, group)
    parsed_group = parsed_source.group_for(q)
    requested_fields = parsed_source.requested_fields(q)
    receipts = list(dict.fromkeys(RECEIPT.findall(q)))
    if len(receipts) > 1:
        return Answer("되묻기", "한 번에 공시 접수번호 한 건을 지정해 주세요.")
    if period and period.start > AS_OF:
        return Answer("확인불가", f"최종 자료의 공시 접수일은 {AS_OF}까지예요.")

    on = use_llm if use_llm is not None else plain_answer.enabled()
    plan = None
    if on and not receipts and not review:
        def resolve(name):
            hits = _company_names(data, name) if isinstance(name, str) else []
            return hits[0] if len(hits) == 1 else None
        plan = interpret.interpret(q, resolve_company=resolve)
        if plan and (plan.get("corp") != stock or plan["intent"] in {"예측요구", "지원안함"}):
            _t("질문 해석(AI)", f"해석 결과를 버림 — 규칙이 찾은 기업과 다름 또는 {plan['intent']}")
            plan = None
        elif plan:
            _t("질문 해석(AI)", interpret.describe(plan, label_of(data, stock)))
        else:
            _t("질문 해석(AI)", "응답 없음·형식 오류 → 규칙만으로")
    else:
        _t("질문 해석", "규칙만 사용" + (" (해설 모델 꺼짐)" if not on else " (접수번호·최근 공시 검토 질문)"))
    intent = plan["intent"] if plan else None
    if group is None and plan and plan["type"]:
        group = _group(plan["type"])
        parsed_group = parsed_group or parsed_source.group_for(plan["type"])
    if not requested_fields and intent == "항목조회" and plan.get("field"):
        requested_fields = parsed_source.requested_fields(plan["field"])
    leading_entity = re.match(r"^([가-힣A-Za-z0-9&]+?)(?:의|에서)\s", q)
    if not (stock or receipts) and (plan and plan.get("company_raw") or leading_entity and
                                  not _group(leading_entity[1]) and leading_entity[1] not in {"전체", "기업", "공시"}):
        return Answer("되묻기", "최종 목록에서 기업을 특정하지 못했어요. 정식 기업명을 알려 주세요.")
    catalog, selected = data.catalog, data.car
    if stock:
        catalog = catalog[catalog["stock"].eq(stock)]
        selected = selected[selected["stock"].eq(stock)]
    elif sector:
        # '반도체 회사 공시 뒤 주가', '2차전지 기업 공급계약' — 최종 자료의 업종 칸으로 좁힌다(업종 이름은 자료 그대로)
        catalog = catalog[catalog["sector"].fillna("").str.contains(sector[1], regex=True)]
        selected = selected[selected["sector"].fillna("").str.contains(sector[1], regex=True)]
        _t("규칙", f"업종 '{sector[0]}' → 자료 업종 {sorted(catalog['sector'].unique())[:6]} · 기업 {catalog['stock'].nunique()}곳")
    stock_catalog = catalog
    if period:
        catalog = catalog[period.contains(catalog["date"])]
        selected = selected[period.contains(selected["date"])]
    if stock and group and not receipts and re.search(
            r"공시\s*만\s*(?:보여|골라|뽑|알려|가져)|관련\s*만|공시\s*만\s*[?？]?\s*$|공시\s*목록", q):
        # '그 중에 손익구조 변경 공시만 골라줘' — 목록을 거르는 말. 항목값('매출액')·주가 반응으로 새던 문제
        listed = _titled_filings(catalog if period else stock_catalog, q, group, label_of(data, stock), period, strict=True)
        if listed is not None:
            return listed
        if period:
            word = _group_label(data, group)
            return Answer("확인불가", f"{label_of(data, stock)}의 ‘{word}’ 공시는 {period.label}에 없어요.",
                          stats={"corp_name": label_of(data, stock)})
    if excluded:
        selected = selected[selected["group"].ne(excluded)]
        catalog = catalog[catalog["receipt"].isin(selected["receipt"]) | ~catalog["receipt"].isin(data.car["receipt"])]
        _t("규칙", f"'{excluded}' 종류를 빼고 조회")
    if receipts:
        catalog = catalog[catalog["receipt"].eq(receipts[0])]
        selected = selected[selected["receipt"].eq(receipts[0])]
    if re.search(r"공정\s*공시", q) and not receipts:          # '공정공시 내용' — 제목에 (공정공시)가 붙은 공시로 좁힌다
        catalog = catalog[catalog["title"].fillna("").str.contains("공정공시", regex=False)]
        selected = selected[selected["receipt"].isin(catalog["receipt"])]
    fact_catalog = catalog
    label = data.companies.loc[data.companies["stock"].eq(stock), "name"].iloc[0] if stock else None
    subtype = _subtype(q, group)
    if group and not receipts:
        full_group = data.car[data.car["group"].eq(group)]
        selected = selected[selected["group"].eq(group)]
        group_label = subtype[0] if subtype else full_group["label"].iloc[0] if not full_group.empty else group
        label = " · ".join(filter(None, (label, group_label)))
        if subtype:
            selected = selected[selected["title"].str.contains(subtype[1], regex=True, na=False)]
        catalog = catalog[catalog["receipt"].isin(selected["receipt"])]
    # 주체가 요청되면 선별 자료의 명시적 분류로만 고른다.
    if re.search(r"(?:자회사|종속회사)(?:의)?\s*(?:\S+\s+)?공시|본인\s*공시", q):
        filer = "본인" if "본인" in q else "자회사·종속회사"
        selected = selected[selected["filer"].eq(filer)]
        catalog = catalog[catalog["receipt"].isin(selected["receipt"])]
        filer_ids = data.car.loc[data.car["filer"].eq(filer), "receipt"]
        fact_catalog = fact_catalog[fact_catalog["receipt"].isin(filer_ids)]
        stock_catalog = stock_catalog[stock_catalog["receipt"].isin(filer_ids)]
    if sector and not stock:
        label = f"{sector[0]} 업종" + (f" · {label}" if label else "")
    title = label or "최종 공시 목록"
    if receipts and not catalog.empty:
        first = catalog.iloc[0]
        title = f"{first['name']} {first['date'].date().isoformat()} ‘{str(first['title']).strip()}’"
    if period:
        title = f"{title} · {period.label}"
    window = next((w for w in WINDOWS if w in re.sub(r"\s+", "", q)), None)
    if window is None:                         # '1달 동안', '일주일 뒤'처럼 말로 적은 기간 → 같은 뜻의 사건창
        for pattern, w in ((r"앞뒤\s*(?:일주일|1\s*주|5\s*(?:거래)?일)", "[-5,+5]"),
                           (r"1\s*달|한\s*달|1\s*개월|한\s*개월|20\s*거래일", "[0,+20]"),
                           (r"일주일|1\s*주(?:일)?\s*(?:동안|뒤|후|간)|한\s*주|5\s*거래일", "[0,+5]"),
                           (r"전날부터|하루\s*전부터", "[-1,+1]")):
            if w in WINDOWS and re.search(pattern, q):
                window = w
                _t("규칙", f"말로 적은 기간 → 사건창 {w}")
                break
    window = window or DEFAULT_WINDOW
    if re.search(r"\[[^\]]+,\s*[+-]?\d+\]", q) and not any(w in re.sub(r"\s+", "", q) for w in WINDOWS):
        return Answer("확인불가", f"최종 자료에서 제공하는 구간 중 선택해 주세요. {' · '.join(WINDOWS)}")

    single_date = bool(period and period.start == period.end)
    exact = bool(receipts or single_date)
    recent = bool(language.RECENT_Q.search(q))
    is_price = bool(language.PRICE_REACTION.search(q) or re.search(r"반응|움직|영향|올랐|내렸|지속|오르|올라|오른|내린|떨어|빠지|빠져|빠졌|상승|하락", q)
                    or BASELINE_Q.search(q) or RECOVERY_Q.search(q)
                    or bool(group and re.search(r"사례", q)))   # '과거 배당 공시 사례 보여줘' → 그 종류 공시와 반응
    is_count = (language.COUNT_Q.search(q) or re.search(r"몇\s*(?:번|차례)", q)) and not re.search(r"최근\s*[1-9]\d?\s*(?:개|건)", q)
    if not is_price and re.search(r"파싱\s*(?:현황|범위|건수|커버리지)|구조화\s*(?:현황|건수)", q):
        return _parsing_coverage(fact_catalog, parsed_group)
    if "공시" in q and (is_count or intent == "데이터현황") and not is_price:
        return _frequency(catalog, title, selected=bool(group))
    limit_match = re.search(r"(?<!\d)([1-9]\d?)\s*(?:건|개)(?!월)", q)
    limit = min(LIST_ALL, int(limit_match[1])) if limit_match else (plan.get("n") if plan else None) or 5
    if ALL_Q.search(q):
        limit = LIST_ALL
    # 재무: '그 공시 당시 재무상태'(기준일 전 공개 보고서)는 경모의 _event_finance, 주가 반응을 재무상태별로 비교하는 건
    # 검증 결과가 없어 확인불가, 그냥 '재무비율 알려줘'는 기준일({AS_OF})까지 공개된 최신값과 기간별 추이(_ratio_answer)
    if stock and not receipts and re.search(r"배당금|주당\s*배당|배당\s*(?:얼마|금액)", q) and not is_price:
        div = fact_catalog[fact_catalog["title"].fillna("").str.contains(r"배당", regex=True)].sort_values("date", ascending=False)
        if not div.empty:
            first = div.iloc[0]
            return Answer("확인불가", f"배당금 액수는 아직 표로 읽어 두지 않았어요. {label}의 가장 최근 배당 공시는 "
                                     f"{first['date'].date()} ‘{str(first['title']).strip()}’이에요 — 원문에서 주당 배당금을 확인할 수 있어요.",
                          _evidence(div.head(3)), stats={"corp_name": label})
    # '삼성전자 시설투자 금액/계획' — 장래사업·경영계획(H03) 공시의 투자 계획(원문 금액 포함)으로 답한다
    if stock and not receipts and not is_price and INVEST_PLAN_Q.search(q):
        _t("규칙", "기업 투자 계획·금액 질문 → 장래사업·경영계획 공시(H03)")
        result = _parsed_answer(fact_catalog, data.car, q, set(), group="H03", window=window, exact=False)
        inv = fact_catalog[fact_catalog["title"].fillna("").str.contains(r"유형자산\s*취득|시설\s*투자|신규\s*시설")]
        if result.kind == "확인불가" and not inv.empty:   # 경영계획 공시가 없으면 시설투자·유형자산 취득 공시를 원문과 함께
            first = inv.sort_values(["date", "receipt"], ascending=False).iloc[0]
            _t("규칙", "경영계획 공시의 투자 계획 없음 → 시설투자·유형자산 취득 공시 안내")
            return Answer("사실조회", f"{label_of(data, stock)}의 경영계획 공시에서 투자 계획 금액은 찾지 못했어요. 대신 가장 최근 시설투자 관련 공시는 "
                                     f"{first['date'].date()} ‘{str(first['title']).strip()}’이에요 — 투자 금액과 목적은 원문에서 확인할 수 있어요.",
                          _evidence(inv.sort_values(["date", "receipt"], ascending=False).head(3)),
                          stats={"corp_name": label_of(data, stock)})
        return result
    # 재무비율(2026-11-23 결정): 기업 + 기준일이면 그날 전에 공개된 최신값과 그때까지의 기간별 추이,
    # 기준일이 없으면 먼저 되묻는다. '○○ 공시 당시 재무상태'(접수번호로 콕 집은 공시)는 경모의 _event_finance 그대로
    asks_finance = bool(language.RATIO_Q.search(q) or intent == "재무위험" or EVENT_FINANCE_Q.search(q)
                        or (stock and financial_ratios.asked_accounts(q))
                        or (not group and financial_ratios.asked_ratio(q) and not re.search(r"공시", q))
                        or (stock and not group and re.search(r"재무(?!\s*제표)", q) and not re.search(r"공시", q)))
    if asks_finance and is_price:
        return Answer("확인불가", "재무상태별 주가 반응을 비교할 검증 결과가 아직 없어요.", stats={"corp_name": label})
    event_as_of = single_date and re.search(r"당시|그때|공시\s*전", q)
    if EVENT_FINANCE_Q.search(q) and (receipts or not (stock and period) or event_as_of):
        return _event_finance(data, fact_catalog, stock, period, receipts)
    if asks_finance and stock and not period and re.search(r"현재|지금|오늘|최신|요즘|가장\s*최근", q):
        period = language.Period(AS_OF, AS_OF, f"현재({AS_OF})")
        _t("규칙", f"'현재' → 자료 기준일 {AS_OF}")
    if asks_finance and stock and not period:
        _t("규칙", "기업 재무비율 질문에 기준일 없음 → 되묻기")
        return Answer("되묻기", f"{label}의 재무비율을 어느 날짜 기준으로 볼까요?",
                      note=f"날짜를 알려 주시면 그날 전에 공개된 최신 재무비율과 그때까지의 기간별 추이를 보여 드려요. "
                           f"예: ‘{label} 2026-10-30 기준 재무비율’, ‘{label} 2025년 6월 재무비율’",
                      stats={"corp_name": label, "pending": RATIO_PENDING})
    if asks_finance:
        return _ratio_answer(data, stock, label, q, period)
    if (not requested_fields and (receipts or (stock and single_date)) and len(fact_catalog) == 1
            and not re.search(r"원문\s*(?:링크|보여|열어)", q) and not RECOVERY_Q.search(q)
            and not BASELINE_Q.search(q) and REVIEWED_Q.search(q)):
        result = _reviewed_filing(data, fact_catalog, window, with_reaction=is_price)
        if result is not None:
            return result
        if not is_price and FILING_TYPE_Q.search(q) and len(selected) == 1:
            filing = selected.iloc[0]
            group_name = filing["parser_family_name"]
            return Answer("사실조회", f"최종 분류에서 ‘{filing['title'].strip()}’는 ‘{group_name}’ 공시예요.",
                          _evidence(fact_catalog))
    if ((stock or receipts) and CONTRACT_CONTEXT_Q.search(q)
            and (group == "R05" or parsed_group == "H04" or receipts)
            and (exact or recent or not is_price)):
        result = _parsed_answer(fact_catalog, data.car, q, requested_fields | {"revenue_ratio_pct"}, group="H04",
                                window=window, exact=exact)
        _add_event_context(result, data, q)
        return result
    if (is_price and (group == "R05" or parsed_group == "H04") and not receipts
            and not single_date and (CONTRACT_COMPARISON.search(q) or AMOUNT_COND.search(q))
            and not re.search(r"특정|최근.*(?:공시|계약)", q) and not RECOVERY_Q.search(q)):
        return _contract_comparison(fact_catalog, data.car, window)
    if (stock or receipts) and not review and (requested_fields or TITLE_FIELDS.search(q) or intent in {"본문조회", "항목조회"}):
        is_filing_fact = not is_price or (requested_fields and (receipts or period or re.search(r"내용|얼마|금액", q)))
        only_link = re.search(r"원문\s*(?:링크|보여|열어)", q) and not requested_fields
        names_report = "사업보고서" in q or "감사보고서" in q
        if is_filing_fact and not only_link and not names_report:
            # H 유형은 CAR 엑셀의 R 유형과 경계가 다르므로 항목 조회는 H 라벨로 좁힌다.
            source = fact_catalog if parsed_group or receipts or not group else catalog
            report_quarter = re.search(r"(20\d{2})\s*년\s*([1-4])\s*분기", q)
            bare = None if report_quarter else re.search(r"(?<![\d년])\s*([1-4])\s*분기", q)
            if bare:                               # '1분기 실적'(연도 없음) → 기준일까지 실적이 나왔을 가장 최근 그 분기
                n_q, base = int(bare[1]), pd.Timestamp(AS_OF)
                year = base.year if n_q * 3 + 1 <= base.month else base.year - 1
                report_quarter = (None, str(year), str(n_q))
            if parsed_group is None and group in {"R01", "R02"}:
                parsed_group = "H01" if group == "R01" else "H02"      # '실적' 질문은 실적 공시(H01·H02)에서만
            report_period = None
            if (report_quarter and not receipts and not re.search(r"접수|공시일", q)
                    and (parsed_group in {"H01", "H02"} or requested_fields.intersection({
                        "sales", "operating_profit", "profit_before_tax", "net_income", "parent_net_income"
                    }))):
                report_period = f"{report_quarter[1]}Q{report_quarter[2]}"
                source = stock_catalog
            exact_facts = exact or bool(period and re.search(r"부터|~|사이", q))
            result = _parsed_answer(source, data.car, q, requested_fields, group=parsed_group, window=window,
                                    exact=exact_facts, report_period=report_period)
            _add_event_context(result, data, q)
            return result
    seo_kind = (re.search(r"주주\s*배정|제\s*3\s*자|일반\s*공모", q) if group == "R14" else
                re.search(r"(?:실적|이익)\S*\s*(?:감소|악화|적자|줄|안\s*좋|나쁘|부진)\S*|(?:감소|악화|적자)\s*(?:실적)?", q)
                if group == "R01" else None)
    if seo_kind:                               # 유상증자 방식은 화면 자료로 나누지 않지만, 연구 결과(주주배정 등)는 보여 줄 수 있다
        q = q.replace(seo_kind[0], " ")
        _t("규칙", f"'{seo_kind[0]}' — 화면 자료는 이 조건으로 나누지 않음 → 같은 종류 전체 + 연구 결과")
    if is_price and (UNAVAILABLE_SPLIT.search(q) or language.FIN_COND.search(q)):
        return Answer("확인불가", "요청한 조건별 CAR를 집계할 근거가 최종 자료에 없어요.",
                      note="공시 그룹 전체의 반응이나 특정 접수번호의 반응은 볼 수 있어요.")
    if (not is_price and not review and (TITLE_FIELDS.search(q) or intent in {"본문조회", "항목조회"})):
        candidates = catalog.sort_values(["date", "receipt"], ascending=False)
        if not receipts and ("사업보고서" in q or "감사보고서" in q):
            form = "사업보고서" if "사업보고서" in q else "감사보고서"
            candidates = candidates[candidates["title"].str.contains(form, regex=False)]
        if re.search(r"원문\s*(?:링크|보여|열어)", q) and (stock or receipts) and not candidates.empty:
            rows = candidates.head(limit if not receipts else 1)
            return Answer("사실조회", f"DART 원문으로 이동할 수 있는 공시 {len(rows)}건을 찾았어요.", _evidence(rows),
                          stats={"corp_name": label, "final_result": {"kind": "list", "label": title,
                                                                      "rows": _display_rows(rows)}})
        return Answer("확인불가", "최종 자료의 공시 목록에는 본문이나 표의 값이 없어요.",
                      _evidence(candidates.head(3)) if stock or receipts else [],
                      note="해당 공시의 내용은 아래 DART 원문에서 확인할 수 있어요." if (stock or receipts) and not candidates.empty else "")
    if RECOVERY_Q.search(q) and exact and not receipts and len(catalog) != 1:
        return Answer("되묻기", "복귀를 확인할 공시 한 건의 접수번호를 알려 주세요.",
                      _evidence(catalog.sort_values("receipt", ascending=False).head(5)))
    if RECOVERY_Q.search(q) and not (exact or recent) and (group or stock):
        return _type_recovery(data, selected, title)
    if BASELINE_Q.search(q) and language.RANK_Q.search(q) and not receipts and not review:
        market = _market_context()
        if market is None:
            return Answer("확인불가", "최종 200개 기업의 주가·지수 자료를 읽을 수 없어요.")
        scope = title if label else "전체 선별 공시"
        result = _filing_reactions(selected, catalog, data.catalog, scope, window, order=_rank_order(q),
                                   limit=limit, exact=False, scaled=reaction_context.standardized_reactions(market, selected))
        if result.kind == "기업공시반응":
            result.stats["ranked_scope"] = scope
            result.summary = result.text = f"{scope}에서 공시 후 이틀 반응을 기업별 평소 변동성에 견준 순위예요."
        _add_event_context(result, data, q)
        return result
    if (stock or receipts) and (is_price or review or intent in {"기업공시반응", "특정공시반응"}):
        ranking = _rank_order(q) if language.RANK_Q.search(q) and not review else "최근순"
        if plan and plan.get("order") != "최근순" and ranking == "최근순":
            ranking = plan["order"]
        if exact or review or ranking != "최근순" or group is None or language.RECENT_REACTION_Q.search(q) or (
                recent and (RECOVERY_Q.search(q) or BASELINE_Q.search(q))):
            result = _filing_reactions(selected, catalog, data.catalog, title, window, order=ranking,
                                       limit=1 if receipts else limit, exact=exact)
            stats = result.stats or {}
            focus = stats.get("final_result", {}).get("focus_source")
            if focus and (parsed := parsed_source.load()) is not None:
                filing = next(data.catalog[data.catalog["receipt"].eq(focus["rcept_no"])].itertuples())
                stats["parsed_case"] = parsed_source.evidence_case(parsed, filing)
            if review and result.kind == "기업공시반응":
                result.note = "공시의 긍정·부정 여부와 기록된 주가 반응은 별개예요. " + result.note
            elif ranking in RANK_WORDS and not receipts and result.kind == "기업공시반응":   # 순위였다는 걸 문장에 밝힌다
                result.summary = result.text = f"{title}의 선별 공시 중 {RANK_WORDS[ranking]} 공시 {len(result.evidence)}건이에요."
            if group and not receipts and result.kind == "기업공시반응" and len(selected) < MIN_CASES:
                _add_overall(result, data, group, subtype, window, len(selected))
            _add_event_context(result, data, q)
            return result
    # 전체(또는 유형 전체)에서 반응 순위 — "전체 공시 중 CAR이 가장 크게 나온 건?" (기업을 지정하지 않은 순위 질문)
    moved = is_price or bool(re.search(r"오른|올랐|떨어|내린|하락|상승", q))
    if not stock and not receipts and moved and (language.RANK_Q.search(q) or (plan and plan.get("order") != "최근순"
                                                                                     and intent == "기업공시반응")):
        ranking = _rank_order(q)
        if ranking == "최근순":
            ranking = plan["order"] if plan and plan.get("order") in {"반응큰순", "상승큰순", "하락큰순"} else "반응큰순"
        if ranking == "반응큰순" and re.search(r"높|플러스|양수", q):
            ranking = "상승큰순"
        scope = f"{label} 선별 공시" if label else "전체 선별 공시"
        _t("규칙", f"기업 지정 없는 순위 질문 → {scope}에서 {ranking}")
        result = _filing_reactions(selected, catalog, data.catalog, scope, window, order=ranking, limit=limit, exact=False)
        result.stats = {**(result.stats or {}), "corp_name": None, "ranked_scope": scope}
        if result.kind == "기업공시반응":
            when = f"{period.label} " if period else ""
            result.summary = result.text = f"{when}{scope} 중 {RANK_WORDS[ranking]} 공시 {len(result.evidence)}건이에요."
        _add_event_context(result, data, q)
        return result
    if sector and not stock and not group and not receipts and (is_price or language.RECENT_Q.search(q)):
        _t("규칙", f"업종 '{sector[0]}' · 공시 종류 없음 → 업종 기업들의 최근 선별 공시와 반응")
        result = _filing_reactions(selected, catalog, data.catalog, title, window, order="최근순", limit=limit, exact=False)
        result.stats = {**(result.stats or {}), "corp_name": None}
        result.note = (f"‘{sector[0]}’ 업종 기업 {catalog['stock'].nunique()}곳의 최근 공시예요. 공시 종류를 붙이면"
                       f"(예: ‘{sector[0]} 기업 공급계약 공시 뒤 주가’) 같은 종류끼리 모아 볼 수 있어요. " + (result.note or ""))
        return result
    if (group and not stock and not receipts and re.search(r"최근|최신", q) and not re.search(r"반응|주가|어땠|올랐|떨어|오르", q)
            and re.search(r"보여|목록|거|것|[0-9]+\s*건|알려", q)):
        _t("규칙", "종류만 + '최근 거 보여줘' → 200개 기업의 그 종류 최근 공시(반응 분포 대신 목록)")
        result = _filing_reactions(selected, catalog, data.catalog, title, window, order="최근순", limit=limit, exact=False)
        result.stats = {**(result.stats or {}), "corp_name": None}
        return result
    if group and (is_price or intent == "이벤트반응" or not stock):
        if stock and selected.empty and not receipts:
            # 그 기업에 이 유형 공시가 없으면 '없다'로 끝내지 않고 전체 기업의 같은 유형 사례로 비교해 준다
            everyone = data.car[data.car["group"].eq(group)]
            if subtype:
                everyone = everyone[everyone["title"].str.contains(subtype[1], regex=True, na=False)]
            if period:
                everyone = everyone[period.contains(everyone["date"])]
            type_label = subtype[0] if subtype else (everyone["label"].iloc[0] if not everyone.empty else _group_label(data, group))
            _t("규칙", f"{label_of(data, stock)}에 {type_label} 선별 공시 없음 → 전체 기업 사례로")
            result = _distribution(everyone, f"전체 기업 · {type_label}", window, data.catalog, group, subtype)
            if result.kind != "이벤트반응":         # 그 기간에는 전체 기업에도 없음
                return Answer("확인불가", f"{label_of(data, stock)}에는 " + (f"{period.label}에 " if period else "")
                              + f"‘{type_label}’ 공시가 없어요" + (f". 같은 기간 다른 기업에도 없어요." if period else "."),
                              stats={"corp_name": label_of(data, stock)})
            if result.kind == "이벤트반응":         # 다른 기업 숫자를 그 기업 숫자로 오해하지 않게 첫 문장에 밝힌다
                lead = (f"{label_of(data, stock)}에는 ‘{type_label}’ 공시가 없어요"
                        + (f"({period.label})" if period else "") + ". 대신 200개 기업 전체의 같은 종류 공시를 보여 드려요. ")
                result.text = result.summary = lead + result.text
            result.note = (f"{label_of(data, stock)}에는 최종 자료에 이 유형({type_label}) 공시가 없어요. "
                           f"대신 다른 기업들의 같은 유형 공시 반응을 보여 드려요. " + (result.note or ""))
            result.stats = {**(result.stats or {}), "corp_name": label_of(data, stock)}
            return result
        result = _distribution(selected, title, window, data.catalog, group, subtype)
        n_own = ((result.stats or {}).get("final_result") or {}).get("stat", {}).get("n", 0)
        if stock and not receipts and n_own < MIN_CASES and result.kind == "이벤트반응":
            _add_overall(result, data, group, subtype, window, n_own)
        return result
    # "삼성전자 자기주식 공시 언제 나왔어?", "삼성전자 반기보고서는?" — 기업의 특정 공시가 언제 나왔는지(전체 목록에서)
    if stock and not receipts and not is_price and (WHEN_Q.search(q) or re.search(r"[은는]\s*[?？]?\s*$", q)
                                                   or (group and re.search(r"공시\s*[?？]?\s*$", q))
                                                   or re.search(r"적\s*(?:있|없)", q)):
        found = _titled_filings(fact_catalog, q, group, label_of(data, stock), period)
        if found is not None:
            return found
        if group:                              # 그 기업에 이 유형 공시가 없으면 되묻지 않고 '없다'고 답한다
            word = subtype[0] if subtype else data.car.loc[data.car["group"].eq(group), "label"].iloc[0]
            scope = period.label if period else f"2022년 ~ {AS_OF}"
            return Answer("사실조회", f"{label_of(data, stock)}의 ‘{word}’ 공시는 최종 목록({scope})에 없어요.",
                          note="다른 기업의 같은 공시 반응은 기업 이름 없이 공시 종류만 물어보면 볼 수 있어요.",
                          stats={"corp_name": label_of(data, stock)})
    if receipts or (stock and (language.RECENT_Q.search(q) or intent == "최근공시" or period)):
        # 기간을 물었으면 그 기간 안에서만 — 비어 있으면 다른 달로 바꿔 보여 주지 않고 없다고 말한다
        # 기간을 물었으면 그 기간 공시를 다(최대 LIST_ALL) — 10건만 보여 주던 문제(2026-11-24 화면 점검)
        rows = catalog.sort_values(["date", "receipt"], ascending=False).head(LIST_ALL if period else limit)
        if rows.empty:
            return Answer("확인불가", f"{title}에 해당하는 공시를 최종 목록에서 찾지 못했어요."
                          if period else "조건에 맞는 공시를 최종 목록에서 찾지 못했어요.",
                          note=f"최종 자료의 공시 접수일은 {AS_OF}까지예요." if period else "")
        if period:
            msg = f"{title}에 나온 공시는 모두 {len(catalog):,}건이에요" + (f". 최근 {len(rows)}건을 보여드려요." if len(catalog) > len(rows) else ".")
            return Answer("사실조회", msg, _evidence(rows), summary=msg,
                          stats={"corp_name": label, "final_result": {"kind": "list", "label": title,
                                                                      "rows": _display_rows(rows)}})
        found = (f"{title}의 공시는 모두 {len(catalog):,}건이에요"
                 + (f". 최근 {len(rows)}건을 보여드려요." if len(catalog) > len(rows) else ".")) if ALL_Q.search(q) \
            else f"{title}에서 공시 {len(rows)}건을 찾았어요."
        if receipts and len(rows) == 1:
            found = f"{title} 공시예요. 아래 원문에서 내용을 볼 수 있어요."
        return Answer("사실조회", found, _evidence(rows),
                      stats={"corp_name": label, "final_result": {"kind": "list", "label": title,
                                                                  "rows": _display_rows(rows)}})
    if period and not stock and not receipts and "공시" in q:
        return _frequency(catalog, title, selected=bool(group))
    # 공시를 가장 많이 낸 기업·달 — 최종 공시 목록 건수
    if not stock and re.search(r"(?:제일|가장)\s*많이\s*공시|공시\S*\s*(?:제일|가장)\s*많", q):
        by_month = bool(re.search(r"달|월", q))
        counts = (catalog.groupby(catalog["date"].dt.to_period("M")).size() if by_month
                  else catalog.groupby("name").size()).sort_values(ascending=False).head(10)
        key = "달" if by_month else "기업명"
        rows = [{key: str(k), "공시 수": int(v)} for k, v in counts.items()]
        msg = f"{title.replace('최종 공시 목록', '전체')}에서 공시가 가장 많았던 {'달' if by_month else '기업'}은 {rows[0][key]}({rows[0]['공시 수']:,}건)이에요."
        return Answer("사실조회", msg, summary=msg, note="최종 공시 목록(정정 포함)에서 접수번호 단위로 셌어요.",
                      stats={"table_title": f"공시 수 상위 10 ({'달' if by_month else '기업'}별)", "table": rows})
    if stock and group and not receipts:       # '네이버 자사주'처럼 기업 + 공시 종류만 → 그 기업의 같은 종류 반응
        result = _distribution(selected, title, window, data.catalog, group, subtype)
        n_own = ((result.stats or {}).get("final_result") or {}).get("stat", {}).get("n", 0)
        if result.kind == "이벤트반응" and n_own < MIN_CASES:
            _add_overall(result, data, group, subtype, window, n_own)
        if result.kind == "확인불가":
            return _titled_filings(fact_catalog, q, group, label, period) or result
        return result
    if group and not receipts:                 # '화장품 회사 실적'처럼 동사 없이 종류만 → 같은 종류의 반응
        return _distribution(selected, title, window, data.catalog, group, subtype)
    if stock and not receipts:                 # '삼성전자 공시 알려줘' → 최근 공시
        rows = catalog.sort_values(["date", "receipt"], ascending=False).head(limit)
        if not rows.empty:
            head = (f"{title}의 공시는 모두 {len(catalog):,}건이에요"
                    + (f". 최근 {len(rows)}건을 보여드려요." if len(catalog) > len(rows) else ".")) if ALL_Q.search(q) \
                else f"{title}에서 최근 공시 {len(rows)}건을 찾았어요."
            return Answer("사실조회", head, _evidence(rows),
                          stats={"corp_name": label, "final_result": {"kind": "list", "label": title,
                                                                      "rows": _display_rows(rows)}})
    word = re.fullmatch(r"\s*([가-힣A-Za-z]{2,6})\s*[?？.]?\s*", q)
    if word and not stock:                     # '삼성', 'SK', '현대'처럼 여러 기업이 걸리는 이름
        cands = [n for n in data.companies["name"].dropna().unique() if str(n).casefold().startswith(word[1].casefold())]
        if len(cands) > 1:
            shown = ", ".join(sorted(cands, key=len)[:8])
            return Answer("되묻기", f"‘{word[1]}’로 시작하는 기업이 {len(cands)}곳이에요. 어느 기업인가요?",
                          note=f"예: {shown}" + (" 등" if len(cands) > 8 else ""))
    unknown = re.match(r"^\s*([가-힣A-Za-z][가-힣A-Za-z0-9&.]{1,14}?)(?:의|은|는|이|가|에서)?\s+(?:최근\s*)?(?:공시|주가|실적|재무|자사주|배당)", q)
    if (unknown and not stock and not group and not sector and not NOT_COMPANY.search(unknown[1])
            and not re.search(r"전체|모든|최근|공시|주가|기업|회사|코스피|올해|작년|지난|이번|요즘|과거", unknown[1])):
        near = [n for n in data.companies["name"].dropna().unique()
                if len(unknown[1]) >= 3 and str(n).casefold().startswith(unknown[1].casefold())]
        return Answer("되묻기", f"‘{unknown[1]}’에 해당하는 기업을 최종 목록(코스피 200개, 금융사 제외)에서 찾지 못했어요."
                      + (f" 혹시 {', '.join(near[:3])}인가요?" if near else ""),
                      note="기업의 정식 이름을 알려 주세요. 해외 기업·코스닥 기업·금융사는 이 자료에 없어요.")
    return Answer("되묻기", "기업명이나 공시 유형을 조금 더 구체적으로 알려 주세요.",
                  note="예를 들어 ‘삼성전자 최근 공시 반응’이나 ‘공급계약 공시 뒤 주가가 어땠어?’를 물어볼 수 있어요.")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="공시그널 최종 에이전트에 질문하기")
    parser.add_argument("question")
    parser.add_argument("--json", action="store_true", help="답변과 근거·CAR 표를 JSON으로 출력")
    parser.add_argument("--with-llm", action="store_true", help="설정된 API로 질문 해석")
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    result = answer(args.question, use_llm=None if args.with_llm else False)
    if args.json:
        print(json.dumps({**result.to_dict(), "evidence": result.evidence, "stats": result.stats},
                         ensure_ascii=False, allow_nan=False))
    else:
        print(result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
