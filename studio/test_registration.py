from unittest.mock import patch
from datetime import date
from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse
from .models import Booking, Session


class RegistrationTests(TestCase):
    def setUp(self):
        clock=patch("django.utils.timezone.localdate", return_value=date(2026,10,24))
        clock.start();self.addCleanup(clock.stop)
    def credentials(self, **extra):
        return {'username': 'new_participant', 'password1': 'Practice!7482Fresh',
                'password2': 'Practice!7482Fresh', **extra}

    def test_form_and_navigation(self):
        self.assertContains(self.client.get('/'), 'href="/register/"')
        self.assertContains(self.client.get('/login/'), 'href="/register/"')
        self.assertContains(self.client.get('/register/'), 'csrfmiddlewaretoken')

    def test_registration_login_permissions_and_booking(self):
        session = Session.objects.create(title='Практика', discipline='Йога',
                                        day=date(2026, 10, 24), capacity=10)
        self.assertRedirects(self.client.post(reverse('register'), self.credentials(
            is_staff='1', is_superuser='1', groups='1', user_permissions='1')), '/classes/')
        user = get_user_model().objects.get(username='new_participant')
        self.assertTrue(user.check_password('Practice!7482Fresh'))
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)
        self.assertFalse(user.groups.exists())
        self.assertFalse(user.user_permissions.exists())
        self.assertEqual(str(user.pk), self.client.session['_auth_user_id'])
        self.assertEqual(self.client.get('/trainer/').status_code, 302)
        self.assertEqual(self.client.get('/admin/').status_code, 302)
        self.assertRedirects(self.client.post(reverse('booking', args=[session.pk, 'book'])), '/classes/')
        self.assertEqual(Booking.objects.get(participant=user).session, session)
        self.assertContains(self.client.get('/classes/'), '1 з 10')
        self.client.post('/logout/')
        self.assertTrue(self.client.login(username='new_participant', password='Practice!7482Fresh'))

    def test_duplicate_username(self):
        get_user_model().objects.create_user('new_participant')
        response = self.client.post('/register/', self.credentials())
        self.assertTrue(response.context['form'].errors.get('username'))
        self.assertEqual(get_user_model().objects.count(), 1)
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_invalid_passwords_and_empty_submission(self):
        for fields in ({'password2': 'Different!7482'}, {'password1': '123', 'password2': '123'}):
            response = self.client.post('/register/', self.credentials(**fields))
            self.assertTrue(response.context['form'].errors)
        response = self.client.post('/register/', {})
        self.assertTrue(response.context['form'].errors)
        self.assertEqual(get_user_model().objects.count(), 0)

    def test_csrf_required(self):
        client = Client(enforce_csrf_checks=True)
        self.assertEqual(client.post('/register/', self.credentials()).status_code, 403)
        client.get('/register/')
        token = client.cookies['csrftoken'].value
        self.assertRedirects(client.post('/register/', self.credentials(csrfmiddlewaretoken=token)), '/classes/')

    def test_authenticated_user_cannot_create_another_account(self):
        user = get_user_model().objects.create_user('existing')
        self.client.force_login(user)
        self.assertRedirects(self.client.post('/register/', self.credentials()), '/classes/')
        self.assertEqual(get_user_model().objects.count(), 1)
        self.assertEqual(str(user.pk), self.client.session['_auth_user_id'])

    def test_other_http_methods_rejected(self):
        self.assertEqual(self.client.put('/register/').status_code, 405)
