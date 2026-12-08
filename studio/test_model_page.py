from django.test import TestCase
from django.contrib.auth.models import User

class ModelPageTests(TestCase):
    def test_permissions_and_synthetic_provenance(self):
        url='/trainer/model/'
        self.assertEqual(self.client.get(url).status_code,302)
        user=User.objects.create_user('member',password='example-only')
        self.client.force_login(user)
        self.assertEqual(self.client.get(url).status_code,302)
        user.is_staff=True; user.save()
        response=self.client.get(url)
        self.assertEqual(response.status_code,200)
        self.assertContains(response,'400 синтетичних')
        self.assertContains(response,'перевагу BG/BB за MAE не доведено')
        self.assertContains(response,'score_weekly.py')
