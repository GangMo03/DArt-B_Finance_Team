"""Only the newly recorded three-event review; no CAR or data mutation."""
from copy import deepcopy
import importlib.util
from pathlib import Path
import sys
import unittest

BASE=Path(__file__).resolve().parents[1]/'research/disclosure_features/event_market_review'
sys.path.insert(0,str(BASE))
spec=importlib.util.spec_from_file_location('validate_event_market_review',BASE/'validate_review.py')
review=importlib.util.module_from_spec(spec);spec.loader.exec_module(review)

class EventMarketReviewRegression(unittest.TestCase):
    def test_three_events_consistent_and_inputs_preserved(self):
        result=review.check()
        self.assertEqual((result['events'],result['stages'],result['observations']),(3,13,5))
        self.assertFalse(result['car_calculated'])

    def test_duplicate_id_is_rejected(self):
        tables=review.load_tables();tables['market_observations'].append(deepcopy(tables['market_observations'][0]))
        with self.assertRaises(AssertionError):review.check(tables)

    def test_wrong_return_or_wrong_primary_window_is_rejected(self):
        for table,field,value in [('market_observations','market_adjusted_return','99'),
                                  ('event_market_review','stock_return','99')]:
            tables=review.load_tables();tables[table][0][field]=value
            with self.assertRaises(AssertionError):review.check(tables)

    def test_unconfirmed_notice_and_other_contract_cannot_be_promoted(self):
        tables=review.load_tables()
        notice=next(r for r in tables['publication_timeline'] if r['stage_type']=='CONDITIONAL_AWARD_NOTICE')
        notice['publication_date']='2023-10-31'
        with self.assertRaises(AssertionError):review.check(tables)
        tables=review.load_tables()
        other=next(r for r in tables['publication_timeline'] if r['stage_type']=='NEARBY_DIFFERENT_CONTRACT_AMENDMENT')
        other.update(document_id='20260910800388',citation_namespace='DART',evidence_url='https://dart.fss.or.kr/dsaf001/main.do?rcpNo=20260910800388')
        with self.assertRaises(AssertionError):review.check(tables)

    def test_materiality_and_price_conflict_cannot_be_silently_changed(self):
        tables=review.load_tables();tables['event_market_review'][0]['materiality_label']='NO'
        with self.assertRaises(AssertionError):review.check(tables)
        tables=review.load_tables()
        obs=next(r for r in tables['market_observations'] if r['event_id']=='EV05')
        obs['user_start_close_krw']=obs['local_start_close_krw']
        with self.assertRaises(AssertionError):review.check(tables)

if __name__=='__main__':unittest.main()
