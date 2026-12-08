from io import StringIO
from django.test import TestCase
from django.core.management import call_command
from django.contrib.auth import get_user_model
from django.utils.translation import override
from .assistant_engine import answer_question
from .models import KnowledgeArticle
from .pricing import price_list
class Week7LanguageTests(TestCase):
    def setUp(self):
        call_command('seed_week7',stdout=StringIO())
        self.u=get_user_model().objects.create_user('english-client')
    def test_language_switch_removed_and_prices_fixed(self):
        r=self.client.post('/i18n/setlang/',{'language':'en','next':'/prices/'})
        self.assertEqual(r.status_code,404)
        self.client.cookies['django_language']='en'
        r=self.client.get('/prices/');self.assertContains(r,'300 грн');self.assertNotContains(r,'€')
        self.assertEqual(price_list('en')['currency'],'UAH');self.assertEqual(price_list('uk')['currency'],'UAH')
    def test_public_pages_are_ukrainian_despite_browser_language(self):
        for url,needle in [('/classes/','Заняття і ціни'),('/about/','Живий контакт'),('/rules/','Правила студії')]:
            r=self.client.get(url,HTTP_ACCEPT_LANGUAGE='en');self.assertContains(r,needle);self.assertContains(r,'lang="uk"')
    def test_profile_and_ukrainian_faq(self):
        self.client.force_login(self.u)
        r=self.client.get('/profile/',HTTP_ACCEPT_LANGUAGE='en');self.assertContains(r,'Мої заняття');self.assertContains(r,'Зберегти анкету')
        result=answer_question(self.u,'Як підготувати килимок і обладнання?')
        self.assertIn('preparation',[a['slug'] for a in result['sources']])
        prices=answer_question(self.u,'Скільки коштує заняття?')
        self.assertIn('300 грн',str(prices['sources']));self.assertNotIn('€',str(prices['sources']))
    def test_studio_edits_are_not_replaced_by_old_translation(self):
        a=KnowledgeArticle.objects.get(slug='preparation');a.body='Змінено студією';a.save()
        r=self.client.get('/rules/',HTTP_ACCEPT_LANGUAGE='en');self.assertContains(r,'Змінено студією');self.assertNotContains(r,'Prepare a mat')
    def test_removed_language_endpoint_cannot_redirect_externally(self):
        r=self.client.post('/i18n/setlang/',{'language':'en','next':'https://example.invalid/phishing'})
        self.assertEqual(r.status_code,404);self.assertNotIn('example.invalid',r.get('Location',''))
    def test_review_export_has_no_fabricated_quality_scores(self):
        import tempfile,csv,os
        with tempfile.TemporaryDirectory() as folder:
            path=os.path.join(folder,'review.csv')
            call_command('prepare_rag_review',username=self.u.username,output=path,stdout=StringIO())
            with open(path,encoding='utf-8-sig',newline='') as f:rows=list(csv.DictReader(f))
            self.assertEqual(len(rows),20)
            self.assertTrue(all(r['correct_0_1']=='' and r['grounded_0_1']=='' for r in rows))
            self.assertFalse(any(r['actual_mode']=='rag' for r in rows))
    def test_past_classes_hidden_and_booking_rejected(self):
        from datetime import timedelta
        from django.utils import timezone
        from .models import Session,Booking
        past=Session.objects.create(title='Expired class',discipline='Yoga',day=timezone.localdate()-timedelta(days=1),capacity=5)
        future=Session.objects.create(title='Upcoming class',discipline='Yoga',day=timezone.localdate()+timedelta(days=1),capacity=5)
        self.assertNotContains(self.client.get('/classes/'),'Expired class')
        self.assertContains(self.client.get('/classes/'),'Upcoming class')
        self.client.force_login(self.u)
        self.assertEqual(self.client.post(f'/sessions/{past.pk}/booking/book/').status_code,409)
        self.assertFalse(Booking.objects.filter(session=past).exists())
        self.assertEqual(self.client.post(f'/sessions/{future.pk}/booking/book/').status_code,302)
