from datetime import date, timedelta
from io import StringIO
from pathlib import Path
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from .insights import operational_report, sensitivity
from analytics import load


class InsightsTests(TestCase):
    def test_empty_capacity_cancellation_and_unknown(self):
        cutoff=date(2026,10,24)
        ss=[dict(id=i,title='Практика',discipline=label,day=cutoff,capacity=10,status=status)
            for i,label,status in [(1,'Йога','held'),(2,'Йога','held'),(3,'Пілатес','cancelled')]]
        bb=[dict(session_id=1,status='confirmed',attendance=x) for x in ['attended','absent','unknown']]
        bb += [dict(session_id=3,status='confirmed',attendance='attended'),dict(session_id=1,status='cancelled',attendance='unknown')]
        r=operational_report(ss,bb,cutoff)
        self.assertEqual(r['overall']['capacity'],20)
        self.assertEqual(r['overall']['occupancy'],5)
        self.assertEqual(r['overall']['no_show_rate'],50)
        self.assertEqual(r['overall']['completeness'],66.67)
        self.assertEqual(r['overall']['unknown'],1)
        self.assertIsNone(r['disciplines'][1]['occupancy'])

    def test_window_boundaries_and_week_totals(self):
        cutoff=date(2026,10,24)
        ss=[dict(id=i,title='X',discipline='Інший напрям',day=cutoff-timedelta(days=gap),capacity=2,status='held')
            for i,gap in enumerate([0,6,7,13,14,20,21,27,28, -1])]
        r=operational_report(ss,[],cutoff)
        self.assertEqual(r['overall']['held'],8)
        self.assertEqual([w['held'] for w in r['weeks']],[2,2,2,2])
        self.assertEqual(sum(w['capacity'] for w in r['weeks']),r['overall']['capacity'])

    def test_sensitivity_monotonicity_and_exclusions(self):
        rows=load(Path(__file__).resolve().parents[1]/'demo_attendance.csv')
        grid=sensitivity(rows,date(2026,10,24))
        self.assertEqual(len(grid),9)
        self.assertTrue(all(x['eligible']==9 for x in grid))
        base=next(x for x in grid if x['gap']==14 and x['decline']==50)
        self.assertEqual((base['attention'],base['changed']),(5,0))
        for decline in [25,50,75]:
            values=[x['attention'] for x in grid if x['decline']==decline]
            self.assertEqual(values,sorted(values,reverse=True))
        for gap in [7,14,21]:
            values=[x['attention'] for x in grid if x['gap']==gap]
            self.assertEqual(values,sorted(values,reverse=True))

    def test_staff_access_and_database_integration(self):
        self.assertEqual(self.client.get('/trainer/analysis/').status_code,200)
        user=get_user_model().objects.create_user('ordinary')
        self.client.force_login(user)
        self.assertEqual(self.client.get('/trainer/analysis/').status_code,403)
        self.client.force_login(get_user_model().objects.create_superuser('manager'))
        self.assertContains(self.client.get('/trainer/analysis/?cutoff=2026-10-24'),'Даних за період немає')
        self.assertEqual(self.client.get('/trainer/analysis/?cutoff=bad').status_code,400)
        call_command('seed_demo',stdout=StringIO())
        response=self.client.get('/trainer/analysis/?cutoff=2026-10-24')
        self.assertContains(response,'Чутливість правил')
        self.assertEqual(response.context['attention_count'],5)
        self.assertEqual(len(response.context['sensitivity']),9)
        self.assertContains(response,'Перевірити дані')

    def test_independent_boundary_scenarios(self):
        from .synthetic_cases import boundary_rows
        grid=sensitivity(boundary_rows(date(2026,10,24)),date(2026,10,24))
        self.assertGreater(len({x['attention'] for x in grid}),1)
        expected={(7,25):3,(7,50):2,(7,75):2,(14,25):3,(14,50):2,(14,75):1,(21,25):2,(21,50):1,(21,75):0}
        self.assertEqual({(x['gap'],x['decline']):x['attention'] for x in grid},expected)
