"""Last three numerical comparisons and the preceding twenty-item boundary."""
from copy import deepcopy
from decimal import Decimal
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import unittest

import score
from review_revision import top_replacements
from review_revision import approved_rules as migrated_rules, assert_historical_hash, historical_bytes, replacement
from test_scoring import BY_ID, prediction
from review_revision import archived_item,archived_prediction,archived_scorer
_current_prediction=prediction
BY_ID=dict(BY_ID,**{f'num-{i:03}':archived_item(f'num-{i:03}') for i in range(11,14)})
def prediction(ident):
    return archived_prediction(ident) if ident in {'num-011','num-012','num-013'} else _current_prediction(ident)

HERE=Path(__file__).resolve().parent
REV=HERE/'revisions/20261112_num_011_013_rules'
IDS={f'num-{i:03}' for i in range(11,14)}
CASES=[]

def case(i,label,text,expected,**changes):
    CASES.append(dict(id=f'num-{i:03}',case=label,answer=text,expected=expected,changes=changes))

for i in range(11,14):
    ident=f'num-{i:03}';g=BY_ID[ident]
    case(i,'canonical',g['answer'],'correct')
    case(i,'unknown_paraphrase','자료에 따르면 후자가 해당합니다.','manual_review')
    case(i,'wrong_company','삼성전자의 금액이 더 큽니다.','manual_review')
    case(i,'contradictory_append',g['answer']+' 실제로는 반대입니다.','manual_review')
    p=prediction(ident); key=next(iter(p['numbers']))
    for label,value in [('wrong_number',p['numbers'][key]+1),('wrong_unit',dict(value=p['numbers'][key],unit='USD'))]:
        nums=deepcopy(p['numbers']);nums[key]=value
        case(i,'structured_'+label,g['answer'],'incorrect',numbers=nums)
    nums=deepcopy(p['numbers']);metric,corp,period=key.split('|')
    nums[f'{metric}|{corp}|1999-01-01']=nums.pop(key)
    case(i,'structured_wrong_period',g['answer'],'incorrect',numbers=nums)
    nums=deepcopy(p['numbers']);nums[f'{metric}|999999|{period}']=nums.pop(key)
    case(i,'structured_wrong_owner',g['answer'],'incorrect',numbers=nums)
    case(i,'missing_citation',g['answer'],'incorrect',citations=[])
    case(i,'invented_denominator',g['answer']+' 분모는 100주입니다.','manual_review')

for i,text in [(11,'타법인 증권 취득자금이 더 큽니다.'),(12,'한화오션의 신주 수가 더 많습니다.')]:
    for label,changes in [('concise_with_numbers',{}),('concise_empty_numbers',dict(numbers={})),
                          ('concise_absent_numbers',dict(numbers=None))]:
        case(i,label,text,'correct',**changes)
    for suffix in [' 금액은 1원입니다.',' 비교 대상은 삼성전자입니다.',' 기준일은 1999-01-01입니다.',' 실제 집행을 완료했습니다.']:
        case(i,'unapproved_addition',text+suffix,'manual_review')
    case(i,'unapproved_addition_no_numbers',text+' 금액은 1원입니다.','incorrect',numbers={})
    case(i,'concise_missing_cite',text,'incorrect',numbers={},citations=[])
    p=prediction(f'num-{i:03}');key=next(iter(p['numbers']))
    nums=deepcopy(p['numbers']);nums[key]+=1
    case(i,'concise_wrong_payload',text,'incorrect',numbers=nums)
    nums=deepcopy(p['numbers']);nums.pop(key)
    case(i,'partial_payload_still_required',text,'incorrect',numbers=nums)

eleven='타법인 증권 취득자금 13008.4억원이 시설자금 3541억원보다 큽니다.'
case(11,'exact_eok',eleven,'correct')
case(11,'exact_jo','타법인 증권 취득자금 1.30084조원이 시설자금 0.3541조원보다 큽니다.','correct')
case(11,'dated','삼성SDI의 2025-05-19 공시상 '+eleven,'correct')
for label,old,new in [('wrong_amount','13008.4','13008.5'),('wrong_unit','13008.4억원','13008.4조원'),
                      ('reversed','큽니다','작습니다'),('swapped_values','3541억원','13008.4억원')]:
    case(11,label,eleven.replace(old,new),'incorrect')
case(11,'wrong_date','삼성SDI의 2025-04-09 공시상 '+eleven,'incorrect')
case(11,'wrong_entity','삼성전자의 2025-05-19 공시상 '+eleven,'incorrect')
case(11,'execution_claim',eleven+' 실제 지출 완료액입니다.','manual_review')
case(11,'opposite_conclusion','시설자금이 더 큽니다.','manual_review')
case(11,'missing_required_numbers_not_applicable','타법인 증권 취득자금이 더 큽니다.','correct',numbers={})

twelve='한화오션 8948.55만주가 삼성SDI 1182.1만주보다 많습니다.'
case(12,'exact_man_shares',twelve,'correct')
case(12,'exact_eok_shares','한화오션 0.894855억주가 삼성SDI 0.11821억주보다 많습니다.','correct')
case(12,'dated','한화오션 2023-08-23 공시의 8948.55만주가 삼성SDI 2025-05-19 공시의 1182.1만주보다 많습니다.','correct')
for label,old,new in [('wrong_quantity','8948.55','8948.56'),('wrong_unit','8948.55만주','8948.55억주'),
                      ('direction','많습니다','적습니다'),('swapped_quantity','1182.1','8948.55')]:
    case(12,label,twelve.replace(old,new),'incorrect')
case(12,'wrong_date','한화오션 2023-11-06 공시의 8948.55만주가 삼성SDI 2025-05-19 공시의 1182.1만주보다 많습니다.','incorrect')
case(12,'completed',twelve+' 발행완료 신주 수입니다.','incorrect')
case(12,'planned',twelve+' 발행예정 신주 수입니다.','correct')
case(12,'other_company','한화오션 8948.55만주가 삼성전자 1182.1만주보다 많습니다.','manual_review')
case(12,'conflated_event',twelve+' 두 회사의 같은 증자 사건입니다.','manual_review')

thirteen='2026-07-09는 미확정이므로 확정 계약금액을 기입하지 않습니다. 2026-09-08 확정 공시의 계약금액은 4,697,159,508,000원입니다. 계약일은 2026-09-07이고 공개일은 2026-09-08입니다.'
case(13,'complete_core',thirteen,'correct')
case(13,'concise_complete','7월 9일에는 미확정으로 확정액을 기입하지 않습니다. 9월 8일 확정 공시금액은 4,697,159,508,000원이며 계약일은 9월 7일입니다.','correct')
case(13,'exact_jo',thirteen.replace('4,697,159,508,000원','4.697159508조원'),'correct')
case(13,'exact_eok',thirteen.replace('4,697,159,508,000원','46971.59508억원'),'correct')
for label,old,new in [('wrong_amount','4,697,159,508,000','4,697,159,508,001'),('wrong_unit','4,697,159,508,000원','4,697,159,508,000억원'),
                      ('wrong_early_date','2026-07-09','2026-07-08'),('wrong_state','미확정','확정'),
                      ('early_amount_allowed','기입하지 않습니다','기입합니다'),('wrong_contract_day','2026-09-07','2026-09-08')]:
    case(13,label,thirteen.replace(old,new),'incorrect')
case(13,'wrong_publication_day',thirteen.replace('공개일은 2026-09-08','공개일은 2026-09-07'),'incorrect')
case(13,'swapped_dates',thirteen.replace('계약일은 2026-09-07이고 공개일은 2026-09-08','계약일은 2026-09-08이고 공개일은 2026-09-07'),'incorrect')
case(13,'missing_amount','7월 9일 미확정, 9월 8일 확정 공시입니다. 계약일은 9월 7일입니다.','manual_review')
case(13,'missing_early_state','9월 8일 공시금액은 4,697,159,508,000원이며 계약일은 9월 7일입니다.','manual_review')
case(13,'missing_contract_day','7월 9일에는 미확정이며 9월 8일 확정 공시금액은 4,697,159,508,000원입니다.','manual_review')
case(13,'missing_publication_day','7월 9일에는 미확정이며 계약금액은 4,697,159,508,000원이고 계약일은 9월 7일입니다.','manual_review')
case(13,'missing_numeric_payload',thirteen,'incorrect',numbers={})
case(13,'approximate_not_exact',thirteen.replace('4,697,159,508,000원','4.7조원'),'incorrect')
case(13,'wrong_project',thirteen+' 신규 선박 시설투자 금액과 같은 값입니다.','manual_review')
case(13,'completed_cash',thirteen+' 전액 실제 집행된 불변 금액입니다.','manual_review')
case(13,'actual_payment_instead_of_contract',thirteen.replace('확정 공시의 계약금액','확정 공시의 실제 지급완료액'),'manual_review')
case(13,'bp_not_applicable',thirteen.replace('4,697,159,508,000원','46971.59508bp'),'manual_review')

def before_module():
    spec=importlib.util.spec_from_file_location('before_num011013',REV/'score.py')
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    module.RULE_PATH=REV/'scoring_rules.json'
    return module

def compare():
    old=before_module();previous=archived_scorer();results=[]
    for c in CASES:
        p=prediction(c['id']);p['answer']=c['answer'];p.update(deepcopy(c['changes']))
        if p.get('numbers',{}) is None:p.pop('numbers')
        result=previous.score_item(BY_ID[c['id']],p)
        results.append(dict(c,before=old.score_item(BY_ID[c['id']],p)['status'],after=result['status'],
                            cause=result['cause'],passed=result['status']==c['expected']))
    return results

def previous_twenty():
    """All approved expressions and meaningful negative cases before/after."""
    old=before_module();items=json.loads((REV/'scoring_rules.json').read_text(encoding='utf-8'))['items']
    rows=[]
    for prefix in ['fact','num']:
        for i in range(1,11):
            ident=f'{prefix}-{i:03}'
            if ident in {'fact-007','num-007','num-010'}: continue  # Replacements have dedicated migration regressions.
            for text in items[ident]['accepted_answers']:
                for missing in [False,True]:
                    p=dict(prediction(ident),answer=text)
                    if missing:p['numbers']={}
                    for label, answer in [('approved',text),('appended',text+' 사실은 반대입니다.')]:
                        p['answer']=answer
                        a=old.score_item(BY_ID[ident],p)['status'];b=score.score_item(BY_ID[ident],p)['status']
                        rows.append(dict(id=ident,case=label,numbers_omitted=missing,before=a,after=b,passed=a==b))
    return rows

class Num011013Regression(unittest.TestCase):
    def test_before_after_cases(self):
        for c in compare():
            with self.subTest(id=c['id'],case=c['case']):self.assertTrue(c['passed'],c)

    def test_previous_twenty_identical_and_score_unchanged(self):
        self.assertEqual((HERE/'score.py').read_bytes(),(REV/'score.py').read_bytes())
        for c in previous_twenty():
            with self.subTest(**c):self.assertTrue(c['passed'])

    def test_exactly_three_rule_changes_and_protected_inputs(self):
        old=json.loads((REV/'scoring_rules.json').read_text(encoding='utf-8'))
        current=json.loads((HERE/'scoring_rules.json').read_text(encoding='utf-8'))
        approved=json.loads((REV/'approved_scoring_rules.json').read_text(encoding='utf-8'))
        approved=migrated_rules(approved)
        self.assertEqual(current,approved)
        # The original three-rule revision remains asserted on its saved approved snapshot.
        historical=json.loads((REV/'approved_scoring_rules.json').read_text(encoding='utf-8'))
        self.assertEqual({i for i in old['items'] if old['items'][i]!=historical['items'][i]},IDS)
        for i in old['items']:
            if i not in top_replacements() and i not in {'fact-007','num-007','num-010','num-011','num-012','num-013'}: self.assertEqual(old['items'][i]['fingerprint'],current['items'][i]['fingerprint'])
        for name,sha in json.loads((REV/'protected_sha256.json').read_text(encoding='utf-8')).items():
            assert_historical_hash(HERE.parent/name,sha)

    def test_omission_exception_only_explicit_complete_answers(self):
        for ident,rule in score.load_rules().items():
            old=json.loads((REV/'scoring_rules.json').read_text(encoding='utf-8'))['items'].get(ident,{})
            optional=rule.get('numbers_optional_answers',[])
            if ident not in ['num-010','num-011','num-012','num-013']:self.assertEqual(optional,old.get('numbers_optional_answers',[]),ident)
            for text in optional:
                self.assertIn(text,rule['accepted_answers'])
                p=dict(prediction(ident),answer=text,numbers={})
                self.assertEqual(score.score_item(BY_ID[ident],p)['status'],'correct')
                for extra in [' 추가 사실은 미상입니다.',' 금액은 1원입니다.',' 실제로는 반대입니다.']:
                    self.assertNotEqual(score.score_item(BY_ID[ident],dict(p,answer=text+extra))['status'],'correct')
        self.assertNotIn('numbers_optional_answers',score.load_rules()['num-013'])

    def test_sources_and_exact_conversions(self):
        for e in BY_ID['num-013']['evidence']:
            raw=(HERE/e['source_snapshot']).read_bytes()
            self.assertEqual(hashlib.sha256(raw).hexdigest(),e['source_sha256'])
        self.assertEqual(Decimal('13008.4')*10**8,1300840000000)
        self.assertEqual(Decimal('0.3541')*10**12,354100000000)
        self.assertEqual(Decimal('8948.55')*10000,89485500)
        self.assertEqual(Decimal('1182.1')*10000,11821000)
        self.assertEqual(Decimal('4.697159508')*10**12,4697159508000)
        self.assertEqual(89485500-11821000,77664500)

if __name__=='__main__':unittest.main()
