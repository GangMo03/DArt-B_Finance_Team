import json, unittest
from validate_market_review_008_010 import check,read,OUT

class AdditiveMarketReview(unittest.TestCase):
    def test_integrity_and_prior_seven(self):self.assertEqual(check()['status'],'PASS')
    def test_intraday_not_daily(self):
        r=next(r for r in read(OUT/'market_observations.csv') if r['observation_id'].endswith('INTRADAY'))
        self.assertEqual(r['intraday_price_krw'],'75500');self.assertEqual(r['stock_return'],'')
    def test_lges_rounding_difference_retained(self):
        r=next(r for r in read(OUT/'market_observations.csv') if r['event_id']=='EV19' and r['end_date']=='2024-02-05')
        self.assertEqual(r['user_market_adjusted_return'],'1.31');self.assertEqual(r['market_adjusted_return'],'1.30')
    def test_no_backdating_or_new_cash_spend(self):
        rows=read(OUT/'publication_timeline.csv')
        post=next(r for r in rows if r['stage_type']=='POST_CONTRACT_AMOUNT_DISCLOSURE')
        self.assertEqual(post['publication_date'],'2026-10-01')
        sk=next(r for r in rows if r['event_id']=='EV18')
        self.assertIn('신규 지출 아님',sk['content'])

if __name__=='__main__':unittest.main()
