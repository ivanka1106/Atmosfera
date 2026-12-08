import json,tempfile
from io import StringIO
from pathlib import Path
from unittest.mock import patch
from django.test import TestCase
from django.core.management import call_command,CommandError
from django.contrib.auth import get_user_model

class ModelVerificationTests(TestCase):
    def setUp(self):get_user_model().objects.create_user('verification-client')
    def profiles(self):return [dict(status='scored',p_active_week=[.1]*4,p_any_next_horizon=.3,expected_active_weeks=.4) for _ in range(400)]
    def run_check(self):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'check.json'
            try:call_command('verify_models',username='verification-client',output=str(path),stdout=StringIO(),stderr=StringIO())
            except CommandError:pass
            return json.loads(path.read_text())
    @patch('studio.management.commands.verify_models.score_csv')
    @patch('studio.management.commands.verify_models.probe_local_model',return_value={'available':False})
    def test_missing_model_is_not_success(self,probe,score):
        score.return_value=self.profiles();r=self.run_check();self.assertTrue(r['bgbb']['passed']);self.assertFalse(r['rag']['generation_tested']);self.assertFalse(r['rag']['passed'])
    @patch('studio.management.commands.verify_models.enabled',return_value=True)
    @patch('studio.management.commands.verify_models.probe_local_model',return_value={'available':True})
    @patch('studio.management.commands.verify_models.score_csv')
    @patch('studio.management.commands.verify_models.answer_question')
    def test_retrieval_fallback_is_not_generation(self,answer,score,probe,enabled):
        score.return_value=self.profiles();answer.return_value=dict(mode='retrieval',generation_status='fallback',answer='21:00 1000',sources=[{'slug':'cancel'},{'slug':'prices'}]);r=self.run_check();self.assertTrue(r['rag']['generation_tested']);self.assertFalse(r['rag']['passed'])
    @patch('studio.management.commands.verify_models.enabled',return_value=True)
    @patch('studio.management.commands.verify_models.probe_local_model',return_value={'available':True})
    @patch('studio.management.commands.verify_models.score_csv')
    @patch('studio.management.commands.verify_models.answer_question')
    def test_two_actual_modes_and_expected_facts_required(self,answer,score,probe,enabled):
        score.return_value=self.profiles();answer.side_effect=[dict(mode='rag',generation_status='completed',answer='До 21:00.',sources=[{'slug':'cancel'}]),dict(mode='rag',generation_status='completed',answer='1 000 грн.',sources=[{'slug':'prices'}])]
        r=self.run_check();self.assertTrue(r['rag']['passed']);self.assertTrue(r['bgbb']['passed']);self.assertEqual(answer.call_count,2)
