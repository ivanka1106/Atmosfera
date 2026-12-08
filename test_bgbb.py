import unittest
import itertools
import math
from bgbb import log_likelihood, predict, summarize


class BG_BBTests(unittest.TestCase):
    def test_all_ordered_histories_sum_to_one(self):
        for n in range(1,6):
            for params in [(1,1,1,1),(2,3,.7,12)]:
                total=sum(math.exp(log_likelihood(params,*summarize(list(s)))) for s in itertools.product([0,1],repeat=n))
                self.assertAlmostEqual(total,1,places=10)

    def test_uniform_prior_first_week(self):
        p=predict((1,1,1,1),0,0,0,1)
        self.assertAlmostEqual(p['p_alive_next'],.5)
        self.assertAlmostEqual(p['expected_active_weeks'],.25)
        self.assertAlmostEqual(p['p_any_next_horizon'],.25)

    def test_predictions_against_full_future_enumeration(self):
        params=(2,3,.7,12);h=4
        for history in [[0,0,0],[1,0,1],[1,1,1],[1,0,0]]:
            args=summarize(history);ll=log_likelihood(params,*args)
            total=expected=any_prob=0.
            for future in itertools.product([0,1],repeat=h):
                prob=math.exp(log_likelihood(params,*summarize(history+list(future)))-ll)
                total+=prob;expected+=sum(future)*prob;any_prob+=(sum(future)>0)*prob
            p=predict(params,*args,h)
            self.assertAlmostEqual(total,1,places=10)
            self.assertAlmostEqual(expected,p['expected_active_weeks'],places=10)
            self.assertAlmostEqual(any_prob,p['p_any_next_horizon'],places=10)

    def test_invalid_and_missing_history_rejected(self):
        for seq in [[],[0,None],[1,2],[True,0]]:
            with self.assertRaises(ValueError):summarize(seq)
        for args in [(2,1,3),(0,1,3),(-1,0,3)]:
            with self.assertRaises(ValueError):log_likelihood((1,1,1,1),*args)
        with self.assertRaises(ValueError):predict((0,1,1,1),0,0,0)
        with self.assertRaises(ValueError):predict((1,1,1,1),0,0,0,0)

    def test_horizon_and_tail_bounds(self):
        p=predict((2,3,.7,12),1,1,80,12)
        self.assertTrue(0<=p['p_any_next_horizon']<=1)
        self.assertTrue(0<=p['expected_active_weeks']<=12)
        self.assertEqual(p['p_active_week'],sorted(p['p_active_week'],reverse=True))
        short=predict((2,3,.7,12),1,1,80,4)
        self.assertGreaterEqual(p['p_any_next_horizon'],short['p_any_next_horizon'])

    def test_predictive_count_distribution(self):
        from bgbb import count_distribution
        p=(2,3,.7,12);args=(3,5,8)
        probs=count_distribution(p,*args,4)
        self.assertAlmostEqual(sum(probs),1,places=10)
        forecast=predict(p,*args,4)
        self.assertAlmostEqual(sum(i*v for i,v in enumerate(probs)),forecast['expected_active_weeks'],places=10)
        self.assertAlmostEqual(1-probs[0],forecast['p_any_next_horizon'],places=10)

    def test_short_history_and_unknown_not_scored(self):
        from bgbb import score_history
        self.assertEqual(score_history((2,3,.7,12),[1,0])['status'],'insufficient_history')
        self.assertEqual(score_history((2,3,.7,12),[1,0]*4)['status'],'scored')
        with self.assertRaises(ValueError):score_history((2,3,.7,12),[1,None]*4)
