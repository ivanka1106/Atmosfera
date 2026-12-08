from datetime import date, time
from uuid import uuid4
from unittest.mock import patch
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase, Client
from django.urls import reverse
from .forms import SessionSeriesForm
from .models import Session, SessionSeries, Booking
from .recurrence import create_series, extend_series

class RecurrenceTests(TestCase):
    def setUp(self):
        clock=patch('django.utils.timezone.localdate',return_value=date(2026,11,23));clock.start();self.addCleanup(clock.stop)
        self.trainer=get_user_model().objects.create_user('trainer',is_staff=True)
        self.participant=get_user_model().objects.create_user('participant')
        self.data=dict(title='Ранкова практика',discipline='Йога',start_date=date(2026,11,24),end_date=date(2026,12,3),weekdays=['1','3'],start_time=time(6),duration_minutes=60,capacity=10,request_key=uuid4())

    def test_exact_weekdays_and_inclusive_period(self):
        series,count=create_series(self.data)
        self.assertEqual(count,4)
        self.assertEqual(list(series.sessions.values_list('day',flat=True)),[date(2026,11,24),date(2026,11,26),date(2026,12,1),date(2026,12,3)])
        self.assertTrue(all(s.start_time==time(6) and s.duration_minutes==60 and s.status=='scheduled' for s in series.sessions.all()))

    def test_repeated_post_no_duplicates_and_changed_parameters_rejected(self):
        self.client.force_login(self.trainer);url=reverse('series_create')
        for _ in range(2):self.assertEqual(self.client.post(url,{**self.data,'action':'create'}).status_code,302)
        self.assertEqual(SessionSeries.objects.count(),1);self.assertEqual(Session.objects.count(),4)
        self.assertContains(self.client.post(url,{**self.data,'title':'Інша','action':'create'}),'Ця форма вже використана')
        self.assertEqual(Session.objects.count(),4)

    def test_preview_has_no_writes(self):
        self.client.force_login(self.trainer);url=reverse('series_create')
        self.assertContains(self.client.get(url),'06:00')
        self.assertContains(self.client.post(url,{**self.data,'action':'preview'}),'Буде створено 4 занять')
        self.assertEqual(SessionSeries.objects.count(),0);self.assertEqual(Session.objects.count(),0)

    def test_invalid_period_weekdays_capacity_and_duration(self):
        for changes in [{'end_date':date(2026,11,23)},{'weekdays':[]},{'capacity':11},{'duration_minutes':0},{'start_date':date(2026,11,1)},{'end_date':date(2028,1,1)},{'end_date':date(2026,11,24),'weekdays':['3']}]:
            with self.subTest(changes=changes):self.assertFalse(SessionSeriesForm({**self.data,**changes}).is_valid())

    def test_extension_preserves_history_bookings_and_is_idempotent(self):
        series,_=create_series(self.data);first,second=list(series.sessions.all())[:2]
        first.status='held';first.save();second.status='cancelled';second.save()
        booking=Booking.objects.create(session=first,participant=self.participant,attendance='attended')
        series,n=extend_series(series.pk,date(2026,12,10));self.assertEqual(n,2)
        self.assertEqual(extend_series(series.pk,date(2026,12,10))[1],0)
        self.assertEqual(extend_series(series.pk,date(2026,12,1))[1],0)
        self.assertEqual(series.sessions.count(),6)
        first.refresh_from_db();second.refresh_from_db();booking.refresh_from_db()
        self.assertEqual((first.status,second.status,booking.attendance),('held','cancelled','attended'))
        self.assertEqual(create_series(self.data)[1],0)
        with self.assertRaises(ValidationError):extend_series(series.pk,date(2030,1,1))

    def test_extension_skips_elapsed_dates(self):
        series,_=create_series(self.data)
        with patch('django.utils.timezone.localdate',return_value=date(2026,12,9)):
            self.assertEqual(extend_series(series.pk,date(2026,12,10))[1],1)
        self.assertFalse(series.sessions.filter(day=date(2026,12,8)).exists())

    def test_booking_and_holding_one_date_leave_rest_and_analytics_correct(self):
        series,_=create_series(self.data);first=series.sessions.first()
        self.client.force_login(self.participant)
        self.assertEqual(self.client.post(reverse('booking',args=[first.pk,'book'])).status_code,302)
        self.assertEqual(Booking.objects.count(),1);self.client.force_login(self.trainer)
        with patch('django.utils.timezone.localdate',return_value=first.day):
            self.assertEqual(self.client.post(reverse('session_action',args=[first.pk,'hold'])).status_code,302)
        self.assertEqual(series.sessions.filter(status='scheduled').count(),3)
        response=self.client.get(reverse('schedule'));self.assertContains(response,'<h2>Ранкова практика</h2>',count=3);self.assertContains(response,'06:00 (Київ)',count=3)
        panel=self.client.get(reverse('dashboard')+'?cutoff=2026-12-10')
        self.assertEqual(panel.context['held_count'],1);self.assertEqual(panel.context['capacity'],10)

    def test_permissions_csrf_and_methods(self):
        series,_=create_series(self.data)
        urls=[reverse('series_create'),reverse('series_detail',args=[series.pk]),reverse('series_extend',args=[series.pk])]
        for user in [None,self.participant]:
            if user:self.client.force_login(user)
            for url in urls:self.assertEqual(self.client.post(url,{**self.data,'action':'create'}).status_code,302)
        self.assertEqual(Session.objects.count(),4)
        secure=Client(enforce_csrf_checks=True);secure.force_login(self.trainer)
        for url in [urls[0],urls[2]]:self.assertEqual(secure.post(url,self.data).status_code,403)
        self.client.force_login(self.trainer)
        self.assertEqual(self.client.get(urls[2]).status_code,405);self.assertEqual(self.client.delete(urls[0]).status_code,405);self.assertEqual(self.client.post(urls[1]).status_code,405)
        self.assertContains(self.client.get(reverse('dashboard')),'Створити повторювані заняття')

    def test_unique_occurrence_and_transaction_rollback(self):
        series,_=create_series(self.data);first=series.sessions.first()
        with self.assertRaises(IntegrityError),transaction.atomic():Session.objects.create(series=series,day=first.day,title='Duplicate',discipline='Йога',capacity=10)
        with patch('studio.recurrence._populate',side_effect=RuntimeError('interrupted')):
            with self.assertRaises(RuntimeError):create_series({**self.data,'request_key':uuid4()})
        self.assertEqual(SessionSeries.objects.count(),1);self.assertEqual(Session.objects.count(),4)

    def test_dst_and_other_discipline_keep_local_time(self):
        series,n=create_series({**self.data,'discipline':'Пілатес','start_date':date(2027,3,25),'end_date':date(2027,4,1),'weekdays':['3','6']})
        self.assertEqual(n,3);self.assertEqual(set(series.sessions.values_list('start_time',flat=True)),{time(6)})
        self.assertEqual(set(series.sessions.values_list('discipline',flat=True)),{'Пілатес'})

    def test_extension_view_validation(self):
        series,_=create_series(self.data);self.client.force_login(self.trainer);url=reverse('series_extend',args=[series.pk])
        self.assertContains(self.client.post(url,{'end_date':'bad'}),'Введіть')
        self.assertEqual(self.client.post(url,{'end_date':'2026-12-10'}).status_code,302)
        self.assertContains(self.client.get(reverse('series_detail',args=[series.pk])),'10.12.2026')
        self.assertEqual(series.sessions.count(),6)
