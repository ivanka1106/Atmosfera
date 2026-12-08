import io,json
from pathlib import Path
from django.conf import settings
from django.test import TestCase,Client
from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from weekly_data import score_csv

HEADER='user_id,week,active,available,known,data_kind\n'
def data(n=12,known='1'):
    return HEADER+''.join(f'member,{i},{i%2},1,{known},synthetic\n' for i in range(1,n+1))

class WeeklyForecastTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.trainer=User.objects.create_user('coach',is_staff=True)
        cls.member=User.objects.create_user('member')
        cls.artifact=json.loads((Path(settings.BASE_DIR)/'model_artifacts/bgbb_parameters.json').read_text(encoding='utf-8'))
    def post(self,text,output='html'):
        self.client.force_login(self.trainer)
        return self.client.post('/trainer/model/forecast/',{'weekly_csv':SimpleUploadedFile('weekly.csv',text.encode()),'output':output})
    def test_scored_html_and_json_agree_without_mutating_users(self):
        expected=score_csv(io.StringIO(data()),self.artifact)[0]
        response=self.post(data())
        self.assertContains(response,'Прогноз готовий')
        result=self.post(data(),'json').json()['profiles'][0]
        self.assertAlmostEqual(result['expected_active_weeks'],expected['expected_active_weeks'])
        self.assertEqual(User.objects.count(),2)
    def test_short_and_unknown_histories_are_not_forecast(self):
        self.assertEqual(score_csv(io.StringIO(data(2)),self.artifact)[0]['status'],'insufficient_history')
        self.assertEqual(score_csv(io.StringIO(data(12,'0')),self.artifact)[0]['status'],'review_data')
        self.assertNotIn('expected_active_weeks',score_csv(io.StringIO(data(12,'0')),self.artifact)[0])
    def test_missing_duplicate_and_mixed_provenance(self):
        for text in [data()+ 'member,12,1,1,1,synthetic\n',data().replace('member,2,0,1,1,synthetic\n',''),data().replace('member,2,0,1,1,synthetic','member,2,0,1,1,reconstructed')]:
            self.assertEqual(score_csv(io.StringIO(text),self.artifact)[0]['status'],'review_data')
    def test_invalid_format_has_visible_error(self):
        for text in ['invalid\n',HEADER, data().replace('member,2,0','member,xx,0')]:
            self.assertEqual(self.post(text).status_code,400)
        self.assertContains(self.post('invalid\n'),'CSV повинен',status_code=400)
    def test_nonstaff_cannot_read_or_upload_or_download(self):
        self.client.force_login(self.member)
        for url in ['/trainer/model/forecast/','/trainer/model/sample/']:
            self.assertEqual(self.client.get(url).status_code,302)
            self.assertEqual(self.client.post(url).status_code,302)
    def test_post_requires_csrf_and_rejects_unsupported_method(self):
        client=Client(enforce_csrf_checks=True);client.force_login(self.trainer)
        self.assertEqual(client.post('/trainer/model/forecast/',{}).status_code,403)
        self.client.force_login(self.trainer)
        self.assertEqual(self.client.put('/trainer/model/forecast/').status_code,405)
    def test_downloaded_sample_scores_400_profiles(self):
        self.client.force_login(self.trainer)
        response=self.client.get('/trainer/model/sample/')
        self.assertEqual(response.status_code,200)
        profiles=score_csv(io.StringIO(response.content.decode('utf-8-sig')),self.artifact)
        self.assertEqual(len(profiles),400)
        self.assertTrue(all(row['status']=='scored' for row in profiles))
