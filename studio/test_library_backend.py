import json
from pathlib import Path
from unittest.mock import patch
from django.test import TestCase
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from bgbb import predict_batch,summarize

class LibraryBackendTests(TestCase):
    def test_ready_library_matches_independent_historical_examples(self):
        from bgbb_reference import predict
        params=(2,3,.7,12)
        cases=[summarize([1,0]*4),summarize([0]*8),summarize([1]*9)]
        for args,result in zip(cases,predict_batch(params,cases)):
            ref=predict(params,*args)
            for actual,expected in zip(result['p_active_week'],ref['p_active_week']):self.assertAlmostEqual(actual,expected,places=8)
            self.assertAlmostEqual(result['p_any_next_horizon'],ref['p_any_next_horizon'],places=8)
    def test_full_csv_uses_library_without_calling_reference_kernel(self):
        staff=get_user_model().objects.create_user('library-trainer',is_staff=True)
        self.client.force_login(staff)
        data=(Path(settings.BASE_DIR)/'model_artifacts/synthetic_weekly_history.csv').read_bytes()
        with patch('bgbb_reference.predict',side_effect=AssertionError('Reference must not run')):
            response=self.client.post('/trainer/model/forecast/',{'weekly_csv':SimpleUploadedFile('weekly.csv',data),'output':'json'})
        self.assertEqual(response.status_code,200)
        result=response.json();self.assertEqual(result['implementation'],'pymc-marketing')
        self.assertEqual(len(result['profiles']),400)
        self.assertTrue(all(p['status']=='scored' for p in result['profiles']))
        for p in result['profiles']:
            self.assertAlmostEqual(sum(p['p_active_week']),p['expected_active_weeks'],places=9)
            self.assertTrue(0<=p['p_any_next_horizon']<=1)
    def test_comparison_provenance_and_selected_parameters(self):
        base=Path(settings.BASE_DIR)/'model_artifacts'
        artifact=json.loads((base/'bgbb_parameters.json').read_text(encoding='utf-8'));comparison=json.loads((base/'library_comparison.json').read_text(encoding='utf-8'))
        self.assertEqual(artifact['params'],comparison['pymc']['selected_params'])
        self.assertEqual(comparison['test_origins'],[24,28])
        self.assertEqual(len(comparison['lifetimes']['runs']),5)
        self.assertEqual(sum(r['status']=='completed' for r in comparison['lifetimes']['runs']),3)
