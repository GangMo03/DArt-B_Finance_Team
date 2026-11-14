"""Positions 46-48: source facts, economic-event separation and preservation."""
import csv
import hashlib
import json
import subprocess
import unittest
from decimal import Decimal
from unittest.mock import patch

import score
from review_4648 import ROOT, REV, OUT, IDS
from review_4648_revision import replacements


def rows(name):
    with (OUT/name).open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))


def prediction(g, answer):
    return dict(id=g['id'],answer=answer,citations=g['must_cite'],numbers={},refused=False)


class Review4648(unittest.TestCase):
    def test_only_three_items_rules_and_old_ev43_unchanged(self):
        old=(REV/'before/eval/golden_set.jsonl').read_bytes().splitlines(keepends=True)
        from review_4950_revision import before as before4950
        now=before4950(ROOT/'eval/golden_set.jsonl').splitlines(keepends=True)
        self.assertEqual(len(now),50);self.assertEqual(sum(json.loads(r)['verified'] is True for r in now),39)
        for i,(a,b) in enumerate(zip(old,now)):
            if i not in (45,46,47):self.assertEqual(a,b,i+1)
            else:self.assertEqual(json.loads(a)['id'],json.loads(b)['id'])
        old_rules=json.loads((REV/'before/eval/scoring_rules.json').read_text(encoding='utf-8'))['items']
        for key,rule in json.loads(before4950(ROOT/'eval/scoring_rules.json'))['items'].items():
            if key not in IDS:self.assertEqual(rule,old_rules[key],key)

    def test_approved_wrong_missing_extra_and_old_answers(self):
        for key,p in replacements().items():
            g=p['golden'];a=g['answer']
            self.assertEqual(score.rubric_fingerprint(g),p['rule']['fingerprint'])
            self.assertEqual(g['importance_approved'],'YES');self.assertEqual(g['human_final_answer_review_status'],'PENDING')
            for s in p['rule']['accepted_answers']:self.assertEqual(score.score_item(g,prediction(g,s))['status'],'correct')
            for s in p['negative_answers']:self.assertEqual(score.score_item(g,prediction(g,s))['status'],'incorrect')
            variants=[a+' 이 거래는 이미 취소되었다.',a.replace('2024','2022').replace('2023','2021'),a.replace('주','달러',1),p['prior_golden']['answer']]
            for token in g['answer_key']:
                self.assertIn(token,a);variants.append(a.replace(token,'UNKNOWN',1))
            for s in variants:
                self.assertNotEqual(s,a);self.assertFalse(score.score_item(g,prediction(g,s))['correct'],key)
            no_cite=prediction(g,a);no_cite['citations']=[];self.assertEqual(score.score_item(g,no_cite)['status'],'incorrect')

    def test_source_bytes_and_evidence_namespaces(self):
        for p in replacements().values():
            for e in p['golden']['evidence']:
                self.assertEqual(hashlib.sha256((ROOT/'eval'/e['source_snapshot']).read_bytes()).hexdigest(),e['source_sha256'])
                if e['citation_namespace']=='KIND_document':self.assertIsNone(e['dart_rcept_no'])
                else:self.assertEqual(e['dart_rcept_no'],e['document_id'])
        p=replacements()['rej-008'];self.assertEqual({e['citation_namespace'] for e in p['golden']['evidence']},{'DART','KIND_document'})
        q=prediction(p['golden'],p['golden']['answer']);q['citations']=[{'namespace':'DART','id':x} for x in p['golden']['must_cite']]
        self.assertEqual(score.score_item(p['golden'],q)['status'],'manual_review')

    def test_merger_actual_shareholder_and_existing_event(self):
        g=replacements()['rej-006']['golden'];self.assertEqual(g['event_ids'],['EV11'])
        self.assertEqual(95735590+55299186,151034776);self.assertEqual(34679907+49769267,84449174)
        self.assertAlmostEqual(84449174/151034776*100,55.91,places=2)
        text=json.loads((OUT/'sources/20241104000246.json').read_text(encoding='utf-8'))['text']
        for token in ['55,299,186','151,034,776','55.91','55.92','2024-11-01']:self.assertIn(token,text)
        holder=json.loads((OUT/'sources/20241108000353.json').read_text(encoding='utf-8'))['text']
        self.assertIn('49,769,267',holder)
        self.assertEqual({x['event_id'] for x in rows('event_registry_additions.csv')},{'EV44','EV45'})

    def test_hic_wrong_eda_chain_all_six_and_actual_funding(self):
        corrections=rows('kal_correction_audit.csv');self.assertEqual(len(corrections),6)
        self.assertEqual({x['relationship_to_hic'] for x in corrections},{'NOT_SAME_EVENT'})
        for r in corrections:
            text=json.loads((OUT/'sources'/f"{r['dart_rcept_no']}.json").read_text(encoding='utf-8'))['text']
            self.assertIn('2020-11-16',text);self.assertIn('아시아나항공',text)
        text=json.loads((OUT/'sources/20240313001650_section145.json').read_text(encoding='utf-8'))['text']
        for token in ['2023.03.01','950,760','606,200,000']:self.assertIn(token,text)
        self.assertEqual(Decimal('934344000000')/Decimal('1297.7'),Decimal('720000000'))
        links=rows('economic_event_links.csv')
        self.assertEqual(next(x for x in links if x['document_id']=='20240617800434')['relationship'],'SEPARATE_2024_HIC_CAPITAL_INCREASE')

    def test_hd_actual_2025_and_2026_series_unconfirmed(self):
        d=json.loads((OUT/'hd_20260630_pending_link.json').read_text(encoding='utf-8'))
        self.assertEqual(d['holder_before']-d['shares_transferred'],d['holder_after'])
        self.assertTrue(d['not_used_in_required_answer']);self.assertTrue(d['bond_series_link'].startswith('UNCONFIRMED'))
        text=json.loads((OUT/'sources/kind_20251113002333.json').read_text(encoding='utf-8'))['text']
        self.assertIn('2024년 11월 11일',text);self.assertIn('8,118',text)
        g=replacements()['rej-008']['golden'];self.assertNotIn('2026-06-30',g['answer'])
        self.assertEqual(12974279-8118,12966161)

    def test_market_arithmetic_eda_car_and_timestamps(self):
        obs=rows('market_observations.csv');self.assertTrue(obs)
        for r in obs:
            s=(Decimal(r['close_candidate_krw'])/Decimal(r['previous_close_candidate_krw'])-1)*100
            self.assertEqual(s,Decimal(r['stock_return_percent']))
            self.assertEqual(s-Decimal(r['market_return_percent']),Decimal(r['market_adjusted_return_pp']))
            self.assertEqual(r['car_status'],'NOT_CALCULATED');self.assertEqual(r['regular_session_close_confirmed_krw'],'')
        sk=next(x for x in obs if x['stock_code']=='096770' and x['trading_date']=='2024-07-18')
        self.assertEqual(sk['close_candidate_krw'],'115900')
        eda=json.loads((OUT/'eda_linkage.json').read_text(encoding='utf-8'))
        self.assertEqual((__import__('eda_fixture').verify_reference(eda) or eda['sha256']),eda['sha256'])
        roots={r['rcept_no']:r for r in eda['rows']}
        for k in ['20240717000415','20230220800826','20241011000438']:
            self.assertEqual(roots[k]['selected'],1);self.assertEqual(roots[k]['original_candidate'],1);self.assertEqual(roots[k]['parse_status'],'ok')
        times=json.loads((OUT/'sources/initial_publication_times_and_same_day.json').read_text(encoding='utf-8'))
        for ident,time in [('20240717000415','17:27'),('20230220800826','17:07'),('20241011000438','16:10')]:
            self.assertTrue(any(ident in str(x) and x['row'].startswith(time) for x in times))

    @__import__("history_checks").historical
    def test_all_preexisting_files_and_git_index(self):
        h=json.loads((REV/'before_hashes.json').read_text(encoding='utf-8'));ledger=json.loads((REV/'authorized_changes.json').read_text(encoding='utf-8'))
        from review_4950_revision import before as before4950
        for n,before in h.items():self.assertEqual(hashlib.sha256(before4950(ROOT/n)).hexdigest(),ledger[n]['after_sha256'] if n in ledger else before,n)
        self.assertEqual(subprocess.check_output(['git','diff','--cached','--binary'],cwd=ROOT),(REV/'index_before.patch').read_bytes())


if __name__=='__main__':unittest.main()
