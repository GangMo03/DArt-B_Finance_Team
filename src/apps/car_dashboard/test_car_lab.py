import unittest
import numpy as np
import pandas as pd
from scipy import stats
from car_lab import (fit_ols,analyze_car,compare_estimation_windows,
                     make_candidate_windows,choose_window,rolling_coefficients)


def fixture():
    n=650
    t=np.arange(n)
    x=.008*np.sin(.31*t)+.003*np.cos(.13*t)
    noise=.002*np.sin(.71*t)
    # Exact known coefficients for final [-150,-21] training window at t0=500.
    i=np.arange(350,480)
    X=np.column_stack([np.ones(len(i)),x[i]])
    noise[i]-=X@np.linalg.lstsq(X,noise[i],rcond=None)[0]
    y=.0002+1.2*x+noise
    y[499:502]=.0002+1.2*x[499:502]+np.array([-.0082,.0118,-.0066])
    return pd.DataFrame({'stock_return':y,'market_return':x},index=pd.bdate_range('2023-01-02',periods=n))


class CARLabTests(unittest.TestCase):
    def test_known_coefficients_and_car(self):
        d=fixture();r=analyze_car(d,d.index[500])
        self.assertAlmostEqual(r.fit.alpha,.0002,places=12)
        self.assertAlmostEqual(r.fit.beta,1.2,places=11)
        self.assertAlmostEqual(r.summary['CAR'],-.003,places=12)
        self.assertEqual(list(r.event_table.event_day),[-1,0,1])
        self.assertEqual(len(r.training),130)

    def test_classic_standard_errors_against_scipy(self):
        d=fixture().iloc[200:350]
        ours=fit_ols(d.stock_return,d.market_return)
        ref=stats.linregress(d.market_return,d.stock_return)
        self.assertAlmostEqual(ours.beta,ref.slope,places=12)
        self.assertAlmostEqual(ours.alpha,ref.intercept,places=12)
        self.assertAlmostEqual(ours.coefficients.loc['beta','se_ols'],ref.stderr,places=12)
        self.assertAlmostEqual(ours.coefficients.loc['alpha','se_ols'],ref.intercept_stderr,places=12)

    def test_hc3_matches_observation_sum_formula(self):
        d=fixture().iloc[200:350];x=d.market_return.to_numpy();y=d.stock_return.to_numpy()
        fit=fit_ols(y,x);X=np.column_stack([np.ones(len(x)),x])
        inv=np.linalg.inv(X.T@X);coef=np.array([fit.alpha,fit.beta]);cov=np.zeros((2,2))
        for xi,yi in zip(X,y):
            h=xi@inv@xi
            influence=inv@xi*((yi-xi@coef)/(1-h))
            cov+=np.outer(influence,influence)
        np.testing.assert_allclose(fit.coefficients.se_hc3,np.sqrt(np.diag(cov)),rtol=1e-10)

    def test_no_future_information_in_window_selection(self):
        d=fixture();reference=d.index[500]
        first=compare_estimation_windows(d,reference)
        changed=d.copy()
        changed.iloc[470:,changed.columns.get_loc('stock_return')]=100.
        changed.iloc[470:,changed.columns.get_loc('market_return')]=-50.
        second=compare_estimation_windows(changed,reference)
        pd.testing.assert_frame_equal(first.scores,second.scores)
        self.assertEqual(choose_window(first),choose_window(second))

    def test_identical_validation_dates_and_chronology(self):
        d=fixture();v=compare_estimation_windows(d,d.index[500])
        self.assertTrue(v.scores.status.eq('ok').all())
        self.assertTrue(v.scores.n_validation.eq(80).all())
        f=v.folds.query("model == 'market_model'")
        self.assertTrue((f.train_last_date<f.validation_first_date).all())
        self.assertTrue((f.validation_last_date<=d.index[469]).all())
        for _,g in v.folds.groupby('fold'):
            self.assertEqual(g.validation_first_date.nunique(),1)
            self.assertEqual(g.validation_last_date.nunique(),1)

    def test_incomplete_candidate_is_not_ranked_on_fewer_folds(self):
        d=fixture();v=compare_estimation_windows(d,d.index[200],candidates=[(-40,-11),(-260,-21)])
        small=v.scores.query("model == 'market_model' and est_start == -40").iloc[0]
        big=v.scores.query("model == 'market_model' and est_start == -260").iloc[0]
        self.assertEqual(small.status,'ok');self.assertEqual(big.status,'unavailable')
        self.assertTrue(np.isnan(big.cv_rmse));self.assertEqual(big.n_validation,0)

    def test_missing_event_observation_is_not_partially_summed(self):
        d=fixture();d.iloc[500,0]=np.nan
        with self.assertRaisesRegex(ValueError,'결측'):
            analyze_car(d,d.index[500])

    def test_missing_training_observation_is_not_silently_dropped(self):
        d=fixture();d.iloc[400,0]=np.nan
        with self.assertRaisesRegex(ValueError,'결측'):
            analyze_car(d,d.index[500])

    def test_window_overlap_and_selection_overlap_are_rejected(self):
        d=fixture()
        with self.assertRaisesRegex(ValueError,'먼저'):
            analyze_car(d,d.index[500],(-130,-1),(-1,1))
        with self.assertRaisesRegex(ValueError,'앞서야'):
            compare_estimation_windows(d,d.index[500],validation_end=0)

    def test_nontrading_day_alignment_and_strict_mode(self):
        d=fixture();friday=next(x for x in d.index[450:500] if x.weekday()==4)
        saturday=friday+pd.Timedelta(days=1)
        r=analyze_car(d,saturday)
        self.assertEqual(pd.Timestamp(r.summary['reference_date']).weekday(),0)
        with self.assertRaisesRegex(ValueError,'거래일'):
            analyze_car(d,saturday,date_policy='strict')

    def test_rolling_beta_matches_individual_regression(self):
        d=fixture();roll=rolling_coefficients(d,d.index[500],window=60,end=-21)
        train=d.loc[:roll.index[-1]].tail(60)
        fit=fit_ols(train.stock_return,train.market_return)
        self.assertAlmostEqual(roll.iloc[-1].beta,fit.beta,places=10)
        self.assertAlmostEqual(roll.iloc[-1].alpha,fit.alpha,places=10)

    def test_candidate_boundaries_and_singular_market(self):
        self.assertEqual(make_candidate_windows(lengths=(130,),gaps=(20,)),[(-150,-21)])
        with self.assertRaisesRegex(ValueError,'변동'):
            fit_ols(np.arange(20),np.zeros(20))
        with self.assertRaisesRegex(ValueError,'범위'):
            d=fixture();analyze_car(d,d.index[-1])


if __name__=='__main__':
    unittest.main(verbosity=2)
