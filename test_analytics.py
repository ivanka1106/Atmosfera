import unittest
from copy import deepcopy
from datetime import date
from analytics import analyze, load
from pathlib import Path

def row(uid='U1',sid='S1',day='2026-10-01',status='attended'):
    return dict(user_id=uid,session_id=sid,session_date=day,observation_start='2026-09-01',capacity='10',session_status='held',booking_status='confirmed',attendance_status=status,feedback_status='yes' if status=='attended' else 'unknown',data_kind='demo')

class AnalyticsTests(unittest.TestCase):
    cutoff=date(2026,10,24)
    def test_hand_calculation(self):
        rows=[row(f'U{i}') for i in range(5)]+[row('U5',status='absent'),row('U6',status='unknown'),row('U7',status='unknown')]
        rows[-1]['booking_status']='cancelled'
        rows[3]['feedback_status']='no';rows[4]['feedback_status']='unknown'
        m=analyze(rows,self.cutoff)['metrics']
        self.assertAlmostEqual(m['attendance_rate'],5/6,places=5)
        self.assertEqual(m['feedback_coverage'],.6);self.assertEqual(m['occupancy_observed_sessions'],.5)
        self.assertAlmostEqual(m['unknown_rate'],1/7,places=5)
    def test_duplicate_rejected(self):
        with self.assertRaises(ValueError):analyze([row(),row()],self.cutoff)
    def test_future_rejected(self):
        with self.assertRaises(ValueError):analyze([row(day='2026-10-25')],self.cutoff)
    def test_inconsistent_capacity(self):
        r=row('U2');r['capacity']='5'
        with self.assertRaises(ValueError):analyze([row(),r],self.cutoff)
    def test_empty(self):
        with self.assertRaises(ValueError):analyze([],self.cutoff)
    def test_mixed_data(self):
        r=row('U2');r['data_kind']='real'
        with self.assertRaises(ValueError):analyze([row(),r],self.cutoff)
    def test_recent_user_not_churned(self):
        r=row(day='2026-10-23');r['observation_start']='2026-10-22'
        out=analyze([r],self.cutoff)
        self.assertEqual(out['profiles'][0]['segment'],'short_history')
        self.assertEqual(out['metrics']['return7_eligible'],0)
        self.assertIsNone(out['metrics']['return7_rate'])
    def test_decline_boundaries(self):
        rows=[row(sid=f'S{i}',day=day) for i,day in enumerate(['2026-09-27','2026-10-10','2026-10-11'])]
        p=analyze(rows,self.cutoff)['profiles'][0]
        self.assertEqual((p['previous14'],p['recent14']),(2,1))
        self.assertEqual(p['segment'],'attention')
    def test_unknown_prevents_alert(self):
        p=analyze([row(),row(sid='S2',day='2026-10-20',status='unknown')],self.cutoff)['profiles'][0]
        self.assertEqual(p['segment'],'review_data')
    def test_repeat_visit_maturity(self):
        rows=[row(day='2026-10-01'),row(sid='S2',day='2026-10-08'),row('U2','S3','2026-10-22')]
        m=analyze(rows,self.cutoff)['metrics']
        self.assertEqual((m['return7_eligible'],m['return7_returned']),(1,1))
    def test_demo_segments(self):
        out=analyze(load(Path(__file__).parent/'demo_attendance.csv'),self.cutoff)
        self.assertEqual(out['segments'],{'stable':4,'attention':5,'review_data':1,'short_history':2})
    def test_zero_denominator(self):
        out=analyze([row(status='unknown')],self.cutoff)
        self.assertIsNone(out['metrics']['attendance_rate'])

if __name__=='__main__':unittest.main(verbosity=2)
