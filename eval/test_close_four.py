"""Official four-item closure, temporal/scoping errors, and preservation."""
import hashlib
import json
import subprocess
import unittest
import score
from close_four import OUT,IDS
from close_four_revision import ROOT,REV,replacements
from hmm_final_revision import before as hmm_before


def prediction(g,answer=None):
    return dict(id=g['id'],answer=g['answer'] if answer is None else answer,citations=__import__('citation_sources').required_citations(g),numbers={},refused=False)


class FourClosure(unittest.TestCase):
    def test_other_46_rows_rules_approvals_and_ids(self):
        a=(REV/'before/eval/golden_set.jsonl').read_bytes().splitlines(keepends=True);b=hmm_before(ROOT/'eval/golden_set.jsonl').splitlines(keepends=True)
        self.assertEqual(len(b),50);self.assertEqual(sum(json.loads(x)['verified'] for x in b),49)
        ar=json.loads((REV/'before/eval/scoring_rules.json').read_text(encoding='utf-8'))['items'];br=json.loads(hmm_before(ROOT/'eval/scoring_rules.json'))['items']
        for x,y in zip(a,b):
            old,now=json.loads(x),json.loads(y)
            if old['id'] not in IDS:self.assertEqual(x,y);self.assertEqual(ar[old['id']],br[old['id']])
            else:
                for k in ['id','event_ids','group_ids','sample_ids','as_of','importance_approved','human_materiality_approved','human_final_answer_review_status','human_approval_scope']:
                    self.assertEqual(old.get(k),now.get(k),(now['id'],k))
        self.assertEqual([json.loads(x)['id'] for x in b if not json.loads(x)['verified']],['num-013'])

    def test_canonical_wrong_and_uninterpretable_answers(self):
        for p in replacements().values():
            g=p['golden']
            for a in p['rule']['accepted_answers']:self.assertEqual(score.score_item(g,prediction(g,a))['status'],'correct')
            for a in p['negative_answers']:self.assertEqual(score.score_item(g,prediction(g,a))['status'],'incorrect')
            for a in [g['answer']+' すべて完了。','목표 50% 18조원 0.6317462 8000억원']:
                self.assertEqual(score.score_item(g,prediction(g,a))['status'],'manual_review')
            for key in g['answer_key']:
                self.assertIn(key,g['answer']);self.assertNotEqual(score.score_item(g,prediction(g,g['answer'].replace(key,'UNKNOWN',1)))['status'],'correct')
            self.assertEqual(p['rule']['fingerprint'],score.rubric_fingerprint(g))

    def test_source_hashes_and_no_post_cutoff_core_evidence(self):
        for p in replacements().values():
            g=p['golden']
            for e in g['evidence']:
                if '-CLOSE4-' not in e['information_id']:continue
                self.assertEqual(hashlib.sha256((ROOT/'eval'/e['source_snapshot']).read_bytes()).hexdigest(),e['source_sha256'])
                self.assertLessEqual(e['published_date'],g['as_of'])
                if e['citation_namespace']=='DART':self.assertEqual(e['document_id'],e['dart_rcept_no'])
        self.assertNotIn('20260710800969',replacements()['chg-003']['golden']['must_cite'])

    def test_cash_book_value_share_counts_and_two_ratios(self):
        shares=[1900000,2200000,1800000,2000000,437534,2503039]
        amounts=[128596528300,149537550750,131043658350,155787215800,35035013250,200000017850]
        self.assertEqual(sum(shares),10840573);self.assertEqual(sum(amounts),799999984300)
        self.assertEqual(800000000000-sum(amounts),15700)
        self.assertEqual(485494934-10840573,474654361)
        for name,terms in [('20260130000693_section9',['799,999,984,300','수수료','체결금액']),('20260130000693_section10',['주가단차']),('20240829800492',['0.6317462','해제']),('20241021000165',['0.0315651','0.0432962']),('20240910000559',['일정 변경']),('20241210000298',['효력이 상실'])]:
            t=json.loads((OUT/'sources'/f'{name}.json').read_text(encoding='utf-8'))['text']
            for term in terms:self.assertIn(term,t)
        t=json.loads((OUT/'sources/kia_2025_official.json').read_text(encoding='utf-8'))['pages'][7]
        self.assertIn('18 trillion',t);self.assertIn('2030',t)
        t=json.loads((OUT/'sources/samsung_valueup_2025.json').read_text(encoding='utf-8'))['pages'][14]
        self.assertIn('추후결정',t.replace(' ',''));self.assertIn('2028',t)

    @__import__("history_checks").historical
    def test_baseline_and_staging_unchanged_except_ledger(self):
        base=json.loads((REV/'before_hashes.json').read_text(encoding='utf-8'));ledger=json.loads((REV/'authorized_changes.json').read_text(encoding='utf-8'))
        for n,h in base.items():self.assertEqual(hashlib.sha256(hmm_before(ROOT/n)).hexdigest(),ledger.get(n,{}).get('after_sha256',h),n)
        self.assertEqual(hashlib.sha256(subprocess.check_output(['git','diff','--cached','--binary'],cwd=ROOT)).hexdigest(),(REV/'index_sha256.txt').read_text().strip())


if __name__=='__main__':unittest.main()
