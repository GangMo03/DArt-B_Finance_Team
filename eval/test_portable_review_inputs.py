"""Relocation, fixture integrity, and missing-input regression; no skips added to old tests."""
import json,os,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import portable_review_inputs as inputs
from history_checks import historical

class PortableReviewInputs(unittest.TestCase):
    def test_fixture_coverage_and_provenance(self):
        data,meta=inputs.load()
        self.assertEqual(set(data),{'기업.csv','주가.csv','코스피_코스닥_지수.csv'})
        self.assertEqual(len(data['기업.csv']),3)
        self.assertEqual(len(data['주가.csv']),933)
        self.assertEqual(sum(len(r)-1 for r in data['주가.csv']),20)
        self.assertFalse(meta['financial_csv_used_for_functional_assertions'])
        self.assertTrue(meta['origin_verified_at_extraction'])
        self.assertEqual(meta['existing_eda_overlap'],[])
    def test_cwd_is_not_a_path_dependency(self):
        original=Path.cwd();expected=inputs.workspace_rows('주가.csv')
        with tempfile.TemporaryDirectory() as d:
            try:os.chdir(d);self.assertEqual(inputs.workspace_rows('주가.csv'),expected)
            finally:os.chdir(original)
    def test_fixture_tampering_is_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            fix=Path(d)
            for name in ['manifest.json','selection.json']:(fix/name).write_bytes((inputs.FIX/name).read_bytes())
            data=json.loads((fix/'selection.json').read_text(encoding='utf-8'));data['주가.csv'][0]['날짜']='1900-01-01'
            (fix/'selection.json').write_text(json.dumps(data),encoding='utf-8')
            with patch.object(inputs,'FIX',fix),self.assertRaises(AssertionError):inputs.load()
    def test_path_mapping_requires_identity_and_containment(self):
        entry=json.loads((inputs.FIX/'path_bindings.json').read_text(encoding='utf-8'))['entries'][0]
        self.assertTrue(inputs.repository_path(entry).is_relative_to(inputs.ROOT))
        wrong=dict(entry,current_pre_portable_sha256='0'*64)
        with self.assertRaises(AssertionError):inputs.repository_path(wrong)
        with self.assertRaises(AssertionError):inputs.repository_path(dict(entry,repository_path='../outside'))
        with self.assertRaises(FileNotFoundError):inputs.repository_path(dict(entry,repository_path='eval/nonexistent-portable-input'))
    def test_unknown_source_has_no_external_fallback(self):
        with self.assertRaises(KeyError):inputs.workspace_rows('기업별_재무정보.csv')
        with self.assertRaises(KeyError):inputs.workspace_rows('../unregistered.csv')
    @historical
    def test_full_external_original_hashes_historical_only(self):
        self.assertEqual(inputs.verify_external_originals(inputs.ROOT.parent),4)

if __name__=='__main__':unittest.main()
