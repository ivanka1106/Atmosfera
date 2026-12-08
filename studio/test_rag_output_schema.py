"""Regression coverage for the echoed/truncated Qwen response seen on Windows."""
import io
import json
from unittest.mock import patch
from django.test import TestCase, override_settings
from .local_rag import generate_local
from .models import KnowledgeArticle

@override_settings(ATMOSFERA_RAG_ENABLED=True, ATMOSFERA_RAG_BACKEND='ollama', ATMOSFERA_RAG_MODEL='qwen3:4b')
class LocalOutputSchemaTests(TestCase):
    def setUp(self):
        self.article = KnowledgeArticle.objects.create(slug='cancel', title='Скасування', body='До 21:00 напередодні.', published=True)

    def request(self, outer):
        with patch('studio.local_rag.urlopen', return_value=io.BytesIO(json.dumps(outer).encode())) as net:
            result = generate_local('Коли можна скасувати?', [self.article])
        return result, json.loads(net.call_args.args[0].data)

    def test_request_constrains_output_and_allowed_sources(self):
        answer, payload = self.request({'done': True, 'done_reason': 'stop', 'response': json.dumps({'answer': 'До 21:00 напередодні.', 'sources': ['cancel']})})
        self.assertEqual(answer, 'До 21:00 напередодні.')
        schema = payload['format']
        self.assertEqual(schema['required'], ['answer', 'sources'])
        self.assertFalse(schema['additionalProperties'])
        self.assertEqual(schema['properties']['sources']['items']['enum'], ['cancel'])
        self.assertFalse(payload['think'])

    def test_echoed_input_is_not_accepted_as_answer(self):
        answer, _ = self.request({'done': True, 'done_reason': 'stop', 'response': json.dumps({'QUESTION': 'Коли?', 'DOCUMENTS': []})})
        self.assertIsNone(answer)

    def test_token_limit_is_rejected_even_if_json_parses(self):
        answer, _ = self.request({'done': True, 'done_reason': 'length', 'response': json.dumps({'answer': 'До 21:00', 'sources': ['cancel']})})
        self.assertIsNone(answer)

    def test_unknown_sources_remain_rejected(self):
        answer, _ = self.request({'done': True, 'done_reason': 'stop', 'response': json.dumps({'answer': 'Відповідь', 'sources': ['unknown']})})
        self.assertIsNone(answer)
