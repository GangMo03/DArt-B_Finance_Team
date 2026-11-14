"""Portable v1 regression, independent of full HTML and session index snapshots."""
import hashlib,json,unittest
from pathlib import Path
from unittest.mock import patch
import score,eda_fixture
from citation_sources import required_citations
from prepare_v1 import ROOT,REV,OUT

def prediction(g):
    return dict(id=g['id'],answer=g['answer'],citations=required_citations(g),refused=False,
        numbers={f"{n['metric']}|{n.get('stock_code') or n.get('corp_code')}|{n['period']}":n['value'] for n in g.get('numbers',[])})

class V1Preparation(unittest.TestCase):
    def test_all_facts_ids_and_approval_preserved(self):
        before=score.read_jsonl(REV/'before/eval/golden_set.jsonl');now=score.read_jsonl(ROOT/'eval/golden_set.jsonl')
        self.assertEqual(len(now),50);self.assertEqual(sum(g['verified'] for g in now),50)
        for a,b in zip(before,now):
            expected=dict(a);expected.setdefault('human_final_answer_review_status','PENDING')
            evidence_rows=json.loads((OUT/'evidence_manifest.json').read_text(encoding='utf-8'))
            if a['id'] in {r['id'] for r in evidence_rows}:
                expected['evidence_manifest']='v1_preparation_20261114/evidence_manifest.json'
                expected['evidence_manifest_sha256']=hashlib.sha256((OUT/'evidence_manifest.json').read_bytes()).hexdigest()
            self.assertEqual(expected,b)
            self.assertEqual(b['human_final_answer_review_status'],'PENDING')
    def test_only_source_requirements_changed_in_rules(self):
        old=json.loads((REV/'before/eval/scoring_rules.json').read_text(encoding='utf-8'))['items']
        affected={'fact-007','num-012','list-004','chg-001','chg-004'}
        for ident,rule in score.load_rules().items():
            base=dict(rule);groups=base.pop('required_source_groups',None)
            self.assertEqual(base,old[ident]);self.assertEqual(bool(groups),ident in affected)
    def test_canonical_all_50(self):
        for g in score.read_jsonl(ROOT/'eval/golden_set.jsonl'):
            with self.subTest(id=g['id']):self.assertEqual(score.score_item(g,prediction(g))['status'],'correct')
    def test_no_unrelated_partial_and_checked_citations(self):
        for g in score.read_jsonl(ROOT/'eval/golden_set.jsonl'):
            groups=score.load_rules()[g['id']].get('required_source_groups')
            if not groups:continue
            p=prediction(g)
            for cites in [[],['https://www.korea.kr/news/unrelated'],['https://example.com/claim'],['20260709800131']]:
                self.assertEqual(score.score_item(g,dict(p,citations=cites))['status'],'manual_review')
            if len(groups)>1:self.assertEqual(score.score_item(g,dict(p,citations=p['citations'][:1]))['status'],'manual_review')
            self.assertEqual(score.score_item(g,dict(p,citations=['00000000000000']))['status'],'incorrect')
            self.assertEqual(score.score_item(g,p)['status'],'correct')
    def test_correct_source_does_not_approve_wrong_answer(self):
        g=next(g for g in score.read_jsonl(ROOT/'eval/golden_set.jsonl') if g['id']=='fact-007');p=prediction(g)
        for a in [g['answer']+' 실제로는 인하했다.',g['answer'].replace('9.7','99.7')]:
            self.assertFalse(score.score_item(g,dict(p,answer=a))['correct'])
    def test_fixture_integrity_without_html(self):
        original=Path.read_bytes
        def read(p):
            if p.resolve()==(ROOT/'actual_eda.html').resolve():raise FileNotFoundError('virtual absence')
            return original(p)
        with patch.object(Path,'read_bytes',read):
            data=eda_fixture.load();self.assertEqual(data['cutoff'],'2026-06-30');self.assertEqual(len(data['rows']),81)
            self.assertNotIn('20260908800128',data['receipt_universe'])
    def test_fixture_known_selection_values(self):
        data=eda_fixture.load();by={r[0]:dict(zip(data['columns'],r)) for r in data['rows']}
        r=by['20250507800786'];self.assertEqual(r['event_date'],'2025-05-08');self.assertAlmostEqual(r['car1']*100,4.72834808)
    def test_all_13_body_links(self):
        rows=json.loads((OUT/'evidence_manifest.json').read_text(encoding='utf-8'));self.assertEqual(len(rows),13)
        for r in rows:
            self.assertEqual(r['status'],'BODY_RELATION_AND_HASH_CONFIRMED');self.assertTrue(all(t['found'] for t in r['term_checks']))
            self.assertEqual(hashlib.sha256((ROOT/r['source_snapshot']).read_bytes()).hexdigest(),r['sha256'])
    def test_all_160_evidence_paths_resolve(self):
        from evidence_sources import resolve
        count=0
        for g in score.read_jsonl(ROOT/'eval/golden_set.jsonl'):
            for e in g['evidence']:
                self.assertTrue(resolve(g,e).is_file());count+=1
        self.assertEqual(count,160)

if __name__=='__main__':unittest.main()
