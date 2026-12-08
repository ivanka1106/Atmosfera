import json
from pathlib import Path
from django.core.management.base import BaseCommand
from django.core.management import call_command
from studio.models import KnowledgeArticle
class Command(BaseCommand):
    help = "Add week 7 knowledge without overwriting trainer edits. Drafts remain unpublished."
    def handle(self, *args, **kwargs):
        call_command('seed_assistant', stdout=self.stdout)
        rows=json.loads((Path(__file__).resolve().parents[2]/'knowledge_week7.json').read_text(encoding='utf-8'))
        count=0
        for row in rows:
            slug=row.pop('slug')
            _, created=KnowledgeArticle.objects.get_or_create(slug=slug,defaults=row)
            count+=created
        KnowledgeArticle.objects.filter(slug='joining',body__startswith='Відеопосилання у поточному прототипі ще не зберігається.').update(body='Після бронювання відкрийте «Моя практика», оберіть заняття та перейдіть до підключення. Посилання бачать лише записаний учасник і персонал. Якщо тренерка ще не додала посилання, зверніться до неї. Перехід не підтверджує фактичного відвідування.')
        self.stdout.write(f'Додано матеріалів сьомого тижня: {count}. Правки тренерки збережено.')
