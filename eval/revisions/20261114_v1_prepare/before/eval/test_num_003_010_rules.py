"""Question-level requirements, exact full statements and conservative fallback."""
from copy import deepcopy
import hashlib
import importlib.util
import json
from pathlib import Path
import unittest

import score
from review_revision import top_replacements
from review_revision import approved_rules as migrated_rules, assert_historical_hash, historical_bytes, replacement
from test_scoring import BY_ID, prediction
from review_revision import historical_num007, LATEST
from review_revision import archived_item,archived_prediction,archived_scorer
_current_prediction=prediction
BY_ID=dict(BY_ID,**{'num-010':archived_item('num-010')})
def prediction(ident):
    return archived_prediction(ident) if ident=='num-010' else _current_prediction(ident)

HERE = Path(__file__).resolve().parent
REV = HERE / 'revisions/20261112_num_003_010_rules'
IDS = {f'num-{i:03}' for i in range(3, 11)}
CASES = []

def case(i, label, text, expected, **changes):
    CASES.append(dict(id=f'num-{i:03}', case=label, answer=text, expected=expected, changes=changes))

for i, text in [(3,'주주환원 목적 금액이 더 큽니다.'), (4,'아니요. 조달 계획은 오히려 축소됐습니다.'),
                (5,'11월 26일 신재생 계약의 금액이 더 큽니다.'), (6,'공개매수가가 인상됐습니다.'),
                (8,'해외법인 포함 총액이 본사 계약액보다 큽니다.'), (10,'HD현대중공업의 비율이 더 큽니다.')]:
    case(i, 'concise_with_numbers', text, 'correct')
    case(i, 'concise_without_numbers', text, 'correct', numbers={})
    case(i, 'concise_missing_numeric_field', text, 'correct', numbers=None)
    for suffix in [' 실제로는 반대입니다.', ' 금액은 1원입니다.', ' 1999년 공시입니다.', ' 다른 계약을 비교했습니다.']:
        case(i, 'contradictory_append', text+suffix, 'manual_review')
    p=prediction(f'num-{i:03}'); key=next(iter(p['numbers']))
    wrong=deepcopy(p['numbers']); wrong[key]+=1
    case(i,'concise_wrong_structured_value',text,'incorrect',numbers=wrong)
    wrong=deepcopy(p['numbers']); wrong[key]={'value':wrong[key],'unit':'USD'}
    case(i,'concise_wrong_structured_unit',text,'incorrect',numbers=wrong)
    case(i,'concise_missing_citation',text,'incorrect',citations=[])

for i in range(6,11):
    case(i,'canonical',(historical_num007() if i==7 else BY_ID[f'num-{i:03}'])['answer'],'correct')
    case(i,'unknown_expression','해당 자료를 좀 더 종합해서 판단해야 합니다.','manual_review')
    case(i,'wrong_company','삼성전자의 수치가 더 큽니다.','manual_review')
    case(i,'wrong_period','1999-01-01 기준입니다. '+BY_ID[f'num-{i:03}']['answer'],'manual_review')
    case(i,'contradictory_canonical',BY_ID[f'num-{i:03}']['answer']+' 실제로는 반대입니다.','manual_review')
    p=prediction(f'num-{i:03}'); key=next(iter(p['numbers']))
    for label, values in [('wrong_value',dict(p['numbers'],**{key:p['numbers'][key]+1})),
                          ('wrong_unit',dict(p['numbers'],**{key:{'value':p['numbers'][key],'unit':'USD'}}))]:
        case(i,label,p['answer'],'incorrect',numbers=values)

case(6,'natural_conversion','공개매수가는 83만원에서 89만원으로 인상됐습니다.','correct')
case(6,'wrong_price','공개매수가는 84만원에서 89만원으로 인상됐습니다.','incorrect')
case(6,'wrong_unit','공개매수가는 83억원에서 89만원으로 인상됐습니다.','incorrect')
case(6,'direction','공개매수가는 83만원에서 89만원으로 인하됐습니다.','incorrect')
case(6,'swapped_dates','공개매수가는 2024-10-11의 83만원에서 2024-10-02의 89만원으로 인상됐습니다.','incorrect')
case(6,'execution_not_offer','실제 매입 집행금액은 83만원에서 89만원으로 늘었습니다.','manual_review')
seven='같은 범위가 아닙니다. 회사 자체 취득예정은 3,623,075주이고 Troika 포함 공동 공개매수 예정은 최대 4,140,657주입니다. 비율 분모는 발행주식총수 20,703,283주입니다.'
case(7,'core_without_optional_percent',seven,'correct')
for label, old, new in [('wrong_company_quantity','3,623,075','4,140,657'),('wrong_joint_quantity','4,140,657','3,623,075'),
                        ('actual_not_planned','취득예정','실제취득'),('wrong_state','공개매수 예정','공개매수 완료'),
                        ('wrong_bound','최대','최소'),('wrong_denominator','20,703,283','20,703,284')]:
    case(7,label,seven.replace(old,new),'incorrect')
case(7,'missing_required_quantities','같은 범위가 아닙니다.','manual_review')
case(7,'missing_required_denominator','회사 자체 3,623,075주와 공동 최대 4,140,657주입니다.','manual_review')
eight='본사 계약액 24865.79757834억원보다 사우디 법인 포함 총액 약 47000억원이 큽니다. 본사 계약액은 총액에 포함됩니다.'
case(8,'exact_conversion',eight,'correct')
for label,old,new in [('wrong_amount','24865.79757834','24865.79757835'),('wrong_unit','24865.79757834억원','24865.79757834조원'),
                       ('direction','큽니다','작습니다'),('wrong_scope','총액에 포함됩니다','총액에 포함되지 않습니다')]:
    case(8,label,eight.replace(old,new),'incorrect')
case(8,'approx_not_exact','본사 계약액 2.49조원보다 사우디 법인 포함 총액 약 4.7조원이 큽니다. 본사 계약액은 총액에 포함됩니다.','incorrect')
case(8,'sum_double_count','본사와 전체를 합한 총 수주액은 7.19조원입니다.','manual_review')
case(9,'natural','확정 구매는 40대이며 옵션은 10대입니다.','correct')
case(9,'core_counts','확정 구매 40대가 옵션 10대보다 많습니다.','correct')
case(9,'wrong_quantity','확정 구매 50대가 옵션 10대보다 많습니다.','incorrect')
case(9,'swapped','확정 구매는 10대이고 옵션은 40대입니다.','incorrect')
case(9,'direction','확정 구매 40대가 옵션 10대보다 적습니다.','incorrect')
case(9,'wrong_unit','확정 구매 40억원이 옵션 10억원보다 많습니다.','manual_review')
case(9,'completion','확정 구매 40대의 인도가 이미 완료됐습니다.','manual_review')
case(9,'omits_counts','확정 구매가 더 많습니다.','manual_review')
case(10,'ratio_without_unasked_years','HD현대중공업 16.96%가 LS ELECTRIC 2.92%보다 큽니다.','correct')
case(10,'basis_point_conversion','HD현대중공업 1696bp가 LS ELECTRIC 292bp보다 큽니다.','correct')
case(10,'wrong_ratio','HD현대중공업 16.95%가 LS ELECTRIC 2.92%보다 큽니다.','incorrect')
case(10,'wrong_unit','HD현대중공업 16.96bp가 LS ELECTRIC 2.92%보다 큽니다.','incorrect')
case(10,'direction','HD현대중공업 16.96%가 LS ELECTRIC 2.92%보다 작습니다.','incorrect')
case(10,'wrong_base_year','HD현대중공업 16.96%가 LS ELECTRIC 2.92%보다 큽니다. 각각 2024년과 2024년 연결 매출 기준입니다.','incorrect')

def compare():
    spec=importlib.util.spec_from_file_location('before_num003010',REV/'score.py')
    before=importlib.util.module_from_spec(spec); spec.loader.exec_module(before)
    before.RULE_PATH=REV/'scoring_rules.json'
    spec=importlib.util.spec_from_file_location('zinc_historical_regression',HERE/'score.py')
    zinc=importlib.util.module_from_spec(spec);spec.loader.exec_module(zinc)
    zinc.RULE_PATH=LATEST/'before/eval/scoring_rules.json'
    previous=archived_scorer()
    rows=[]
    for c in CASES:
        g=historical_num007() if c['id']=='num-007' else BY_ID[c['id']]
        p=prediction(c['id'])
        if c['id']=='num-007':
            p=dict(id=g['id'],answer=g['answer'],citations=g['must_cite'],numbers={f"{n['metric']}|{n['stock_code']}|{n['period']}":n['value'] for n in g['numbers']},refused=False)
            # Generated numeric-error fixtures must use the historical numeric keys.
            if c['case']=='wrong_value':c=deepcopy(c);k=next(iter(p['numbers']));c['changes']['numbers']=dict(p['numbers'],**{k:p['numbers'][k]+1})
            if c['case']=='wrong_unit':c=deepcopy(c);k=next(iter(p['numbers']));c['changes']['numbers']=dict(p['numbers'],**{k:{'value':p['numbers'][k],'unit':'USD'}})
        p['answer']=c['answer']; p.update(deepcopy(c['changes']))
        if p.get('numbers',{}) is None: p.pop('numbers')
        old=before.score_item(g,p)['status']
        result=(zinc if c['id']=='num-007' else previous if c['id']=='num-010' else score).score_item(g,p)
        rows.append(dict(c,before=old,after=result['status'],cause=result['cause'],passed=result['status']==c['expected']))
    return rows

class Num003010Regression(unittest.TestCase):
    def test_before_after_cases(self):
        for row in compare():
            with self.subTest(id=row['id'],case=row['case'],answer=row['answer']):
                self.assertTrue(row['passed'],row)

    def test_only_eight_rules_and_no_original_data_changed(self):
        old=json.loads((REV/'scoring_rules.json').read_text(encoding='utf-8'))
        approved=json.loads((HERE/'revisions/20261112_num_011_013_rules/approved_scoring_rules.json').read_text(encoding='utf-8'))
        approved=migrated_rules(approved)
        current=json.loads((HERE/'scoring_rules.json').read_text(encoding='utf-8'))
        self.assertEqual(current,approved)
        self.assertEqual(set(old['items']) | {f'resp-{i:03}' for i in range(1,7)} | {ident for ident, patch in top_replacements().items() if patch.get('prior_rule') is None},set(current['items']))
        for ident, rule in old['items'].items():
            if ident in top_replacements():
                self.assertEqual(current['items'][ident],top_replacements()[ident]['rule']);continue
            if ident in {'num-007','num-010','num-011','num-012','num-013'}:
                self.assertEqual(current['items'][ident],migrated_rules(old)['items'][ident]);continue
            if ident == 'fact-007':
                self.assertEqual(current['items'][ident], replacement()['rule'])
                continue
            if ident not in IDS and ident not in {'num-011','num-012','num-013'}: self.assertEqual(rule,current['items'][ident],ident)
            if ident != 'fact-007': self.assertEqual(rule['fingerprint'],current['items'][ident]['fingerprint'])
        for name, digest in json.loads((REV/'protected_sha256.json').read_text(encoding='utf-8')).items():
            assert_historical_hash(HERE.parent/name,digest)

    def test_numeric_exception_is_exact_and_scoped(self):
        for ident,rule in score.load_rules().items():
            optional=rule.get('numbers_optional_answers',[])
            for text in optional:
                self.assertIn(text,rule['accepted_answers'])
                p=dict(prediction(ident),answer=text,numbers={})
                self.assertEqual(score.score_item(BY_ID[ident],p)['status'],'correct')
                for suffix in [' 실제 금액은 다릅니다.',' 기준일은 1999-01-01입니다.']:
                    self.assertNotEqual(score.score_item(BY_ID[ident],dict(p,answer=text+suffix))['status'],'correct')
            if ident not in IDS and ident not in {'num-011','num-012'}: self.assertFalse(optional,ident)
        # Unrelated numeric requirements, including num-001/002 and fact-010,
        # remain strict; partial payloads cannot silently waive absent fields.
        for ident in ['num-001','num-002','num-007','num-009','fact-010']:
            self.assertEqual(score.score_item(BY_ID[ident],dict(prediction(ident),numbers={}))['status'],'incorrect')
        p=prediction('num-003');p['answer']='주주환원 목적 금액이 더 큽니다.';p['numbers'].pop(next(iter(p['numbers'])))
        self.assertEqual(score.score_item(BY_ID['num-003'],p)['status'],'incorrect')

    def test_scorer_delta_is_only_the_authorized_numeric_hook(self):
        # Check the exact allowed code delta, rather than rewriting old hashes
        # or silently removing all scorer preservation assertions.
        old=(REV/'score.py').read_text(encoding='utf-8')
        current=(HERE/'score.py').read_text(encoding='utf-8')
        expected=old.replace(
            'def number_check(g: dict, p: dict) -> tuple[bool | None, list[str]]:',
            'def number_check(g: dict, p: dict, *, allow_omission: bool = False) -> tuple[bool | None, list[str]]:')
        expected=expected.replace("    given, units = p.get('numbers', {}), p.get('units', {})\n",
            "    given, units = p.get('numbers', {}), p.get('units', {})\n"
            '    # Only an explicitly approved, complete comparison conclusion may omit the\n'
            '    # entire numeric payload. Supplied values/units still use the strict checks.\n'
            '    if allow_omission and not given and not units:\n'
            '        return None, []\n')
        expected=expected.replace('    num_ok, number_errors = number_check(g, p)',
            "    rule = load_rules().get(g['id'], {})\n"
            "    allow_omission = (status == 'correct'\n"
            "                      and rule.get('fingerprint') == rubric_fingerprint(g)\n"
            "                      and norm(p['answer']) in {norm(s) for s in rule.get('numbers_optional_answers', [])})\n"
            '    num_ok, number_errors = number_check(g, p, allow_omission=allow_omission)')
        self.assertEqual(current,expected)

    def test_local_originals_and_arithmetic(self):
        for ident in ['num-006','num-007','num-008']:
            for evidence in (historical_num007() if ident=='num-007' else BY_ID[ident])['evidence']:
                blob=(HERE/evidence['source_snapshot']).read_bytes()
                self.assertEqual(hashlib.sha256(blob).hexdigest(),evidence['source_sha256'])
        self.assertEqual(890000-830000,60000)
        self.assertEqual(round(3623075/20703283*100,1),17.5)
        self.assertEqual(round(4140657/20703283*100,1),20.0)

if __name__ == '__main__': unittest.main()
