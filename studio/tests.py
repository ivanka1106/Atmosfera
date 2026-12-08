from unittest.mock import patch
from datetime import date
from io import StringIO

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from .models import Booking, Session


class WorkflowTests(TestCase):
    def setUp(self):
        clock=patch("django.utils.timezone.localdate", return_value=date(2026,10,24))
        clock.start();self.addCleanup(clock.stop)
        users = get_user_model().objects
        self.participant = users.create_user('participant')
        self.other = users.create_user('other')
        self.trainer = users.create_superuser('trainer')
        self.day = date(2026, 10, 24)

    def session(self, **fields):
        return Session.objects.create(**{
            'title': 'Практика', 'discipline': 'Йога', 'day': self.day,
            'capacity': 1, **fields,
        })

    def test_schedule_booking_attendance_and_dashboard(self):
        session = self.session()
        empty = self.session(discipline='Пілатес')
        self.client.force_login(self.participant)
        self.assertContains(self.client.get(reverse('schedule')), 'Пілатес')
        booking_url = reverse('booking', args=[session.pk, 'book'])
        self.assertRedirects(self.client.post(booking_url), '/classes/')
        self.assertEqual(self.client.get(reverse('dashboard')).status_code, 302)
        self.client.force_login(self.trainer)
        for item in (session, empty):
            self.assertRedirects(self.client.post(reverse('session_action', args=[item.pk, 'hold'])),
                                 '/trainer/')
        path = reverse('dashboard') + '?cutoff=2026-10-24'
        self.assertEqual(self.client.get(path).context['occupancy'], '0.00%')
        booking = Booking.objects.get(session=session)
        self.assertEqual(self.client.post(reverse('attendance', args=[booking.pk]),
                                          {'attendance': 'attended'}).status_code, 302)
        after = self.client.get(path)
        self.assertContains(after, '50.00%')
        self.assertEqual(after.context['visits'], 1)
        self.assertEqual(after.context['profiles'][0]['visits28'], 1)

    def test_capacity_duplicates_and_cancellation(self):
        session = self.session()
        path = reverse('booking', args=[session.pk, 'book'])
        self.client.force_login(self.participant)
        self.assertEqual(self.client.post(path).status_code, 302)
        self.assertEqual(self.client.post(path).status_code, 409)
        self.client.force_login(self.other)
        self.assertEqual(self.client.post(path).status_code, 409)
        self.client.force_login(self.participant)
        self.assertEqual(self.client.post(reverse('booking', args=[session.pk, 'cancel'])).status_code, 302)
        self.client.force_login(self.other)
        self.assertEqual(self.client.post(path).status_code, 302)
        self.assertEqual(Booking.objects.filter(status='confirmed').count(), 1)

    def test_permissions_and_csrf(self):
        session = self.session()
        action = reverse('session_action', args=[session.pk, 'hold'])
        self.client.force_login(self.participant)
        self.assertEqual(self.client.post(action).status_code, 302)
        session.refresh_from_db()
        self.assertEqual(session.status, 'scheduled')
        from django.test import Client
        secure = Client(enforce_csrf_checks=True)
        secure.force_login(self.trainer)
        self.assertEqual(secure.post(action).status_code, 403)

    def test_seed_and_empty_session_denominator(self):
        for _ in range(2):
            call_command('seed_demo', stdout=StringIO())
        self.assertEqual(Booking.objects.count(), 191)
        self.client.force_login(self.trainer)
        self.assertContains(self.client.get('/admin/'), 'Бронювання')
        response = self.client.get(reverse('dashboard') + '?cutoff=2026-10-24')
        self.assertEqual((response.context['visits'], response.context['capacity']), (147, 280))
        self.assertContains(response, '52.50%')
        self.assertEqual(len(response.context['profiles']), 12)
