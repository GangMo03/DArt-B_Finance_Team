"""Field mappings and explicit table labels for the 33 schema families."""
from __future__ import annotations

# Existing field identities whose meanings are constant within the given family.
LEGACY = {
    "PERFORMANCE": "change_reason:change_reason",
    "OUTLOOK": "forecast_sales:forecast_value forecast_operating_profit:forecast_value forecast_orders:forecast_value forecast_basis:basis",
    "BUSINESS_PLAN": "plan_title:plan_title plan_content:milestone plan_investment:planned_amount",
    "COMMERCIAL_CONTRACT": "contract_name:project counterparty:counterparty contract_amount:amount recent_sales_krw:recent_sales_krw revenue_ratio_pct:revenue_ratio_pct contract_start:start_date contract_end:end_date contract_signed_date:decision_date termination_date:termination_date",
    "CAPITAL_CHANGE": "shares_before_issue:shares_before issue_shares:shares_changed reduction_shares:shares_changed reduction_shares_before:shares_before reduction_shares_after:shares_after reduction_pct:ratio_pct issue_price_confirmed:price issue_price_estimated:price issue_price_unspecified:price offering_method:method record_date:record_date payment_date:payment_date purpose:purpose",
    "STAKE_DEAL": "issuer_name:issuer transacted_shares:shares_changed shares:shares_changed transaction_amount:transaction_amount post_transaction_shares:shares_after holding_pct:holding_pct equity_base:equity_base equity_ratio_pct:equity_ratio_pct closing_date:closing_date purpose:purpose counterparty:counterparty",
    "ASSET_PROJECT": "asset_or_project:asset_or_project project_type:project_type transaction_amount:transaction_amount equity_base:equity_base equity_ratio_pct:equity_ratio_pct purpose:purpose counterparty:counterparty period_start:start_date period_end:end_date closing_date:closing_date",
    "SHARE_TRADE": "shares:shares treasury_shares:shares treasury_budget:budget_amount trade_amount:trade_amount planned_price:price method:method trade_method:method purpose:purpose period_start:start_date period_end:end_date start_date:start_date end_date:end_date security_type:security_class",
    "OWNERSHIP": "controller_before:holder_before controller_after:holder_after change_date:effective_date change_reason:cause",
    "DISCLOSURE_RESPONSE": "rumor_claim:issue inquiry_topic:issue rumor_source:source rumor_date:source_date company_response:answer reply_deadline:next_update_date",
    "DIVIDEND": "dividend_type:dividend_type payment_form:payment_form dividend_per_share:dividend_per_share dividend_total_krw:total_amount dividend_yield_pct:dividend_yield_pct record_date:record_date payment_date:payment_date board_date:board_date",
    "CREDIT_SUPPORT": "amount:amount counterparty:counterparty equity_base:equity_base equity_ratio_pct:equity_ratio_pct period_start:start_date period_end:end_date",
    "LOAN": "amount:amount counterparty:counterparty equity_base:equity_base equity_ratio_pct:equity_ratio_pct period_start:start_date period_end:end_date purpose:purpose interest_pct:interest_pct",
    "BOND": "bond_amount:transaction_amount issue_amount:transaction_amount coupon_rate_pct:coupon_pct yield_to_maturity_pct:yield_pct coupon_pct:coupon_pct yield_pct:yield_pct maturity_date:maturity_date offering_method:method conversion_price:conversion_price payment_date:payment_date period_start:interest_start_date period_end:interest_end_date",
    "REORGANIZATION": "counterparty:counterparty purpose:purpose transaction_ratio:ratio transaction_method:method effective_date:effective_date",
    "TENDER": "offeror:offeror offer_price:offer_price period_start:start_date period_end:end_date",
    "LEGAL": "case_number:case_number court:court claimant:claimant case_date:case_date case_content:case_content",
}
LEGACY = {family: dict(token.split(":", 1) for token in value.split()) for family, value in LEGACY.items()}

# '|' separates spelling variants of the same field. These expressions are data, matched exactly
# after punctuation, units, whitespace and ordinal prefixes are stripped.
TABLE = {
    "PERFORMANCE": {
        "reporting_basis":"재무제표의종류|회계기준", "change_reason":"변동주요원인|변경사유|매출액또는손익구조변동주요원인",
    },
    "OUTLOOK": {"basis":"전망또는예측의근거|전망근거|추정근거", "target_period":"전망기간|예측기간"},
    "BUSINESS_PLAN": {"plan_title":"장래계획사항|계획명|제목","milestone":"주요일정|추진일정|추진계획",
                      "planned_amount":"예상투자금액|투자예정금액", "target_period":"목표기간|계획기간"},
    "COMMERCIAL_CONTRACT": {"project":"체결계약명|해지계약명|계약명|사업명|공사명",
      "counterparty":"계약상대|계약상대방|발주처|발주회사",
      "amount":"확정계약금액|계약금액|해지금액|공사예정금액|예상계약금액|수주금액|마일스톤수령금액",
      "revenue_ratio_pct":"매출액대비|최근매출액대비|매출액대비비율","recent_sales_krw":"최근매출액",
      "start_date":"시작일|계약시작일","end_date":"종료일|계약종료일",
      "decision_date":"계약(수주)일자|계약체결일|선정일|수주일자", "termination_date":"해지일자","terms":"주요계약조건|계약조건|해지사유"},
    "CAPITAL_CHANGE": {"shares_before":"변경전발행주식총수|증자전발행주식총수|감자전발행주식수|분할전발행주식수|감자전주식수",
      "shares_after":"변경후발행주식총수|감자후발행주식수|분할후발행주식수|감자후주식수",
      "shares_changed":"소각주식수|소각할주식의수|신주발행주식수|변경주식수|감자주식수",
      "capital_before":"변경전자본금|감자전자본금","capital_after":"변경후자본금|감자후자본금",
      "ratio_pct":"감자비율|증자비율|변경비율","record_date":"감자기준일|신주배정기준일|기준일",
      "effective_date":"효력발생일|소각예정일|감자효력발생일|변경상장예정일",
      "payment_date":"납입일","method":"증자방식|감자방법|소각방법",
      "price":"확정발행가|예정발행가|신주발행가액","purpose":"감자사유|증자목적|소각목적",
      "purpose_facilities_krw":"시설자금","purpose_opex_krw":"운영자금","purpose_debt_krw":"채무상환자금",
      "purpose_securities_krw":"타법인증권취득자금","purpose_other_krw":"기타자금"},
    "STAKE_DEAL": {"issuer":"발행회사명|회사명","shares_changed":"취득주식수|처분주식수|양수주식수|양도주식수",
       "transaction_amount":"취득금액|처분금액|양수금액|양도금액|양수도금액","shares_after":"소유주식수",
       "holding_pct":"소유비율|지분비율","equity_ratio_pct":"자기자본대비","closing_date":"취득예정일자|처분예정일자|양수예정일자|양도예정일자",
       "purpose":"취득목적|처분목적|양수목적|양도목적","counterparty":"거래상대방"},
    "ASSET_PROJECT": {"asset_or_project":"투자대상|자산명|자산의명칭","transaction_amount":"투자금액|취득금액|처분금액|양수금액|양도금액",
                      "equity_ratio_pct":"자기자본대비","purpose":"투자목적|취득목적|처분목적","counterparty":"거래상대방",
                      "start_date":"시작일|투자시작일","end_date":"종료일|투자종료일","closing_date":"취득예정일자|처분예정일자"},
    "SHARE_TRADE": {"shares":"취득예정주식수|처분예정주식수|거래예정주식수|거래수량","budget_amount":"취득예정금액|처분예정금액|계약금액",
                    "purpose":"취득목적|처분목적","method":"취득방법|처분방법|거래방법","start_date":"시작일|개시일","end_date":"종료일"},
    "OWNERSHIP": {"holder_before":"변경전최대주주|변경전최대주주등","holder_after":"변경후최대주주|변경후최대주주등",
                  "effective_date":"변경일자|변경일","cause":"변경사유"},
    "DISCLOSURE_RESPONSE": {"issue":"풍문또는보도의내용|조회공시요구내용","source":"풍문또는보도의매체","source_date":"풍문또는보도의발생일자|조회공시요구일",
        "answer":"풍문또는보도에대한해명내용|풍문또는보도의내용에대한해명내용|답변내용","next_update_date":"재공시예정일|공시시한"},
    "DIVIDEND": {"dividend_type":"배당구분","dividend_per_share":"1주당배당금|주당배당금","total_amount":"배당금총액",
                 "dividend_yield_pct":"시가배당율|시가배당률","record_date":"배당기준일","payment_date":"배당금지급예정일자|배당금지급일","board_date":"이사회결의일"},
    "CREDIT_SUPPORT": {"debtor":"채무자|피보증인|담보제공받는자","creditor":"채권자","beneficiary":"담보제공상대방|보증상대방",
       "amount":"채무보증금액|담보설정금액|담보금액|담보제공금액|인수채무금액|채무인수금액|채무(차입)금액|채무금액",
       "equity_ratio_pct":"자기자본대비","start_date":"시작일|보증개시일","end_date":"종료일|보증종료일","collateral":"담보제공재산|담보재산"},
    "LOAN": {"counterparty":"대여상대방|거래상대방|차입처","amount":"대여금액|차입금액|단기차입금증가금액|차입금증가액|차입금감소액|거래금액",
             "interest_pct":"이자율|이율|금리","previous_balance":"차입전금액|변경전|변동전","updated_balance":"차입후금액|변경후|변동후",
             "start_date":"시작일|거래일자","end_date":"종료일|만기일|상환기일","purpose":"금전대여목적|차입목적|거래의목적"},
    "PREPAYMENT": {"payee":"지급상대방|선급금지급상대방|선급금지급대상|지급대상|상대방","amount":"선급금|선급금지급금액|선급금액|지급금액",
                   "equity_ratio_pct":"자기자본대비","contract":"관련계약|계약명","payment_date":"지급일|지급예정일","reason":"지급목적|지급사유|선급금지급목적"},
    "BOND": {"security_type":"사채의종류|발행채권종류","tranche":"회차|사채의회차","issuer":"발행회사|발행인",
      "counterparty":"인수인|거래상대방","face_amount":"권면총액|사채의권면(전자등록)총액|사채권면총액",
      "transaction_amount":"발행금액|취득금액|상환금액|사채취득금액","coupon_pct":"표면이자율|표면금리",
      "yield_pct":"만기이자율|만기수익률","conversion_price":"전환가액|교환가액|행사가액",
      "payment_date":"납입일|취득일자|상환일","maturity_date":"사채만기일|만기일","purpose":"자금조달목적|취득목적"},
    "RIGHT_EXERCISE": {"tranche":"회차","amount":"신주인수권행사금액|전환청구금액|행사금액",
      "price":"전환가액|교환가액|행사가액|행사가격","shares":"발행주식수|신주인수권행사주식수|행사주식수|청구주식수",
      "remaining_amount":"미행사신주인수권잔액|미행사잔액","exercise_date":"행사일|행사일자|청구일자|통지일","listing_date":"상장예정일|상장일"},
    "REORGANIZATION": {"acquirer":"존속회사|인수회사","counterparty":"합병상대회사|양수도상대방|거래상대방",
      "target":"양도영업|양수영업|분할대상부문","ratio":"합병비율|분할비율|교환비율","amount":"양수도가액|양도가액|양수가액","method":"합병방법|분할방법",
      "effective_date":"합병기일|분할기일|영업양수도일자","purpose":"합병목적|분할목적|양도목적|양수목적"},
    "GROUP_MEMBERSHIP": {"parent":"지주회사명|모회사명","subsidiary":"자회사명|회사명|계열회사명",
       "holding_before_pct":"편입전지분율|변경전지분율","holding_after_pct":"편입후지분율|변경후지분율",
       "asset_ratio_pct":"자산총액비중|자산총액대비비중|자산비중","effective_date":"편입일자|탈퇴일자|변경일자","reason":"편입사유|탈퇴사유|변경사유"},
    "STOCK_OPTION": {"beneficiaries":"부여대상자|부여대상|부여대상자(명)","shares":"당해부여주식수|부여주식수|부여할주식의수",
      "price":"행사가격|행사가액","decision_date":"부여일자|부여일|이사회결의일","exercise_start":"행사기간시작일|시작일",
      "exercise_end":"행사기간종료일|종료일","method":"부여방법"},
    "TENDER": {"offeror":"공개매수자","target":"공개매수대상회사|대상주식","offer_price":"공개매수가격","offered_shares":"공개매수예정수량",
      "accepted_shares":"응모주식수|매수주식수","start_date":"공개매수시작일","end_date":"공개매수종료일","conditions":"공개매수조건"},
    "GOVERNANCE": {"meeting_body":"의결기구","agenda":"안건|부의안건|제목","decision":"결의내용|의결결과|결의결과",
      "meeting_date":"주주총회일자|개최일자|개최일|이사회결의일","effective_date":"시행일자|시행일","change":"변경내용|정관변경내용"},
    "EXECUTIVE": {"executive_before":"변경전|변경전대표이사|변경전대표집행임원","executive_after":"변경후|변경후대표이사|변경후대표집행임원",
      "effective_date":"변경일자|변경일|선임일자","reason":"변경사유|선임사유","method":"대표이사체제|변경후대표체제"},
    "LEGAL": {"case_number":"사건번호","court":"관할법원|관할기관|법원","claimant":"원고(신청인)|원고|신청인","respondent":"피고|피신청인",
      "claim_amount":"청구금액","case_date":"제기·신청일자|판결·결정일자|판결일자|신청일자","case_content":"청구내용|판결·결정내용|판결내용|결정내용"},
    "MARKET_STATUS": {"authority":"거래소|조치기관","action":"조치내용|지정내용|정지내용","market":"소속시장|시장구분",
      "affected_security":"대상종목|대상증권","reason":"정지사유|해제사유|지정사유|조치사유","notice_date":"지정예고일|통지일",
      "start_date":"정지일시|정지일자|지정일|적용일","end_date":"해제일시|해제일자","penalty":"부과벌점|제재금"},
    "MISCONDUCT": {"actor":"횡령등관련자|횡령·배임관련자|혐의자|관련자","authority":"수사기관|부과기관|관할기관",
      "event":"혐의내용|사실내용|발생내용|처분내용","amount":"횡령금액|배임금액|발생금액|혐의금액|벌금액|부과금액",
      "event_date":"발생일자|확인일자|부과일자","action":"향후대책|향후조치"},
    "INSOLVENCY": {"company":"해산법인명|대상회사|회사명","court":"관할법원","process":"해산내용|결정내용|절차",
      "decision_date":"해산사유발생일|신청일자|결정일자","effective_date":"효력발생일","reason":"해산사유|신청사유"},
    "BUSINESS_STOP": {"affected_segment":"중단분야|생산중단분야|영업정지분야|거래처명|거래중단대상|생산재개분야",
      "revenue":"중단분야매출액|중단분야의매출액|영업정지금액|거래중단금액","revenue_ratio_pct":"매출액대비|매출액대비비율",
      "start_date":"생산중단일자|중단일자|영업정지일자|거래중단일자","end_date":"생산재개일자|생산재개예정일자|재개일자",
      "reason":"생산중단사유|중단사유|정지사유|생산재개사유","response":"향후대책|향후조치"},
    "ACCIDENT": {"worksite":"발생장소|사고장소|발생사업장|사업장명","incident":"재해내용|사고내용|중대재해내용",
      "event_date":"발생일자|사고발생일|재해발생일|발생일시","casualties":"인명피해|인명피해현황|피해현황",
      "damage_amount":"재해발생금액|재해발생금액추정|피해금액|피해추정금액","response":"향후대책|향후조치"},
    "DERIVATIVE": {"product_type":"파생상품종류|파생상품의종류|상품명","period":"발생기간|거래기간",
      "loss_amount":"손실발생금액|손실금액|거래손실금액|평가손실금액|파생상품거래손실금액","equity_ratio_pct":"자기자본대비",
      "reason":"손실발생주요원인|손실발생원인|발생사유"},
    "PRODUCT_MILESTONE": {"product":"제품명|품목명|신약명|임상시험약","indication":"적응증|대상질환|대상질환명(적응증)",
      "market":"대상국가|국가|허가국가","authority":"허가기관|품목허가기관|신청기관|승인기관|임상승인기관","trial_phase":"임상단계|임상시험단계",
      "status":"허가상태|진행상태","result":"임상시험결과|임상결과|허가결과","event_date":"승인일자|허가일자|신청일자|확인일자"},
    "IP": {"right_title":"특허명칭|특허명|상표명","registration_number":"특허등록번호|특허번호|특허출원번호|출원번호|등록번호",
      "jurisdiction":"특허국가|출원국가|등록국가","holder":"특허권자|권리자","event_date":"특허취득일자|취득일자|등록일자","application":"특허활용계획|활용계획"},
    "DONATION": {"recipient":"출연대상|기부대상|후원대상|지원대상","amount":"출연금액|기부금액|후원금액|지원금액",
      "purpose":"출연목적|기부목적|후원목적","decision_date":"이사회결의일|결정일","payment_date":"출연일자|지급일자|기부일자"},
    "DR": {"market":"발행시장|발행지역|발행국가|상장시장","depository":"예탁기관|예탁은행",
      "receipt_count":"발행증권예탁증권수량|증권예탁증권발행수량|발행DR수|발행수량",
      "underlying_share_count":"원주수|원주식수","conversion_ratio":"교환비율|전환비율|DR과원주와의비율",
      "price":"1DR당발행가액|1DR당발행가액(통화단위)|발행가액","payment_date":"납입일","listing_date":"상장예정일|상장일"},
}

MONEY_KEYS = set("transaction_amount amount total_amount face_amount budget_amount trade_amount damage_amount loss_amount claim_amount planned_amount previous_balance updated_balance capital_before capital_after recent_sales_krw equity_base revenue purpose_facilities_krw purpose_opex_krw purpose_debt_krw purpose_securities_krw purpose_other_krw".split())
SHARE_KEYS = set("shares shares_before shares_after shares_changed offered_shares accepted_shares underlying_share_count shares_cumulative".split())
PRICES = {"price", "offer_price", "conversion_price", "dividend_per_share"}
SUPPLEMENTAL_KEYS = {"evidence_title", "evidence_text", "evidence_date"}
FIN_METRICS = {"sales","operating_profit","profit_before_tax","net_income","parent_net_income","operating_indicator"}
PURPOSE_KEYS = {"purpose_facilities_krw","purpose_opex_krw","purpose_debt_krw","purpose_securities_krw","purpose_other_krw"}

def kind(field):
    if field in MONEY_KEYS: return "money"
    if field in PRICES: return "price"
    if field in SHARE_KEYS: return "shares"
    if field == "receipt_count": return "DR"
    if field.endswith("_pct"): return "pct"
    if field.endswith("_date"): return "date"
    return "text"
