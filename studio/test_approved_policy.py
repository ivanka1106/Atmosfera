from io import StringIO
from datetime import datetime,date,time,timedelta
from zoneinfo import ZoneInfo
from unittest.mock import patch,MagicMock
import json
from django.test import TestCase,Client,override_settings
from django.core.management import call_command
from django.contrib.auth import get_user_model
from django.utils.translation import override
from .models import Session,Booking,BookingCancellation,PolicyRevision,KnowledgeArticle,ClientNotification
from .policies import policy,cancellation_deadline,booking_deadline
from .assistant_engine import answer_question
KYIV=ZoneInfo('Europe/Kyiv')

def at(day,hour,minute=0,second=0):return datetime(2026,11,day,hour,minute,second,tzinfo=KYIV)

class ApprovedPolicyTests(TestCase):
    def setUp(self):
        clock=patch('studio.views.timezone.localdate',return_value=date(2026,11,25));clock.start();self.addCleanup(clock.stop)
        call_command('apply_approved_policy',stdout=StringIO())
        self.u=get_user_model().objects.create_user('policy-client')
        self.other=get_user_model().objects.create_user('other-client')
        self.staff=get_user_model().objects.create_user('policy-trainer',is_staff=True)
        self.s=Session.objects.create(title='Morning',discipline='Yoga',day=date(2026,11,26),start_time=time(6),duration_minutes=60,capacity=2)
        self.client.force_login(self.u)
    def action(self,name,clock):
        with patch('studio.policies.policy_now',return_value=clock):
            return self.client.post(f'/sessions/{self.s.pk}/booking/{name}/', {'policy_ack':'1','policy_version':policy()['version']} if name=='book' else {})
    def test_approved_rules_and_previous_versions_preserved(self):
        self.assertEqual(PolicyRevision.objects.count(),21)
        self.assertIn('21:00',KnowledgeArticle.objects.get(slug='cancel').body)
        revision=PolicyRevision.objects.get(article_slug='cancel')
        self.assertIn('не визначені',revision.previous['body'])
        self.assertFalse(KnowledgeArticle.objects.get(slug='cancellation-draft').published)
        article=KnowledgeArticle.objects.get(slug='cancel');article.body='Пізніше редагування тренеркою';article.save()
        KnowledgeArticle.objects.filter(slug='pause-draft').update(published=True)
        call_command('apply_approved_policy',stdout=StringIO());article.refresh_from_db()
        self.assertFalse(KnowledgeArticle.objects.get(slug='pause-draft').published)
        self.assertEqual(article.body,'Пізніше редагування тренеркою');self.assertEqual(PolicyRevision.objects.count(),21)
    def test_booking_boundary_and_snapshot(self):
        self.assertEqual(booking_deadline(self.s),at(26,5,30))
        self.assertEqual(self.action('book',at(26,5,30)).status_code,302)
        self.assertEqual(Booking.objects.get().policy_version,policy()['version'])
        self.client.force_login(self.other)
        self.assertEqual(self.action('book',at(26,5,30,1)).status_code,409)
        self.assertEqual(Booking.objects.count(),1)
    def test_unknown_start_requires_trainer(self):
        self.s.start_time=None;self.s.save()
        self.assertEqual(self.action('book',at(25,10)).status_code,409)
        self.assertFalse(Booking.objects.exists())
    def test_early_cancel_inclusive_and_no_visit(self):
        self.action('book',at(25,10));self.action('cancel',at(25,21))
        event=BookingCancellation.objects.get();self.assertEqual(event.kind,'early');self.assertEqual(event.review,'')
        b=Booking.objects.get();self.assertEqual(b.status,'cancelled');self.assertEqual(b.attendance,'unknown')
        self.assertEqual(cancellation_deadline(self.s),at(25,21))
    def test_late_cancel_audit_survives_rebooking(self):
        self.action('book',at(25,10));self.action('cancel',at(25,21,0,1))
        event=BookingCancellation.objects.get();self.assertEqual((event.kind,event.review),('late','pending'))
        self.action('book',at(26,5));self.assertEqual(BookingCancellation.objects.count(),1)
        self.assertEqual(Booking.objects.get().status,'confirmed')
        self.assertContains(self.client.get('/profile/'),'Історія скасувань')
        self.assertContains(self.client.get('/profile/'),'Очікує обліку студією')
    def test_existing_booking_not_retroactively_charged(self):
        Booking.objects.create(session=self.s,participant=self.u)
        self.action('cancel',at(26,5))
        event=BookingCancellation.objects.get();self.assertEqual((event.kind,event.review),('legacy',''))
    def test_manual_review_permissions_csrf_and_final_decision(self):
        self.action('book',at(25,10));self.action('cancel',at(25,22));event=BookingCancellation.objects.get()
        url=f'/trainer/cancellations/{event.pk}/review/'
        self.assertEqual(self.client.post(url,{'review':'restored','reason':'Replacement participant'}).status_code,302)
        event.refresh_from_db();self.assertEqual(event.review,'pending')
        strict=Client(enforce_csrf_checks=True);strict.force_login(self.staff)
        self.assertEqual(strict.post(url,{'review':'restored','reason':'Replacement participant'}).status_code,403)
        self.client.force_login(self.staff)
        self.client.post(url,{'review':'restored','reason':'Replacement participant'})
        event.refresh_from_db();self.assertEqual(event.review,'restored');self.assertEqual(event.reviewed_by,self.staff)
        self.client.post(url,{'review':'recorded_used','reason':'Duplicate decision'})
        event.refresh_from_db();self.assertEqual(event.review,'restored')
    def test_failed_notice_rolls_back_cancellation(self):
        self.action('book',at(25,10))
        with patch('studio.views.booking_notice',side_effect=RuntimeError('interrupted')):
            with self.assertRaises(RuntimeError):self.action('cancel',at(25,22))
        self.assertFalse(BookingCancellation.objects.exists());self.assertEqual(Booking.objects.get().status,'confirmed')
    def test_policy_faq_both_languages_and_unknown_discount(self):
        for lang,q,slug,needle in [('uk','Як забронювати заняття?','booking','30'),('en','Як забронювати заняття?','booking','30'),('uk','Чи є заморозка абонемента?','pause','7'),('en','Чи є заморозка абонемента?','pause','7'),('uk','Коли можна скасувати запис?','cancel','21:00'),('en','Коли можна скасувати запис?','cancel','21:00')]:
            with self.subTest(lang=lang,q=q),override(lang):
                result=answer_question(self.u,q)
                self.assertIn(slug,[r['slug'] for r in result['sources']])
                source=next(r for r in result['sources'] if r['slug']==slug)
                self.assertIn(needle,source['body']);self.assertEqual(source['policy_version'],policy()['version'])
        self.assertEqual(answer_question(self.u,'Чи є знижка для пенсіонерів?')['mode'],'fallback')
    def test_updated_public_rules_english(self):
        response=self.client.get('/rules/',HTTP_ACCEPT_LANGUAGE='en')
        self.assertContains(response,'21:00');self.assertContains(response,'35 календарних днів')
        self.assertNotContains(response,'not yet approved')
        self.assertNotContains(response,'PROJECT FOR APPROVAL')
    @override_settings(ATMOSFERA_RAG_ENABLED=True,ATMOSFERA_RAG_BACKEND='ollama',ATMOSFERA_RAG_MODEL='qwen3:4b')
    def test_rag_context_contains_only_published_sources_with_revision(self):
        response=MagicMock();response.__enter__.return_value.read.return_value=json.dumps({'done':True,'response':json.dumps({'answer':'One pause up to 7 days.','sources':['pause']})}).encode()
        with override('en'),patch('studio.local_rag.urlopen',return_value=response) as net:
            result=answer_question(self.u,'Чи є заморозка абонемента?',True)
        self.assertEqual(result['mode'],'rag')
        payload=json.loads(net.call_args.args[0].data);docs=json.loads(payload['prompt'])['DOCUMENTS']
        self.assertIn(policy()['version'],str(docs));self.assertNotIn('pause-draft',str(docs));self.assertIs(payload['think'],False)
    def test_cancellation_log_private(self):
        self.action('book',at(25,10));self.action('cancel',at(25,22))
        self.client.force_login(self.other)
        self.assertNotContains(self.client.get('/profile/'),'Morning')
    def test_kyiv_dst_is_preserved(self):
        self.s.day=date(2027,3,28)
        deadline=cancellation_deadline(self.s)
        self.assertEqual(deadline.utcoffset(),timedelta(hours=2))
        self.assertEqual(booking_deadline(self.s).utcoffset(),timedelta(hours=3))
    def test_local_model_availability_reports_digest_not_generation(self):
        response=MagicMock();response.__enter__.return_value.read.return_value=json.dumps({'models':[{'name':'qwen3:4b','digest':'test-digest','size':123}]}).encode()
        output=StringIO()
        with override_settings(ATMOSFERA_RAG_MODEL='qwen3:4b'),patch('studio.management.commands.check_local_model.urlopen',return_value=response) as net:
            call_command('check_local_model',stdout=output)
        self.assertIn('"generation_tested": false',output.getvalue());self.assertIn('test-digest',output.getvalue())
        self.assertEqual(net.call_args.args[0],'http://127.0.0.1:11434/api/tags')
    def test_local_model_connection_failure_is_explicit(self):
        from django.core.management.base import CommandError
        with patch('studio.management.commands.check_local_model.urlopen',side_effect=OSError('no local service')):
            with self.assertRaisesMessage(CommandError,'No generation was performed'):
                call_command('check_local_model')

    def test_new_policy_requires_explicit_acknowledgement(self):
        with patch('studio.policies.policy_now',return_value=at(25,10)):
            response=self.client.post(f'/sessions/{self.s.pk}/booking/book/')
        self.assertEqual(response.status_code,400);self.assertFalse(Booking.objects.exists())
        with patch('studio.policies.policy_now',return_value=at(25,22)):
            page=self.client.get('/classes/')
        self.assertContains(page,'name="policy_ack"')
        self.assertContains(page,'Дедлайн скасування вже минув')
