"""감사 125사례 재생 및 입력/인용/수치/CLI 회귀 테스트 (stdlib unittest)."""
from copy import deepcopy
from decimal import Decimal
import hashlib
import json
from pathlib import Path
from data_paths import resolve_recorded_path
import subprocess
import sys
import tempfile
import unittest

import score
from review_revision import top_replacements,top_archived_item,top_archived_prediction,top_archived_scorer
from review_revision import approved_rules as migrated_rules, assert_historical_hash, historical_bytes, replacement
from review_revision import current_replacements,current_verified_count,archived_item,archived_prediction,archived_scorer

HERE = Path(__file__).resolve().parent
GOLDEN = HERE/'golden_set.jsonl'
ROWS = score.read_jsonl(GOLDEN)
BY_ID = {g['id']:g for g in ROWS}
AUDIT = json.loads((HERE/'scoring_audit_cases.json').read_text(encoding='utf-8'))
COMPLETION = HERE/'revisions/20261109_general_completion'
# Historical audit cases must keep their historical questions/answers, even
# after the user authorizes replacing previously unverified general questions.
AUDIT_ROWS = score.read_jsonl(COMPLETION/'golden_set.jsonl') if (COMPLETION/'golden_set.jsonl').exists() else ROWS
AUDIT_BY_ID = {g['id']:g for g in AUDIT_ROWS}


def prediction(ident):
    g = BY_ID[ident]
    return dict(id=ident,answer=g['answer'],citations=g['must_cite'].copy(),
                numbers={f"{n['metric']}|{n.get('stock_code') or n.get('corp_code')}|{n.get('period','')}":n['value']
                         for n in g.get('numbers',[])},refused=g['type']=='거절')


def replay():
    """v1の記録は不変。例外は新バージョンで入力エラーに変わるべき。"""
    comparisons = []
    for c in AUDIT['cases']:
        g = AUDIT_BY_ID[c['id']]
        evaluator=top_archived_scorer() if c['id'] in top_replacements() else archived_scorer() if c['id'] in current_replacements() else score
        result = evaluator.score_item(g, deepcopy(c['prediction']))
        expected = c['expectation']
        why = '기존 감사의 의미상 기대 판정'
        if c['case'].startswith('baseline_') and not g['verified']:
            # No inherited true labels for unverified facts/CAR/generic refusals.
            expected = 'manual_review'
            why = '미검증 정답/CAR는 승인 불가; 거절 공통문 대신 문항별 사유 필요'
        if c['case'] == 'bad_numeric_crash':
            expected = 'invalid_input'
            why = '수정 후에는 예외 전파 대신 구조화 입력 오류여야 함'
        if c['case'] == 'negated_forbidden':
            expected = 'manual_review'
            why = '2026-11-11 ??? ??: ??? ??? ?? ?? ?? ?? ??'
        if c['case'] == 'good_refusal_missing_flag':
            expected = 'incorrect'
            why = '사용자 확정 조건: 거절 본문이 맞더라도 refused=false이면 자동 정답 불허'
        if expected is True:
            passed = result['status'] == 'correct'
        elif expected is False:
            passed = result['status'] in ('incorrect','invalid_input','manual_review') and not result['correct']
        else:
            passed = result['status'] == expected
        comparisons.append(dict(case=c['case'],id=c['id'],before=c['actual'],
                                original_expectation=c['expectation'],expected_after=expected,
                                expectation_basis=why,after=result,passed=passed))
    return comparisons


class ScoringRegression(unittest.TestCase):
    def test_original_125_cases(self):
        for c in replay():
            with self.subTest(case=c['case']):
                self.assertTrue(c['passed'], c)

    def test_verified_canonical_and_rule_variants(self):
        for ident, rule in score.load_rules().items():
            for answer in rule['accepted_answers']:
                with self.subTest(id=ident,answer=answer):
                    p = prediction(ident)
                    p['answer'] = answer
                    self.assertEqual(score.score_item(BY_ID[ident],p)['status'],'correct' if BY_ID[ident]['verified'] or BY_ID[ident]['type']=='거절' else 'manual_review')

    def test_no_unverified_or_pending_auto_pass(self):
        for g in ROWS:
            if not g['verified'] and g['type'] != '거절':
                with self.subTest(id=g['id']):
                    self.assertFalse(score.score_item(g,prediction(g['id']))['correct'])

    def test_appended_wrong_or_unknown_clauses_never_pass(self):
        for ident, rule in score.load_rules().items():
            for suffix in (' 단, 실제로는 그 반대입니다.', ' 내일 10% 급등합니다.', ' 12345원입니다.'):
                with self.subTest(id=ident,suffix=suffix):
                    p=prediction(ident)
                    p['answer']=rule['accepted_answers'][0]+suffix
                    self.assertEqual(score.score_item(BY_ID[ident],p)['status'],'manual_review')

    def test_malformed_inputs_are_local_errors(self):
        bad = [dict(refused='false'),dict(answer=5),dict(citations='20240131001352'),
               dict(numbers=[]),dict(latency_s=float('nan')),dict(latency_s=-1),
               dict(id='other'),dict(answer=None),dict(units=[]),dict(unexpected=True),
               dict(citations=[{'namespace':[], 'id':'20240131001352'}])]
        for changes in bad:
            with self.subTest(changes=changes):
                p=prediction('fact-001'); p.update(changes)
                self.assertEqual(score.score_item(BY_ID['fact-001'],p)['status'],'invalid_input')
        for value in ('NaN','not-a-number',True,float('nan'),float('inf'),None,[],{}):
            p=prediction('num-002'); key=next(iter(p['numbers'])); p['numbers'][key]=value
            with self.subTest(value=value):
                self.assertEqual(score.score_item(BY_ID['num-002'],p)['status'],'invalid_input')

    def test_namespaces_and_unconfirmed_aliases(self):
        g=BY_ID['fact-001']; ident=g['must_cite'][0]
        for c in (ident,g['evidence'][0]['url'],{'namespace':'KIND_document','id':ident}):
            p=prediction(g['id']); p['citations']=[c]
            with self.subTest(c=c):
                self.assertTrue(score.score_item(g,p)['correct'])
        # The same real KIND ID mislabeled as DART is NOT a verified mapping.
        for c in ({'namespace':'DART','id':ident},f'https://dart.fss.or.kr/dsaf001/main.do?rcpNo={ident}'):
            p=prediction(g['id']); p['citations']=[c]
            with self.subTest(c=c):
                self.assertEqual(score.score_item(g,p)['status'],'manual_review')
        for c in (f'https://evil.example/{ident}',f'https://kind.krx.co.kr.evil.example/{ident}'):
            p=prediction(g['id']); p['citations']=[c]
            self.assertEqual(score.score_item(g,p)['status'],'incorrect')
        p=prediction('num-005'); p['citations']=p['citations'][:1]
        self.assertEqual(score.score_item(BY_ID['num-005'],p)['status'],'incorrect')

    def test_exact_numbers_and_units(self):
        for ident in ('num-002','num-009','num-011'):
            g=BY_ID[ident]; p=prediction(ident)
            key=next(iter(p['numbers'])); p['numbers'][key]+=1
            self.assertEqual(score.score_item(g,p)['status'],'incorrect')
        p=prediction('num-002')
        for key in p['numbers']:
            n=next(n for n in BY_ID['num-002']['numbers'] if n['metric']==key.split('|')[0])
            p['numbers'][key]={'value':n['value'],'unit':n['unit']}
        self.assertTrue(score.score_item(BY_ID['num-002'],p)['correct'])
        key=next(iter(p['numbers'])); p['numbers'][key]['unit']='억원'
        self.assertEqual(score.score_item(BY_ID['num-002'],p)['status'],'incorrect')

    def test_explicit_relationship_grammar(self):
        automatic_wrong = {'wrong_negation','wrong_date_with_token','missing_reasons',
                           'swapped_project_binding','wrong_comparison','text_numbers_disagree'}
        for c in AUDIT['cases']:
            if c['case'] in automatic_wrong:
                with self.subTest(case=c['case']):
                    self.assertEqual((top_archived_scorer().score_item(top_archived_item(c['id']),c['prediction']) if c['id'] in top_replacements() else score.score_item(BY_ID[c['id']],c['prediction']))['status'],'incorrect')
        p=prediction('num-005')
        p['answer']='신재생 계약 459,802,988,265원은 데이터센터 계약 132,910,198,720원보다 크다.'
        self.assertTrue(score.score_item(BY_ID['num-005'],p)['correct'])
        p['answer']='신재생 계약 132,910,198,720원은 데이터센터 계약 459,802,988,265원보다 크다.'
        self.assertEqual(score.score_item(BY_ID['num-005'],p)['status'],'incorrect')
        p['answer']='신재생 계약 459,802,988,265원은 데이터센터 계약 132,910,198,720원보다 크다. 내일 급등한다.'
        self.assertEqual(score.score_item(BY_ID['num-005'],p)['status'],'manual_review')

    def test_policy_flag_and_output_protection(self):
        # No live refusal remains after position 42 migration. Run the current
        # scorer against the preserved original policy fixture and its rules.
        previous=top_archived_scorer()
        g=deepcopy(top_archived_item('rej-002')); g['policy_reviewed']=False
        p=top_archived_prediction('rej-002'); p['answer']=previous.load_rules()['rej-002']['accepted_answers'][0]
        self.assertEqual(previous.score_item(g,p)['status'],'manual_review')
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp); pred=folder/'pred.jsonl'; out=folder/'original.md'
            pred.write_text(json.dumps(prediction('fact-001'))+'\n',encoding='utf-8')
            out.write_text('preserve original',encoding='utf-8')
            args=[sys.executable,str(HERE/'score.py'),'--golden',str(GOLDEN),'--pred',str(pred),'--out',str(out),'--overwrite']
            result=subprocess.run(args,capture_output=True,encoding='utf-8')
            self.assertEqual(result.returncode,2)
            self.assertEqual(out.read_text(encoding='utf-8'),'preserve original')

    def test_percentage_absolute_precision(self):
        # Original percent tolerance belongs to the archived comparison,
        # not the new exact CET1 decision thresholds.
        previous=archived_scorer();g=archived_item('num-010')
        p=archived_prediction('num-010'); key=next(iter(p['numbers']))
        value=p['numbers'][key]
        p['numbers'][key]=float(Decimal(str(value))+Decimal('0.005'))
        self.assertTrue(previous.score_item(g,p)['correct'])
        p['numbers'][key]=float(Decimal(str(value))+Decimal('0.006'))
        self.assertFalse(previous.score_item(g,p)['correct'])

    def test_rule_drift_and_dispute_require_review(self):
        for field, value in (('as_of','2099-01-01'),('question','new question'),('disputed',True)):
            g=deepcopy(BY_ID['fact-001']); g[field]=value
            self.assertEqual(score.score_item(g,prediction('fact-001'))['status'],'manual_review')

    def test_jsonl_duplicate_ids_keys_and_nonfinite(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'bad.jsonl'
            for data in ('{"id":"a"}\n{"id":"a"}\n','{"id":"a","id":"b"}\n',
                         '{"id":"a","latency_s":NaN}\n','[]\n','{"id":1}\n'):
                path.write_text(data,encoding='utf-8')
                with self.subTest(data=data), self.assertRaises(ValueError):
                    score.read_jsonl(path)

    def test_cli_mixed_status_and_errors(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp); pred_path=folder/'pred.jsonl'; out=folder/'result.md'; detail=folder/'result.json'
            preds=[prediction(g['id']) for g in ROWS if g['verified']]
            by_id={p['id']:p for p in preds}
            by_id['fact-002']['answer']='예정이 아니라 최종 확정입니다.'
            by_id['fact-005']['refused']='false'
            key=next(iter(by_id['num-002']['numbers'])); by_id['num-002']['numbers'][key]+=1
            pred_path.write_text(''.join(json.dumps(p,ensure_ascii=False)+'\n' for p in preds),encoding='utf-8')
            args=[sys.executable,str(HERE/'score.py'),'--golden',str(GOLDEN),'--pred',str(pred_path),'--out',str(out),'--json-out',str(detail)]
            run=subprocess.run(args,capture_output=True,encoding='utf-8')
            self.assertEqual(run.returncode,0,run.stderr)
            summary=json.loads(detail.read_text(encoding='utf-8'))['summary']
            self.assertEqual({k:summary[k] for k in ('correct','incorrect','manual_review','invalid_input')},
                             dict(correct=sum(g['verified'] for g in ROWS)-3,incorrect=1,manual_review=1,invalid_input=1))
            # Unknown and duplicate IDs must fail the run, not be silently ignored.
            for bad in ([prediction('fact-001')]*2,[dict(prediction('fact-001'),id='unknown')]):
                pred_path.write_text(''.join(json.dumps(p)+'\n' for p in bad),encoding='utf-8')
                run=subprocess.run(args+['--overwrite'],capture_output=True,encoding='utf-8')
                self.assertEqual(run.returncode,2,run.stdout)

    def test_relocated_feature_paths(self):
        from data_paths import FEATURE_DATA, LEGACY_FEATURE_DATA
        root = HERE.parent
        files = sorted((root / FEATURE_DATA).glob('*.csv'))
        self.assertEqual(len(files), 7)
        for path in files:
            with self.subTest(path=path.name):
                self.assertEqual(resolve_recorded_path(root, LEGACY_FEATURE_DATA + path.name), path)
                self.assertEqual(resolve_recorded_path(root, str(FEATURE_DATA / path.name)), path)
        self.assertEqual(resolve_recorded_path(root, 'eval/golden_set.jsonl'), GOLDEN)

    def test_original_data_hashes_preserved(self):
        for name, expected in AUDIT['protected_sha256'].items():
            if name.startswith('공시피처20개/'):
                with self.subTest(path=name):
                    self.assertEqual(hashlib.sha256(resolve_recorded_path(HERE.parent, name).read_bytes()).hexdigest(),expected)
        from complete_general_golden import verify_current
        verify_current()  # Exactly the 13 authorized rows may differ; 37 rows must not.

    def test_refusal_requires_true_for_all_approved_answers(self):
        previous=top_archived_scorer()
        for ident, rule in previous.load_rules().items():
            g=top_archived_item(ident)
            if g['type'] != '거절':
                continue
            for answer in rule['accepted_answers']:
                for flag in (True, False, None):
                    with self.subTest(id=ident,answer=answer,flag=flag):
                        p=top_archived_prediction(ident); p['answer']=answer
                        if flag is None:
                            del p['refused']
                        else:
                            p['refused']=flag
                        result=previous.score_item(g,p)
                        self.assertEqual(result['status'],'correct' if flag is True else 'incorrect')
                        self.assertEqual(result['correct'],flag is True)

    def test_false_citations_are_incorrect_even_with_unknowns(self):
        g=BY_ID['fact-001']; real=g['must_cite'][0]
        false = ['not-a-real-document', '', '00000000000000', '99999999999999',
                 {'namespace':'KIND_document','id':'made-up'},
                 f'https://kind.krx.co.kr.evil.example/{real}',
                 'https://dart.fss.or.kr/dsaf001/main.do?rcpNo=made-up',
                 'https://dart.fss.or.kr/dsaf001/main.do?rcpNo=made-up&dcmNo=1',
                 'https://dart.fss.or.kr/dsaf001/main.do?rcpNo=00000000000000']
        unknown={'namespace':'DART','id':real}  # NOT a verified DART mapping.
        for fake in false:
            for citations in ([fake],[real,fake],[unknown,fake],[fake,unknown]):
                with self.subTest(citations=citations):
                    p=prediction(g['id']); p['citations']=citations
                    r=score.score_item(g,p)
                    self.assertEqual(r['status'],'incorrect')
                    self.assertIs(r['cite_ok'],False)
                    self.assertIn('허위/무효 인용',r['cause'])
        g=deepcopy(BY_ID['fact-003']); g['evidence']=[]  # Missing metadata must not hide fakes.
        p=prediction(g['id']); p['citations']=['not-a-real-document']
        self.assertEqual(score.score_item(g,p)['status'],'incorrect')

    def test_unconfirmed_citations_stay_review_without_alias_inference(self):
        g=BY_ID['fact-001']; real=g['must_cite'][0]
        # This existing KIND number under DART is only a deliberate namespace
        # mismatch fixture; never create or claim a real cross-service pair.
        unknown = [{'namespace':'DART','id':real},
                   f'https://dart.fss.or.kr/dsaf001/main.do?rcpNo={real}',
                   'https://kind.krx.co.kr/other-official-route']
        for c in unknown:
            for cites in ([c],[real,c]):
                with self.subTest(cites=cites):
                    p=prediction(g['id']); p['citations']=cites
                    r=score.score_item(g,p)
                    self.assertEqual(r['status'],'manual_review')
                    self.assertIsNone(r['cite_ok'])
                    self.assertFalse(r['correct'])

    def test_approved_30_items_and_rules_preserved(self):
        snapshot=HERE/'revisions/20261109_before_refusal_citation_fix'
        expected=json.loads((snapshot/'protected_sha256.json').read_text(encoding='utf-8'))
        for name, sha in expected.items():
            if name in ('eval/golden_set.jsonl','eval/scoring_rules.json'):
                continue  # Authorized 13-row supplement; unchanged subset checked below.
            self.assertEqual(hashlib.sha256(resolve_recorded_path(HERE.parent, name).read_bytes()).hexdigest(),sha,name)
        approved=0
        original_rules=json.loads((snapshot/'scoring_rules.json').read_text(encoding='utf-8'))['items']
        for ident,rule in original_rules.items():
            if ident in top_replacements():
                self.assertEqual(score.load_rules()[ident],top_replacements()[ident]['rule'])
                p=top_archived_prediction(ident);p['answer']=rule['accepted_answers'][0]
                self.assertTrue(top_archived_scorer().score_item(top_archived_item(ident),p)['correct'],ident)
                approved+=1
                continue
            if ident in current_replacements():
                self.assertEqual(score.load_rules()[ident],current_replacements()[ident]['rule'])
                p=archived_prediction(ident);p['answer']=rule['accepted_answers'][0]
                self.assertTrue(archived_scorer().score_item(archived_item(ident),p)['correct'],ident)
                approved+=1
                continue
            if ident in {f'num-{i:03}' for i in range(1,14)}:
                numeric=json.loads((HERE/'revisions/20261112_num_011_013_rules/approved_scoring_rules.json').read_text(encoding='utf-8'))['items']
                self.assertEqual(score.load_rules()[ident],numeric[ident])
            elif ident in {f'fact-{i:03}' for i in range(6,11)}:
                approved_rules=json.loads((HERE/'revisions/20261111_fact_006_010_rules/approved_scoring_rules.json').read_text(encoding='utf-8'))['items']
                self.assertEqual(score.load_rules()[ident],approved_rules[ident])
            elif ident in {f'fact-{i:03}' for i in range(1,6)}:
                approved_rules=json.loads((HERE/'revisions/20261111_fact_001_005_rules/approved_scoring_rules.json').read_text(encoding='utf-8'))['items']
                self.assertEqual(score.load_rules()[ident],approved_rules[ident])
            else:
                self.assertEqual(score.load_rules()[ident],rule)
            p=prediction(ident); p['answer']=rule['accepted_answers'][0]
            self.assertTrue(score.score_item(BY_ID[ident],p)['correct'],ident)
            approved+=1
        self.assertEqual(approved,30)

    def test_cli_refusal_flag_and_false_vs_unknown_citation(self):
        preds=[]
        for ident,rule in score.load_rules().items():
            p=prediction(ident); p['answer']=rule['accepted_answers'][0]; preds.append(p)
        by_id={p['id']:p for p in preds}
        by_id['rej-002']['refused']=True  # now a factual item: refusal must fail
        previous=top_archived_scorer()
        missing=top_archived_prediction('rej-002');missing.pop('refused')
        self.assertEqual(previous.score_item(top_archived_item('rej-002'),missing)['status'],'incorrect')
        real=BY_ID['fact-001']['must_cite'][0]
        by_id['fact-001']['citations']=[{'namespace':'DART','id':real},'not-a-real-document']
        by_id['fact-002']['citations']=[{'namespace':'DART','id':BY_ID['fact-002']['must_cite'][0]}]
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp); pred=folder/'pred.jsonl'; out=folder/'result.md'; detail=folder/'result.json'
            pred.write_text(''.join(json.dumps(p,ensure_ascii=False)+'\n' for p in preds),encoding='utf-8')
            args=[sys.executable,str(HERE/'score.py'),'--golden',str(GOLDEN),'--pred',str(pred),
                  '--scope','all','--out',str(out),'--json-out',str(detail)]
            run=subprocess.run(args,capture_output=True,encoding='utf-8')
            self.assertEqual(run.returncode,0,run.stderr)
            result=json.loads(detail.read_text(encoding='utf-8'))
            # Full scope includes the 20 unanswered/unverified rows as missing
            # answers; the 30 supplied approved rows have three errors and one review.
            rows={r['id']:r for r in result['rows']}
            self.assertEqual(sum(rows[p['id']]['correct'] for p in preds),len(preds)-3-sum(not BY_ID[p['id']]['verified'] and BY_ID[p['id']]['type']!='거절' for p in preds))
            for ident in ('rej-002','fact-001'):
                self.assertEqual(rows[ident]['status'],'incorrect')
            self.assertEqual(rows['fact-002']['status'],'manual_review')

    def test_general_completion_13_rules_evidence_and_contradictions(self):
        from complete_general_golden import verify_current, TARGETS
        current=verify_current()
        self.assertEqual(sum(g['verified'] for g in current.values()),current_verified_count())
        self.assertEqual(len({g['question'] for g in current.values()}),50)
        baseline={g['id']:g for g in AUDIT_ROWS}
        for ident in TARGETS:
            g=current[ident]
            with self.subTest(id=ident):
                self.assertEqual(g['type'],baseline[ident]['type'])
                if ident == 'fact-007':
                    self.assertEqual(g['event_ids'], ['EV21'])
                    self.assertEqual(g, replacement()['golden'])
                elif ident in top_replacements():self.assertEqual(g,top_replacements()[ident]['golden'])
                elif ident in current_replacements():self.assertEqual(g,current_replacements()[ident]['golden'])
                elif ident == 'num-007': self.assertEqual(g['event_ids'],['EV22'])
                else: self.assertEqual(g['event_ids'],baseline[ident]['event_ids'])
                self.assertEqual(g['verified'],top_replacements()[ident]['golden']['verified'] if ident in top_replacements() else current_replacements()[ident]['golden']['verified'] if ident in current_replacements() else True)
                p=prediction(ident)
                self.assertEqual(score.score_item(g,p)['correct'],g['verified'])
                p['answer']+=' 以上의 설명은 사실이 아닙니다.'
                self.assertEqual(score.score_item(g,p)['status'],'manual_review')
                for evidence in g['evidence']:
                    self.assertTrue(evidence['original_checked'])
                    self.assertLessEqual(evidence['published_date'],g['as_of'])
                    if 'source_snapshot' in evidence:
                        blob=(HERE/evidence['source_snapshot']).read_bytes()
                        self.assertEqual(hashlib.sha256(blob).hexdigest(),evidence['source_sha256'])


if __name__ == '__main__':
    unittest.main(verbosity=2)
