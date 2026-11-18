"""Integration checks for actual CSVs and dashboard analysis routing."""
import copy
import json
from pathlib import Path
import unittest

from car_lab import analyze_car
from server import Dashboard, clean

BASE=Path(__file__).resolve().parent
# 이 테스트는 실제 CSV 2개가 있어야 돌아간다. 두 파일은 리포에 올리지 않으므로(ADR-006)
# CI나 새 클론에서는 없다. 없을 때 실패가 아니라 skip이 되게 한다 — 있으면 그대로 검증한다.
PRICES=BASE/'data'/'주가.csv'
INDICES=BASE/'data'/'코스피_코스닥_지수.csv'
HAVE_DATA=PRICES.exists() and INDICES.exists()


@unittest.skipUnless(HAVE_DATA, f'입력 CSV가 없습니다: {PRICES.name}·{INDICES.name} (드라이브에서 받아 data/에 두면 돌아갑니다)')
class DashboardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=Dashboard(BASE/'data'/'주가.csv',BASE/'data'/'코스피_코스닥_지수.csv')

    def payload(self):
        return copy.deepcopy(self.app.metadata()['defaults'])

    def test_default_response_matches_core_and_is_strict_json(self):
        p=self.payload();r=self.app.analyze(p)
        expected=analyze_car(self.app.data(p['stock'],p['market']),p['reference_date'])
        self.assertAlmostEqual(r['summary']['CAR'],expected.summary['CAR'],places=13)
        self.assertEqual(r['summary']['n_train'],130)
        self.assertEqual(len(r['event']),3)
        self.assertEqual([x['parameter'] for x in r['coefficients']],['alpha','beta'])
        json.dumps(r,ensure_ascii=False,allow_nan=False)

    def test_auto_selection_applies_minimum_past_rmse(self):
        p=self.payload();p['selection']='cv';r=self.app.analyze(p)
        eligible=[x for x in r['validation'] if x['model']=='market_model' and x['status']=='ok']
        best=min(eligible,key=lambda x:(x['cv_rmse'],x['length']))
        self.assertEqual(r['settings']['estimation_window'],[best['est_start'],best['est_end']])
        self.assertEqual(r['recommendation'],r['settings']['estimation_window'])

    def test_switch_stock_benchmark_and_response_window(self):
        p=self.payload();p.update(stock='SK하이닉스',market='코스닥지수',event_window=[0,5])
        r=self.app.analyze(p)
        self.assertEqual(r['summary']['stock'],'SK하이닉스')
        self.assertEqual(r['summary']['market'],'코스닥지수')
        self.assertEqual(len(r['event']),6)
        self.assertAlmostEqual(r['summary']['CAR'],sum(x['AR'] for x in r['event']),places=13)

    def test_manual_car_available_when_cv_has_too_little_history(self):
        p=self.payload();p.update(reference_date='2023-03-15',estimation_window=[-20,-5])
        r=self.app.analyze(p)
        self.assertEqual(r['summary']['n_train'],16)
        self.assertIsNone(r['recommendation'])
        self.assertTrue(r['cv_error'])
        p['selection']='cv'
        with self.assertRaisesRegex(ValueError,'후보가 없습니다'):self.app.analyze(p)

    def test_short_history_stock_is_rejected(self):
        p=self.payload();p.update(stock='에이피알',reference_date='2024-04-01')
        with self.assertRaises(ValueError):self.app.analyze(p)

    def test_invalid_inputs_and_overlapping_windows(self):
        for change in ({'stock':'없는종목'},{'candidates':[]},{'n_folds':True},
                       {'estimation_window':[-20,0]},{'event_window':[5,0]},
                       {'candidates':[['-80',-21]]},{'reference_date':'bad-date'}):
            with self.subTest(change=change):
                p=self.payload();p.update(change)
                with self.assertRaises(ValueError):self.app.analyze(p)

    def test_nontrading_date_reports_actual_date(self):
        p=self.payload();p['reference_date']='2025-06-14'
        r=self.app.analyze(p)
        self.assertEqual(r['summary']['requested_reference_date'],'2025-06-14')
        self.assertGreater(r['summary']['reference_date'],'2025-06-14')

    def test_nonfinite_numbers_become_json_null(self):
        self.assertEqual(clean({'a':float('nan'),'b':float('inf')}),{'a':None,'b':None})


if __name__=='__main__':unittest.main()
