import unittest
from copy import deepcopy
from datetime import date
from pathlib import Path

from analytics import analyze, load
from engagement import analyze_engagement

CUTOFF = date(2026, 10, 24)


def record(day, status='attended', feedback='yes', start='2026-08-01', sid=None):
    return dict(user_id='U1', session_id=sid or day, session_date=day,
                observation_start=start, capacity='10', session_status='held',
                booking_status='confirmed', attendance_status=status,
                feedback_status=feedback if status == 'attended' else 'unknown', data_kind='demo')


def profile(rows):
    return analyze_engagement(rows, CUTOFF)['profiles'][0]


class EngagementTests(unittest.TestCase):
    def test_window_inclusive(self):
        p = profile([record('2026-09-27'), record('2026-10-24')])
        self.assertEqual((p['visits28'], p['previous14'], p['recent14']), (2, 1, 1))

    def test_older_visit_excluded_from_frequency(self):
        p = profile([record('2026-09-26')])
        self.assertEqual((p['visits28'], p['recency_days']), (0, 28))

    def test_four_rolling_weeks(self):
        p = profile([record(d) for d in ['2026-09-27', '2026-10-04', '2026-10-11', '2026-10-18']])
        self.assertEqual(p['active_weeks4'], 4)

    def test_multiple_visits_one_week(self):
        self.assertEqual(profile([record('2026-10-20'), record('2026-10-21')])['active_weeks4'], 1)

    def test_unknown_masks_comparison(self):
        p = profile([record('2026-10-01'), record('2026-10-20', 'unknown')])
        self.assertEqual(p['segment'], 'review_data')
        self.assertIsNone(p['active_weeks4'])
        self.assertIsNone(p['frequency_change_pct'])
        self.assertEqual(p['attendance_unknown28'], 1)

    def test_short_history_masks_comparison(self):
        p = profile([record('2026-10-23', start='2026-10-22')])
        self.assertFalse(p['full28'])
        self.assertIsNone(p['active_weeks4'])
        self.assertIsNone(p['frequency_change_pct'])

    def test_zero_previous_is_undefined_change(self):
        self.assertIsNone(profile([record('2026-10-23')])['frequency_change_pct'])

    def test_decline_eighty_percent(self):
        rows = [record(d) for d in ['2026-09-27', '2026-09-29', '2026-10-01',
                                    '2026-10-03', '2026-10-05', '2026-10-17']]
        p = profile(rows)
        self.assertEqual(p['frequency_change_pct'], -80)
        self.assertEqual(p['segment'], 'attention')

    def test_invalid_thresholds_rejected(self):
        for gap, drop in [(0, .5), (14, 0), (14, 1.1), (1.5, .5)]:
            with self.subTest(gap=gap, drop=drop), self.assertRaises(ValueError):
                analyze_engagement([record('2026-10-23')], CUTOFF, gap, drop)

    def test_cancelled_excluded(self):
        a = record('2026-10-23', 'unknown')
        a['booking_status'] = 'cancelled'
        p = profile([record('2026-10-22'), a, record('2026-10-24', 'absent')])
        self.assertEqual((p['attended28'], p['absent28'], p['attendance_unknown28']), (1, 1, 0))
        self.assertEqual(p['attendance_rate28'], .5)

    def test_feedback_is_separate(self):
        p = profile([record('2026-10-23', feedback='unknown')])
        self.assertEqual(p['feedback_unknown28'], 1)
        self.assertEqual(p['feedback_rate28'], 0)
        self.assertEqual(p['segment'], 'stable')

    def test_baseline_unchanged_and_order_independent(self):
        rows = load(Path(__file__).parent / 'demo_attendance.csv')
        result = analyze_engagement(rows, CUTOFF)
        self.assertEqual(result['baseline'], analyze(rows, CUTOFF))
        self.assertEqual(result, analyze_engagement(list(reversed(rows)), CUTOFF))


if __name__ == '__main__':
    unittest.main(verbosity=2)
