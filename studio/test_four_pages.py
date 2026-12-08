from datetime import time,timedelta
from html.parser import HTMLParser
from io import StringIO
from unittest.mock import patch
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase,Client
from django.utils import timezone
from .models import Session,SupportRequest,SupportMessage,ClientNotification,AssistantConfiguration
class Navigation(HTMLParser):
    def __init__(self):super().__init__();self.main=False;self.links=[]
    def handle_starttag(self,tag,attrs):
        attrs=dict(attrs)
        if tag=='nav' and attrs.get('aria-label')=='Основне меню':self.main=True
        if self.main and tag=='a' and 'navlink' in attrs.get('class',''):self.links.append(attrs['href'])
    def handle_endtag(self,tag):
        if tag=='nav':self.main=False
class FourPageTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User=get_user_model();cls.staff=User.objects.create_user('studio',is_staff=True);cls.a=User.objects.create_user('customer');cls.b=User.objects.create_user('other')
        call_command('publish_studio_content',stdout=StringIO())
        cls.future=Session.objects.create(title='Майбутня практика',discipline='Йога',day=timezone.localdate()+timedelta(days=2),start_time=time(6),duration_minutes=60,capacity=10,meeting_url='https://example.org/PRIVATE-LINK')
    def test_exact_four_menus_for_all_roles(self):
        for user in (None,self.a,self.staff):
            if user:self.client.force_login(user)
            else:self.client.logout()
            for path in ('/','/classes/','/assistant/','/trainer/analysis/'):
                response=self.client.get(path);nav=Navigation();nav.feed(response.content.decode());self.assertEqual(nav.links,['/about/','/classes/','/assistant/','/trainer/analysis/']);self.assertNotIn(b'class="subnav"',response.content)
    def test_landing_picture_founder_demo_contacts(self):
        r=self.client.get('/')
        for text in ('atmosfera-morning.png','2012','Іванна Пабат','studio@atmosfera.example','Контакти студії'):self.assertContains(r,text)
    def test_calendar_rules_prices_no_private_link(self):
        r=self.client.get('/classes/')
        for text in ('Майбутня практика','Календар','Правила студії','300 грн'):self.assertContains(r,text)
        self.assertNotContains(r,'PRIVATE-LINK');self.assertNotContains(r,'<details')
    def test_analytics_denies_client_guest_login_only(self):
        SupportRequest.objects.create(participant=self.b,question='PRIVATE-QUESTION')
        r=self.client.get('/trainer/analysis/');self.assertContains(r,'Увійдіть');self.assertNotContains(r,'PRIVATE-QUESTION')
        self.client.force_login(self.a);r=self.client.get('/trainer/analysis/');self.assertEqual(r.status_code,403);self.assertNotIn(b'PRIVATE-QUESTION',r.content)
    def test_staff_all_sections_visible(self):
        self.client.force_login(self.staff);r=self.client.get('/trainer/analysis/')
        for view,texts in [('overview',('Заняття та журнал','Опублікувати заняття')),('model',('Прогноз активності','Якість тижневої історії','Порівняння готових')),('assistant',('Перевірити модель','Звернення клієнтів','База знань і правила')),('clients',('База клієнтів',))]:
            page=self.client.get('/trainer/analysis/',{'view':view})
            for text in texts:self.assertContains(page,text)
        self.assertNotContains(r,'<details')
    def test_support_inline_and_private(self):
        SupportRequest.objects.create(participant=self.b,question='PRIVATE-OTHER');self.client.force_login(self.a)
        self.assertRedirects(self.client.post('/assistant/?panel=new',{'question':'Моє питання'}),'/assistant/?view=support#support');thread=SupportRequest.objects.get(participant=self.a)
        self.assertNotContains(self.client.get('/assistant/?view=support'),'PRIVATE-OTHER');self.client.force_login(self.b)
        self.assertEqual(self.client.post('/assistant/?panel=thread',{'thread':thread.pk,'body':'attack'}).status_code,404)
    def test_staff_reply_notifies_owner(self):
        thread=SupportRequest.objects.create(participant=self.a,question='Питання');self.client.force_login(self.staff)
        self.assertRedirects(self.client.post('/trainer/analysis/?panel=thread',{'thread':thread.pk,'body':'Відповідь студії'}),'/trainer/analysis/?view=assistant#support')
        self.assertTrue(SupportMessage.objects.get().is_studio);self.assertEqual(ClientNotification.objects.get().recipient_id,self.a.pk)
    def test_model_controls_same_page_mocked_probe(self):
        self.client.force_login(self.staff)
        with patch('studio.local_rag.probe_local_model',return_value={'available':True,'message':'Знайдено','digest':'test','model':'qwen3:4b'}):r=self.client.post('/trainer/analysis/?panel=settings',{'action':'enable'})
        self.assertContains(r,'Локальні відповіді ввімкнено');self.assertTrue(AssistantConfiguration.objects.get(pk=1).enabled)
    def test_publish_session_staff_only(self):
        payload={'title':'Нова дата','discipline':'Йога','day':(timezone.localdate()+timedelta(days=7)).isoformat(),'start_time':'09:00','duration_minutes':60,'capacity':8,'meeting_url':'https://example.org/private'}
        self.client.force_login(self.a);self.assertEqual(self.client.post('/trainer/analysis/?panel=session',payload).status_code,403);self.assertFalse(Session.objects.filter(title='Нова дата').exists())
        self.client.force_login(self.staff);self.assertRedirects(self.client.post('/trainer/analysis/?panel=session',payload),'/trainer/analysis/?view=overview#journal');self.assertContains(self.client.get('/classes/'),'Нова дата')
    def test_csrf_and_get_read_only(self):
        c=Client(enforce_csrf_checks=True);c.force_login(self.staff);self.assertEqual(c.post('/trainer/analysis/?panel=settings',{'action':'enable'}).status_code,403)
        before=(Session.objects.count(),SupportMessage.objects.count(),AssistantConfiguration.objects.count());self.client.force_login(self.staff);self.client.get('/trainer/analysis/');self.assertEqual(before,(Session.objects.count(),SupportMessage.objects.count(),AssistantConfiguration.objects.count()))

    def test_public_assistant_has_no_staff_banner(self):
        self.client.force_login(self.staff);r=self.client.get('/assistant/')
        self.assertNotContains(r,'Вхід персоналу');self.assertContains(r,'Ваше запитання')
        r=self.client.get('/about/');self.assertNotContains(r,'реквізити вигадані');self.assertNotContains(r,'Демонстраційні контакти')
    def test_published_rule_is_retrievable_and_draft_is_private(self):
        from .models import KnowledgeArticle
        from .assistant_engine import answer_question
        self.client.force_login(self.staff)
        payload={'title':'Правило про термос','body':'На практику можна взяти термос із водою.','keywords':'термос','published':'on'}
        response=self.client.post('/trainer/analysis/?panel=knowledge',payload)
        self.assertEqual(response.status_code,302);article=KnowledgeArticle.objects.get(title=payload['title'])
        self.assertContains(self.client.get('/classes/'),payload['body'])
        self.assertIn(article.slug,[s['slug'] for s in answer_question(self.a,'термос')['sources']])
        payload['article']=article.pk;payload.pop('published')
        self.client.post('/trainer/analysis/?panel=knowledge',payload)
        self.assertNotContains(self.client.get('/classes/'),payload['body'])
        self.assertNotIn(article.slug,[s['slug'] for s in answer_question(self.a,'термос')['sources']])
    def test_client_cannot_edit_rules(self):
        from .models import KnowledgeArticle
        self.client.force_login(self.a)
        r=self.client.post('/trainer/analysis/?panel=knowledge',{'title':'Attack','body':'Injected','published':'on'})
        self.assertEqual(r.status_code,403);self.assertFalse(KnowledgeArticle.objects.filter(title='Attack').exists())

    def test_short_reply_does_not_repeat_source_bodies(self):
        from .assistant_engine import answer_question
        self.client.force_login(self.a)
        result=answer_question(self.a,'До якого часу можна скасувати ранкове заняття?')
        self.assertIn('21:00',result['answer']);self.assertLess(len(result['answer']),500)
        self.client.post('/assistant/',{'question':'До якого часу можна скасувати ранкове заняття?'})
        response=self.client.get('/assistant/')
        self.assertNotContains(response,'Додаткового грошового штрафу немає')
        self.assertContains(response,'Джерело: довідка cancel')
        self.assertNotContains(response,'<h3>Своєчасне скасування</h3>')
    def test_client_choices_and_public_rules(self):
        response=self.client.get('/assistant/?view=rules')
        self.assertContains(response,'Варіанти допомоги');self.assertContains(response,'Усі правила студії');self.assertContains(response,'21:00');self.assertContains(response,'Написати студії')
    def test_staff_can_see_full_rules_and_edit_each(self):
        self.client.force_login(self.staff);response=self.client.get('/trainer/analysis/?view=assistant')
        self.assertContains(response,'Усі правила й відповіді');self.assertContains(response,'Змінити правило');self.assertContains(response,'Додаткового грошового штрафу немає')

    def test_short_reference_keeps_relevant_exception(self):
        from .assistant_engine import concise_reference
        text='Після дедлайну заняття списується. Додаткового штрафу немає. Якщо місце займе інший учасник, заняття повертається після підтвердження студією.'
        answer=concise_reference(text,'Якщо місце займе інший учасник, мені повернуть заняття?')
        self.assertIn('після підтвердження студією',answer)
