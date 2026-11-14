"""EV43: bounded official facts, conservative scoring and exact preservation."""
import csv
import hashlib
import json
import subprocess
import unittest
from unittest.mock import patch

import score
from complete_ev43_official import ROOT, REV, OUT, DETAIL
from review_45_revision import replacement
from review_4648_revision import before as before4648


def pred(g, answer):
    return dict(id=g['id'], answer=answer, citations=g['must_cite'].copy(), numbers={}, refused=False)


class EV43OfficialCompletion(unittest.TestCase):
    def test_other_49_lines_and_rules_preserved(self):
        old = (REV / 'before/eval/golden_set.jsonl').read_bytes().splitlines(keepends=True)
        now = before4648(ROOT / 'eval/golden_set.jsonl').splitlines(keepends=True)
        self.assertEqual(len(now), 50)
        for i, (a, b) in enumerate(zip(old, now)):
            if i != 44: self.assertEqual(a, b, i + 1)
        old_rules = json.loads((REV / 'before/eval/scoring_rules.json').read_text(encoding='utf-8'))['items']
        for key, rule in json.loads(before4648(ROOT / 'eval/scoring_rules.json'))['items'].items():
            if key != 'rej-005': self.assertEqual(rule, old_rules[key], key)
        self.assertEqual(sum(json.loads(x)['verified'] is True for x in now), 36)

    def test_official_facts_and_derived_cash_status(self):
        g = replacement()['golden']
        self.assertTrue(g['verified'])
        self.assertEqual(g['importance_approved'], 'YES')
        self.assertEqual(g['human_final_answer_review_status'], 'PENDING')
        self.assertEqual(g['event_ids'], ['EV43'])
        self.assertEqual(score.rubric_fingerprint(g), replacement()['rule']['fingerprint'])
        checks = json.loads((DETAIL / 'official_recheck.json').read_text(encoding='utf-8'))
        texts = {r['document_id']: ' '.join(s['text'] for s in r['sections']) for r in checks}
        self.assertEqual(len(texts), 8)
        for row in checks:
            self.assertTrue(row['saved_hash_matches'])
            self.assertEqual(hashlib.sha256((ROOT / row['saved_snapshot']).read_bytes()).hexdigest(), row['saved_sha256'])
            self.assertTrue(all(s['http_status'] == 200 and s['url'].startswith('https://dart.fss.or.kr/') for s in row['sections']))
        for value in ['3,732,650', '670,000', '135,052,488,000', '2,300,000,000,000', '65,823,012,000']:
            self.assertIn(value, texts['20241030000098'])
        self.assertIn('2,500,875,500,000', texts['20241030000113'])
        self.assertIn('향후 예정된 모든 일반공모', texts['20241113000165'])
        self.assertIn('6.5', texts['20241211800806'])
        self.assertIn('7.5', texts['20241211800806'])
        self.assertEqual(3732650 * 670000, 2500875500000)
        self.assertEqual(135052488000 + 2300000000000 + 65823012000, 2500875500000)
        self.assertIn('도출', g['derivation'])

    def test_unobtained_regulator_original_is_not_required(self):
        p = replacement(); g = p['golden']; supplement = g['unverified_supplement']
        self.assertIsNone(supplement['regulator_document_id'])
        self.assertIsNone(supplement['registration_effect_change'])
        self.assertTrue(supplement['excluded_from_required_answer'])
        for a in p['rule']['accepted_answers']:
            self.assertNotIn('2024-11-06', a)
            self.assertNotIn('효력정지', a)
        self.assertNotIn('금융당국', g['question'])
        self.assertIn('회사 공시상 철회 사유', g['question'])
        self.assertIn('20241211800806', g['must_cite'])

    def test_before_after_positive_negative_and_manual(self):
        p = replacement(); g = p['golden']; a = g['answer']
        cases = [('canonical', a, 'correct'),
                 ('approved_variant', p['rule']['accepted_answers'][1], 'correct')]
        cases += [('explicit_false_' + str(i), text, 'incorrect') for i, text in enumerate(p['negative_answers'])]
        variants = {
            'wrong_price': a.replace('670,000원', '670원'),
            'wrong_amount': a.replace('2,500,875,500,000원', '2,500,000원'),
            'wrong_unit': a.replace('135,052,488,000원', '135,052,488,000달러'),
            'wrong_date': a.replace('2024-11-13', '2024-11-14'),
            'wrong_scope': a + ' 신탁계약 해지와 동일한 사건이다.',
            'wrong_sanction': a.replace('6.5점', '7.5점'),
            'contradiction': a + ' 실제로는 예정액 전액 납입이 완료됐다.',
            'unsupported_regulator_claim': a + ' 금감원 상세 요구 사유와 효력정지를 공식 확인했다.',
            'new_concise_expression': '일반공모 계획을 청약 전에 철회했으므로 이 계획으로 조달한 자금은 없습니다.',
            'old_answer': p['prior_golden']['answer'],
        }
        cases += [(name, text, 'manual_review') for name, text in variants.items()]
        results = []
        for name, text, expected in cases:
            self.assertNotEqual(text, a) if expected != 'correct' else None
            after = score.score_item(g, pred(g, text))
            with patch.object(score, 'load_rules', return_value={'rej-005': p['prior_rule']}):
                before = score.score_item(p['prior_golden'], pred(p['prior_golden'], text))
            self.assertEqual(after['status'], expected, name)
            self.assertEqual(before['status'], 'manual_review', name)
            results.append(dict(case=name, answer=text, before=before['status'], after=after['status']))
        # Record generation is intentionally outside tests; test suite stays read only.

    def test_same_event_chain_and_only_ev43_registry_rows_changed(self):
        def read(path):
            with path.open(encoding='utf-8-sig', newline='') as f: return list(csv.DictReader(f))
        for name in ['event_market_review.csv', 'event_registry_additions.csv', 'question_importance_approvals.csv']:
            old = read(REV / 'before' / OUT.relative_to(ROOT) / name)
            now = read(OUT / name)
            self.assertEqual(len(old), len(now))
            for x, y in zip(old, now):
                if x['event_id'] != 'EV43': self.assertEqual(x, y)
        links = read(OUT / 'economic_event_links.csv')
        ids = {'20241030000098', '20241030000113', '20241113000148', '20241113000165', '20241114000001'}
        rows = [x for x in links if x['dart_rcept_no'] in ids]
        self.assertEqual({x['dart_rcept_no'] for x in rows}, ids)
        self.assertEqual({x['event_id'] for x in rows}, {'EV43'})
        self.assertEqual({x['research_chain_root'] for x in rows}, {'20241030000098'})
        bad = [x for x in rows if x['dart_rcept_no'] in {'20241113000148', '20241114000001'}]
        self.assertEqual({x['eda_chain_root'] for x in bad}, {'20241108000441'})

    @__import__("history_checks").historical
    def test_entire_baseline_and_index_preserved_except_authorized(self):
        baseline = json.loads((REV / 'before_hashes.json').read_text(encoding='utf-8'))
        ledger = json.loads((REV / 'authorized_changes.json').read_text(encoding='utf-8'))
        for n, old_hash in baseline.items():
            current = hashlib.sha256(before4648(ROOT / n)).hexdigest()
            self.assertEqual(current, ledger[n]['after_sha256'] if n in ledger else old_hash, n)
        self.assertEqual(subprocess.check_output(['git', 'diff', '--cached', '--binary'], cwd=ROOT), (REV / 'index_before.patch').read_bytes())


if __name__ == '__main__': unittest.main()
