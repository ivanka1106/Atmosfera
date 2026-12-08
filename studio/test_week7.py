import json
from io import StringIO
from unittest.mock import patch, MagicMock
from django.test import TestCase, override_settings
from django.core.management import call_command
from django.contrib.auth import get_user_model
from .models import KnowledgeArticle
from .assistant_engine import answer_question
from .local_rag import generate_local

class Week7Tests(TestCase):
    def setUp(self):
        call_command('seed_week7',stdout=StringIO())
        self.user=get_user_model().objects.create_user('week7')
    def test_public_content_and_draft_separation(self):
        response=self.client.get('/rules/')
        self.assertContains(response,'Камерний формат Atmosfera')
        self.assertNotContains(response,'20:00')
        self.assertNotContains(response,'ПРОЄКТ ДЛЯ ПОГОДЖЕННЯ')
        self.assertEqual(KnowledgeArticle.objects.filter(published=True).count(),15)
        self.assertEqual(KnowledgeArticle.objects.filter(published=False).count(),5)
        self.assertContains(self.client.get('/about/'),'Іванна Пабат')
        self.assertEqual(self.client.get('/').status_code,200)
    def test_seed_preserves_trainer_edits(self):
        article=KnowledgeArticle.objects.get(slug='camera');article.body='Власний текст';article.published=False;article.save()
        call_command('seed_week7',stdout=StringIO());article.refresh_from_db()
        self.assertEqual(article.body,'Власний текст');self.assertFalse(article.published)
        self.assertEqual(KnowledgeArticle.objects.count(),20)
    def test_new_faq_without_network(self):
        with patch('studio.local_rag.urlopen') as net:
            result=answer_question(self.user,'Як підготувати килимок та обладнання?')
        net.assert_not_called();self.assertIn('preparation',[s['slug'] for s in result['sources']])
    @override_settings(ATMOSFERA_RAG_ENABLED=True,ATMOSFERA_RAG_BACKEND='ollama',ATMOSFERA_RAG_MODEL='local-test',ATMOSFERA_OPENAI_KEY='')
    def test_local_rag_contract_and_fallback(self):
        article=KnowledgeArticle.objects.get(slug='preparation')
        def reply(value):
            obj=MagicMock();obj.__enter__.return_value.read.return_value=json.dumps(value).encode();return obj
        good={'done':True,'response':json.dumps({'answer':'Підготуйте килимок.','sources':['preparation']})}
        with patch('studio.local_rag.urlopen',return_value=reply(good)) as net:
            result=answer_question(self.user,'Як підготувати килимок та обладнання?',True)
            self.assertEqual(result['mode'],'rag')
            self.assertEqual(net.call_args.args[0].full_url,'http://127.0.0.1:11434/api/generate')
        bad={'done':True,'response':json.dumps({'answer':'Вигадана відповідь','sources':['unknown']})}
        with patch('studio.local_rag.urlopen',return_value=reply(bad)):
            self.assertIsNone(generate_local('питання',[article]))
        with patch('studio.local_rag.urlopen',side_effect=TimeoutError):
            self.assertEqual(answer_question(self.user,'Як підготувати килимок та обладнання?',True)['mode'],'retrieval')
    @override_settings(ATMOSFERA_RAG_ENABLED=True,ATMOSFERA_RAG_BACKEND='ollama',ATMOSFERA_RAG_MODEL='local-test')
    def test_personal_route_does_not_call_model(self):
        with patch('studio.local_rag.urlopen') as net:
            self.assertEqual(answer_question(self.user,'Мої бронювання',True)['mode'],'bookings')
        net.assert_not_called()
        self.client.force_login(self.user)
        self.assertNotContains(self.client.get('/assistant/'),'Сформулювати відповідь локальною мовною моделлю')

class ParticipantFlowTests(TestCase):
    def setUp(self):
        from datetime import date
        from .models import Session,Booking
        self.a=get_user_model().objects.create_user('a');self.b=get_user_model().objects.create_user('b')
        self.trainer=get_user_model().objects.create_user('t',is_staff=True)
        self.s=Session.objects.create(title='Practice',discipline='Yoga',day=date(2026,11,27),capacity=5,meeting_url='https://example.org/private-meeting')
        self.booking=Booking.objects.create(session=self.s,participant=self.a)
    def test_meeting_private_and_cancelled_denied(self):
        self.client.force_login(self.b)
        self.assertEqual(self.client.get(f'/sessions/{self.s.pk}/meeting/').status_code,404)
        self.assertNotContains(self.client.get('/'),'private-meeting')
        self.client.force_login(self.a)
        self.assertContains(self.client.get(f'/sessions/{self.s.pk}/meeting/'),'https://example.org/private-meeting')
        self.booking.status='cancelled';self.booking.save()
        self.assertEqual(self.client.get(f'/sessions/{self.s.pk}/meeting/').status_code,404)
    def test_profile_and_feedback_roles(self):
        from .models import ParticipantProfile,PracticeFeedback
        self.client.force_login(self.a)
        self.client.post('/profile/',{'experience':'some','goals':'Регулярність','preferred_time':'Ранок'})
        self.assertEqual(ParticipantProfile.objects.get().participant,self.a)
        url=f'/bookings/{self.booking.pk}/feedback/'
        self.assertEqual(self.client.get(url).status_code,404)
        self.s.status='held';self.s.save();self.booking.attendance='attended';self.booking.save()
        self.client.post(url,{'rating':4,'participant_text':'Дякую','trainer_text':'forged'})
        obj=PracticeFeedback.objects.get();self.assertEqual(obj.rating,4);self.assertEqual(obj.trainer_text,'')
        self.client.force_login(self.b);self.assertEqual(self.client.get(url).status_code,404)
        self.client.force_login(self.trainer)
        self.client.post(f'/trainer/feedback/{self.booking.pk}/',{'trainer_text':'Ваш відгук отримано','rating':1})
        obj.refresh_from_db();self.assertEqual(obj.rating,4);self.assertEqual(obj.trainer_text,'Ваш відгук отримано')
        self.client.force_login(self.a);self.assertContains(self.client.get(url),'Ваш відгук отримано')
    def test_feedback_rating_and_csrf(self):
        from .models import PracticeFeedback
        from django.test import Client
        self.s.status='held';self.s.save();self.booking.attendance='attended';self.booking.save()
        self.client.force_login(self.a)
        self.client.post(f'/bookings/{self.booking.pk}/feedback/',{'rating':9,'participant_text':'x'})
        self.assertFalse(PracticeFeedback.objects.exists())
        strict=Client(enforce_csrf_checks=True);strict.force_login(self.a)
        self.assertEqual(strict.post('/profile/',{'experience':'some'}).status_code,403)
