from datetime import date,time,timedelta
from io import StringIO
from unittest.mock import patch,MagicMock
import json
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase,Client,override_settings
from django.urls import reverse
from django.utils import timezone
from .models import Session,Booking,KnowledgeArticle,ClientNotification,SupportRequest,AssistantEvent
from .assistant_engine import answer_question

class AssistantTests(TestCase):
    def setUp(self):
        self.user=get_user_model().objects.create_user('client')
        self.other=get_user_model().objects.create_user('other')
        self.trainer=get_user_model().objects.create_user('trainer',is_staff=True)
        self.session=Session.objects.create(title='Ранкова практика',discipline='Йога',day=timezone.localdate()+timedelta(days=2),start_time=time(6),duration_minutes=60,capacity=10)
        call_command('seed_assistant',stdout=StringIO());self.client.force_login(self.user)
    def ask(self,q,**kw):return self.client.post(reverse('assistant'),{'question':q,**kw},follow=True)
    def test_faq_sources_without_network(self):
        with patch('studio.assistant_engine.urlopen') as net:r=answer_question(self.user,'Як скасувати запис?')
        net.assert_not_called();self.assertEqual(r['mode'],'retrieval');self.assertIn('cancel',[s['slug'] for s in r['sources']]);self.assertEqual(answer_question(self.user,'Серія записує автоматично?')['mode'],'retrieval')
        self.assertContains(self.ask('скасувати'),'Джерело: довідка cancel')
    def test_drafts_edits_and_seed_preservation(self):
        KnowledgeArticle.objects.create(slug='secret',title='Hidden',body='Hidden',keywords='секрет',published=False)
        self.assertEqual(answer_question(self.user,'секрет')['mode'],'fallback')
        a=KnowledgeArticle.objects.get(slug='cancel');a.body='Правка тренера';a.published=False;a.save()
        call_command('seed_assistant',stdout=StringIO());a.refresh_from_db();self.assertFalse(a.published);self.assertEqual(a.body,'Правка тренера')
        self.assertNotIn('cancel',[x['slug'] for x in answer_question(self.user,'скасувати')['sources']])
    def test_unknown_health_and_no_chat_writes(self):
        self.assertIn('prices',[x['slug'] for x in answer_question(self.user,'Скільки коштує абонемент?')['sources']])
        self.assertIn('лікарем',answer_question(self.user,'болить спина')['answer'])
        answer_question(self.user,'Забронюй заняття');self.assertEqual(Booking.objects.count(),0)
    def test_my_bookings_only_current_user(self):
        Booking.objects.create(session=self.session,participant=self.other)
        self.assertEqual(answer_question(self.user,'Мої бронювання')['items'],[])
        Booking.objects.create(session=self.session,participant=self.user)
        self.assertEqual(len(answer_question(self.user,'Мої бронювання')['items']),1)
        self.assertNotIn('other',str(answer_question(self.user,'Мої бронювання')))
    def test_live_schedule_capacity_and_past(self):
        Booking.objects.create(session=self.session,participant=self.other)
        Session.objects.create(title='Old',discipline='Йога',day=date(2020,1,1),capacity=10)
        r=answer_question(self.user,'Покажи розклад');self.assertEqual(len(r['items']),1);self.assertEqual(r['items'][0]['detail'],'Вільно 9 із 10 місць')
        Booking.objects.all().update(status='cancelled');self.assertEqual(answer_question(self.user,'Вільні місця')['items'][0]['detail'],'Вільно 10 із 10 місць')
    def test_auth_csrf_and_methods(self):
        self.client.logout()
        self.assertContains(self.client.get(reverse('assistant')),'Увійдіть у свій обліковий запис')
        for name in ['notifications','assistant_stats']:self.assertEqual(self.client.get(reverse(name)).status_code,302)
        c=Client(enforce_csrf_checks=True);c.force_login(self.user)
        for name in ['assistant','support_create']:self.assertEqual(c.post(reverse(name),{'question':'час'}).status_code,403)
        self.client.force_login(self.user);self.assertEqual(self.client.delete(reverse('assistant')).status_code,405);self.assertEqual(self.client.get(reverse('support_create')).status_code,405)
    def test_validation_xss_and_history_isolation(self):
        for q in ['', 'x'*501]:self.assertContains(self.ask(q),'errorlist')
        response=self.ask('<script>alert(1)</script>');self.assertNotContains(response,'<script>alert(1)</script>');self.assertContains(response,'&lt;script&gt;')
        self.client.force_login(self.other);self.assertNotContains(self.client.get(reverse('assistant')),'<strong>Ви:</strong>')
    def test_rate_limit_and_stats_access(self):
        for _ in range(15):AssistantEvent.objects.create(participant=self.user,mode='fallback',latency_ms=1)
        self.assertContains(self.ask('час'),'Забагато запитань');self.assertEqual(AssistantEvent.objects.count(),15)
        self.assertFalse(hasattr(AssistantEvent,'question'));self.assertEqual(self.client.get(reverse('assistant_stats')).status_code,302)
        self.client.force_login(self.trainer);self.assertContains(self.client.get(reverse('assistant_stats')),'не є оцінкою правильності')
    def test_support_explicit_and_idempotent(self):
        self.ask('ціна');self.assertEqual(SupportRequest.objects.count(),0)
        for _ in range(2):self.client.post(reverse('support_create'),{'question':'ціна'})
        self.assertEqual(SupportRequest.objects.count(),1);self.assertEqual(SupportRequest.objects.get().participant,self.user)
        for q in ['друге','третє','четверте']:self.client.post(reverse('support_create'),{'question':q})
        self.assertEqual(SupportRequest.objects.count(),3)
    @override_settings(ATMOSFERA_RAG_BACKEND="openai",ATMOSFERA_RAG_ENABLED=True,ATMOSFERA_OPENAI_KEY='test-key',ATMOSFERA_RAG_MODEL='configured-model')
    def test_optional_rag_consent_payload_and_failure(self):
        response=MagicMock();response.read.return_value=json.dumps({'status':'completed','output':[{'type':'message','content':[{'type':'output_text','text':'Відповідь за довідкою.'}]}]}).encode();response.__enter__.return_value=response
        with patch('studio.assistant_engine.urlopen',return_value=response) as net:
            self.ask('скасувати');net.assert_not_called();self.assertContains(self.ask('скасувати',use_generation='on'),'Відповідь за довідкою.')
            payload=json.loads(net.call_args.args[0].data);self.assertFalse(payload['store']);self.assertNotIn('client',payload['input'])
        with patch('studio.assistant_engine.urlopen',side_effect=TimeoutError) as net:
            self.assertEqual(answer_question(self.user,'скасувати',True)['mode'],'retrieval')
            net.reset_mock();answer_question(self.user,'Мої бронювання',True);net.assert_not_called()
    def test_booking_cancel_rebook_notifications(self):
        book=reverse('booking',args=[self.session.pk,'book']);cancel=reverse('booking',args=[self.session.pk,'cancel'])
        self.assertContains(self.client.post(book,follow=True),'Ваш запис підтверджено');self.assertEqual(ClientNotification.objects.count(),1)
        self.assertEqual(self.client.post(book).status_code,409);self.assertEqual(ClientNotification.objects.count(),1)
        self.client.post(cancel);self.client.post(book)
        self.assertEqual(list(ClientNotification.objects.order_by('pk').values_list('kind',flat=True)),['booked','cancelled','booked'])
        self.assertTrue(all(n.recipient==self.user for n in ClientNotification.objects.all()))
    def test_failed_booking_no_notifications_and_atomic_rollback(self):
        with patch('studio.views.booking_notice',side_effect=RuntimeError('interrupted')):
            with self.assertRaises(RuntimeError):self.client.post(reverse('booking',args=[self.session.pk,'book']))
        self.assertEqual(Booking.objects.count(),0)
        self.session.capacity=1;self.session.save();Booking.objects.create(session=self.session,participant=self.other)
        self.assertEqual(self.client.post(reverse('booking',args=[self.session.pk,'book'])).status_code,409);self.assertEqual(ClientNotification.objects.count(),0)
    def test_trainer_cancel_notifies_only_confirmed_once(self):
        Booking.objects.create(session=self.session,participant=self.user);Booking.objects.create(session=self.session,participant=self.other,status='cancelled')
        self.client.force_login(self.trainer);url=reverse('session_action',args=[self.session.pk,'cancel'])
        self.assertEqual(self.client.post(url).status_code,302);self.assertEqual(self.client.post(url).status_code,404)
        n=ClientNotification.objects.get();self.assertEqual(n.recipient,self.user);self.assertEqual(n.kind,'session_cancelled')
    def test_private_notifications_and_read_action(self):
        n=ClientNotification.objects.create(recipient=self.other,kind='booked',title='Private content',body='secret')
        self.assertNotContains(self.client.get(reverse('notifications')),'Private content');url=reverse('notification_read',args=[n.pk]);self.assertEqual(self.client.post(url).status_code,404)
        n.recipient=self.user;n.save();c=Client(enforce_csrf_checks=True);c.force_login(self.user);self.assertEqual(c.post(url).status_code,403)
        self.client.post(url);n.refresh_from_db();self.assertIsNotNone(n.read_at)
