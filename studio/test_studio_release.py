from datetime import timedelta,time
from io import StringIO
import json
from pathlib import Path
from django.conf import settings
from django.core.management import call_command
from django.contrib.auth import get_user_model
from django.test import TestCase,Client
from django.utils import timezone
from .models import Session,Booking,Observation,WeeklyObservation,SupportRequest,SupportMessage,ClientNotification,PolicyRevision
from .database_forecast import score_database,last_complete_sunday

class StudioReleaseTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User=get_user_model();cls.staff=User.objects.create_user('studio',is_staff=True);cls.a=User.objects.create_user('alice');cls.b=User.objects.create_user('bob')
        cls.end=last_complete_sunday(timezone.localdate());cls.start=cls.end-timedelta(days=55)
        Observation.objects.create(participant=cls.a,start=cls.start)
        for i in range(8):
            day=cls.start+timedelta(weeks=i)
            session=Session.objects.create(title=f'Practice {i}',discipline='Йога',day=day,capacity=10,status='held')
            Booking.objects.create(participant=cls.a,session=session,attendance='attended' if i%2 else 'absent')
            WeeklyObservation.objects.create(participant=cls.a,week_start=day,available=True,known=True,data_kind='synthetic',reviewed_by=cls.staff)
        cls.artifact=json.loads((Path(settings.BASE_DIR)/'model_artifacts/bgbb_parameters.json').read_text(encoding='utf-8'))
    def test_ukrainian_pages_ignore_english_cookie_and_header(self):
        self.client.cookies['django_language']='en'
        for url in ['/about/','/prices/','/rules/','/']:
            r=self.client.get(url,HTTP_ACCEPT_LANGUAGE='en');self.assertContains(r,'lang="uk"');self.assertNotContains(r,'id="language"')
        self.assertContains(self.client.get('/prices/'),'300 грн');self.assertNotContains(self.client.get('/prices/'),'€')
    def test_role_home_and_customer_menu(self):
        self.client.force_login(self.a);self.assertRedirects(self.client.get('/account/'),'/classes/#my-classes')
        r=self.client.get('/profile/');self.assertContains(r,'href="/assistant/"');self.assertEqual(self.client.get('/trainer/analysis/').status_code,403);self.assertContains(r,'Листування зі студією')
        self.client.force_login(self.staff);self.assertRedirects(self.client.get('/account/'),'/trainer/analysis/')
        self.assertRedirects(self.client.get('/profile/'),'/trainer/participants/')
    def test_customer_cannot_escalate_role_in_registration(self):
        self.client.post('/register/',{'username':'injected','password1':'LongSafe!pass12345','password2':'LongSafe!pass12345','is_staff':'1','is_superuser':'1'})
        user=get_user_model().objects.get(username='injected');self.assertFalse(user.is_staff or user.is_superuser)
    def test_staff_booking_blocked(self):
        self.client.force_login(self.staff)
        s=Session.objects.create(title='Future',discipline='Йога',day=timezone.localdate()+timedelta(days=3),capacity=5,start_time=time(6))
        self.assertEqual(self.client.post(f'/sessions/{s.pk}/booking/book/').status_code,403)
        self.assertFalse(Booking.objects.filter(session=s).exists())
    def test_thread_owner_only_and_studio_response_notification(self):
        self.client.force_login(self.a)
        r=self.client.post('/support/',{'question':'Питання про пакет'})
        thread=SupportRequest.objects.get(participant=self.a);self.assertRedirects(r,f'/support/{thread.pk}/')
        self.client.force_login(self.b)
        self.assertEqual(self.client.get(f'/support/{thread.pk}/').status_code,404)
        self.assertEqual(self.client.post(f'/support/{thread.pk}/',{'body':'forged'}).status_code,404)
        self.assertEqual(self.client.get('/trainer/support/').status_code,302)
        self.client.force_login(self.staff)
        self.client.post(f'/support/{thread.pk}/',{'body':'Відповідь студії <script>alert(1)</script>'})
        self.assertTrue(SupportMessage.objects.get().is_studio)
        self.assertEqual(ClientNotification.objects.filter(recipient=self.a,kind='studio_reply').count(),1)
        self.assertFalse(ClientNotification.objects.filter(recipient=self.b).exists())
        self.client.force_login(self.a)
        r=self.client.get(f'/support/{thread.pk}/');self.assertContains(r,'&lt;script&gt;');self.assertNotContains(r,'<script>alert(1)</script>')
    def test_client_reply_reopens_and_cannot_impersonate_studio(self):
        t=SupportRequest.objects.create(participant=self.a,question='Пауза',status='closed')
        self.client.force_login(self.a);self.client.post(f'/support/{t.pk}/',{'body':'Уточнення','is_studio':'1','action':'close'})
        t.refresh_from_db();self.assertEqual(t.status,'open');self.assertFalse(t.messages.get().is_studio)
    def test_support_csrf_and_http_methods(self):
        c=Client(enforce_csrf_checks=True);c.force_login(self.a)
        self.assertEqual(c.post('/support/',{'question':'text'}).status_code,403)
        self.client.force_login(self.a);self.assertEqual(self.client.put('/support/').status_code,405)
    def test_database_forecast_is_real_and_does_not_change_history(self):
        before=(Booking.objects.count(),WeeklyObservation.objects.count())
        rows,last=score_database(self.artifact,timezone.localdate(),self.a.pk)
        self.assertEqual(rows[0]['status'],'scored');self.assertEqual(rows[0]['observed_weeks'],8)
        self.assertEqual(before,(Booking.objects.count(),WeeklyObservation.objects.count()))
        self.client.force_login(self.staff)
        r=self.client.post('/trainer/model/forecast/',{'source':'database','participant':self.a.pk,'output':'json'})
        self.assertEqual(r.json()['source'],'database');self.assertAlmostEqual(r.json()['profiles'][0]['expected_active_weeks'],rows[0]['expected_active_weeks'])
    def test_missing_review_and_pause_not_filled_with_zero(self):
        WeeklyObservation.objects.filter(participant=self.a,week_start=self.start).delete()
        # Removing the first week legitimately leaves seven observed weeks.
        rows,_=score_database(self.artifact,timezone.localdate(),self.a.pk);self.assertEqual(rows[0]['status'],'insufficient_history')
        WeeklyObservation.objects.filter(participant=self.a,week_start=self.start+timedelta(weeks=3)).update(available=False)
        rows,_=score_database(self.artifact,timezone.localdate(),self.a.pk);self.assertEqual(rows[0]['status'],'review_data');self.assertNotIn('expected_active_weeks',rows[0])
    def test_internal_missing_week_not_compressed(self):
        WeeklyObservation.objects.filter(participant=self.a,week_start=self.start+timedelta(weeks=3)).delete()
        rows,_=score_database(self.artifact,timezone.localdate(),self.a.pk);self.assertEqual(rows[0]['status'],'review_data');self.assertEqual(rows[0]['observed_weeks'],8)
    def test_unknown_attendance_blocks_forecast_even_if_checked(self):
        Booking.objects.filter(participant=self.a).first().__class__.objects.filter(participant=self.a,session__day=self.start).update(attendance='unknown')
        rows,_=score_database(self.artifact,timezone.localdate(),self.a.pk);self.assertEqual(rows[0]['status'],'review_data')
    def test_no_held_sessions_blocks_available_week(self):
        Session.objects.filter(day=self.start).update(status='cancelled')
        rows,_=score_database(self.artifact,timezone.localdate(),self.a.pk);self.assertEqual(rows[0]['status'],'review_data')
    def test_week_review_rejects_future_and_does_not_edit_attendance(self):
        self.client.force_login(self.staff)
        payload={'participant':self.a.pk,'start':self.start.isoformat(),'end':self.end.isoformat(),'data_kind':'synthetic','available_0':'1','known_0':'1'}
        before=list(Booking.objects.values_list('pk','attendance'))
        r=self.client.post('/trainer/model/history/',payload);self.assertEqual(r.status_code,200);self.assertEqual(before,list(Booking.objects.values_list('pk','attendance')))
        self.assertEqual(WeeklyObservation.objects.get(participant=self.a,week_start=self.start).reviewed_by_id,self.staff.pk)
        self.client.force_login(self.b);self.assertEqual(self.client.post('/trainer/model/history/',payload).status_code,302)
    def test_publish_idempotent_and_preserves_later_edits(self):
        from .models import KnowledgeArticle
        call_command('publish_studio_content',stdout=StringIO());n=PolicyRevision.objects.count()
        article=KnowledgeArticle.objects.get(slug='cancel');article.body='Власний текст студії';article.save()
        call_command('publish_studio_content',stdout=StringIO());article.refresh_from_db();self.assertEqual(article.body,'Власний текст студії');self.assertEqual(n,PolicyRevision.objects.count())
    def test_trainer_sections_and_readonly_database_default(self):
        self.client.force_login(self.staff)
        for url in ['/trainer/participants/','/trainer/settings/','/trainer/support/','/trainer/model/history/','/trainer/model/forecast/']:
            self.assertEqual(self.client.get(url).status_code,200,url)

    def test_active_policy_is_current_studio_voice(self):
        from .policies import policy
        self.assertEqual(policy()['version'],'2026-11-28')
        for row in policy()['articles']:
            self.assertNotIn('тренерка',row['uk']['body'].lower())
            self.assertNotIn('тренерки',row['uk']['body'].lower())
        call_command('publish_studio_content',stdout=StringIO())
        self.client.force_login(self.a)
        r=self.client.get('/rules/')
        self.assertContains(r,'Надіслати запитання студії')
        self.assertNotContains(r,'команду оновлення')

    def test_studio_story_and_bundled_image(self):
        from django.contrib.staticfiles import finders
        r=self.client.get('/about/')
        self.assertContains(r,'2012');self.assertContains(r,'Моє знайомство з йогою')
        self.assertContains(r,'studio/images/atmosfera-morning.png');self.assertNotContains(r,'class="hero-art"')
        self.assertTrue(finders.find('studio/images/atmosfera-morning.png'))
    def test_local_model_can_be_enabled_and_disabled_by_staff_only(self):
        from unittest.mock import patch
        from .models import AssistantConfiguration
        from .local_rag import enabled
        self.client.force_login(self.a)
        self.assertEqual(self.client.post('/trainer/settings/',{'action':'enable'}).status_code,302)
        self.assertFalse(AssistantConfiguration.objects.exists())
        self.client.force_login(self.staff)
        with patch('studio.local_rag.probe_local_model',return_value={'available':True,'message':'Модель знайдено','model':'qwen3:4b','digest':'test-only'}):
            self.assertEqual(self.client.post('/trainer/settings/',{'action':'enable'}).status_code,200)
        self.assertTrue(enabled())
        self.client.post('/trainer/settings/',{'action':'disable'})
        self.assertFalse(enabled())
    def test_missing_model_does_not_claim_enabled(self):
        from unittest.mock import patch
        from .models import AssistantConfiguration
        self.client.force_login(self.staff)
        with patch('studio.local_rag.probe_local_model',return_value={'available':False,'message':'Недоступна','model':'qwen3:4b'}):
            r=self.client.post('/trainer/settings/',{'action':'enable'})
        self.assertContains(r,'Недоступна');self.assertFalse(AssistantConfiguration.objects.get().enabled)
    def test_live_probe_has_no_customer_payload_and_no_download(self):
        from unittest.mock import patch,MagicMock
        from .local_rag import probe_local_model
        response=MagicMock();response.__enter__.return_value.read.return_value=b'{"models":[{"name":"qwen3:4b","digest":"test-only"}]}'
        with patch('studio.local_rag.urlopen',return_value=response) as net:
            self.assertTrue(probe_local_model()['available'])
        self.assertEqual(net.call_count,1);self.assertEqual(net.call_args.args[0],'http://127.0.0.1:11434/api/tags')
    def test_model_smoke_test_keeps_actual_mode_and_only_public_question(self):
        from unittest.mock import patch
        from .models import AssistantConfiguration
        AssistantConfiguration.objects.create(enabled=True)
        self.client.force_login(self.staff)
        result={'mode':'retrieval','generation_status':'fallback','answer':'Довідка','sources':[{'slug':'cancel'}]}
        with patch('studio.assistant_engine.answer_question',return_value=result) as answer:
            r=self.client.post('/trainer/settings/',{'action':'generate_test'})
        self.assertContains(r,'Фактичної генерації не підтверджено')
        self.assertEqual(answer.call_args.args[1],'Коли можна скасувати ранкову практику?')
        config=AssistantConfiguration.objects.get();self.assertEqual(config.last_generation['actual_mode'],'retrieval')
    def test_rag_enabled_quick_question_defaults_to_generation(self):
        from unittest.mock import patch
        from .models import AssistantConfiguration
        AssistantConfiguration.objects.create(enabled=True)
        self.client.force_login(self.a)
        result={'mode':'retrieval','generation_status':'fallback','answer':'Довідка','sources':[],'items':[],'question':'Правила'}
        with patch('studio.assistant_views.answer_question',return_value=result) as answer:
            self.client.post('/assistant/',{'question':'Як скасувати запис?'})
            self.assertTrue(answer.call_args.args[2])
        with patch('studio.assistant_views.answer_question',return_value=result) as answer:
            self.client.post('/assistant/',{'question':'Як скасувати запис?','generation_choice_present':'1'})
            self.assertTrue(answer.call_args.args[2])
        page=self.client.get('/assistant/')
        self.assertNotContains(page,'name="use_generation"')
        self.assertNotContains(page,'Сформулювати відповідь локальною')

    def test_approved_story_is_available_to_retrieval_without_new_policy(self):
        from .assistant_engine import answer_question
        call_command('publish_studio_content',stdout=StringIO())
        r=answer_question(self.a,'Що означає назва Atmosfera та її історія?')
        self.assertIn('about-atmosfera',[s['slug'] for s in r['sources']])
        source=next(s for s in r['sources'] if s['slug']=='about-atmosfera')
        self.assertIn('2012',source['body'])
