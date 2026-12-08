import json
from pathlib import Path
from django.core.management import call_command
from django.core.management.base import BaseCommand
from django.db import transaction
from studio.models import KnowledgeArticle, PolicyRevision
from studio.policies import policy
class Command(BaseCommand):
    help='Publish studio policy with revision history; preserve custom edits.'
    @transaction.atomic
    def handle(self,*args,**options):
        call_command('apply_approved_policy',stdout=self.stdout)
        story=json.loads((Path(__file__).resolve().parents[2]/'data/studio_story.json').read_text(encoding='utf-8'))
        story_slug=story.pop('slug')
        KnowledgeArticle.objects.get_or_create(slug=story_slug,defaults=story)
        old=json.loads((Path(__file__).resolve().parents[2]/'data/approved_policy.json').read_text(encoding='utf-8'))
        old_by={r['slug']:r['uk']['body'] for r in old['articles']}
        count=0;preserved=[]
        for row in policy()['articles']:
            slug=row['slug'];article=KnowledgeArticle.objects.get(slug=slug)
            if PolicyRevision.objects.filter(version=policy()['version'],article_slug=slug).exists():continue
            # apply_approved_policy uses the current policy. If a custom edit survived, do not overwrite it.
            if article.body not in (row['uk']['body'],old_by.get(slug)):
                preserved.append(slug);continue
            before={k:getattr(article,k) for k in ('title','body','keywords','published')}
            values={**row['uk'],'published':True}
            for k,v in values.items():setattr(article,k,v)
            article.save()
            PolicyRevision.objects.create(version=policy()['version'],article_slug=slug,previous=before,applied=values);count+=1
        self.stdout.write(self.style.SUCCESS(f'Публікацію завершено. Додатково оновлено: {count}.'))
        if preserved:self.stdout.write('Власні редакції збережено, перевірте вручну: '+', '.join(preserved))
