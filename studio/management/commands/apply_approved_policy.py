"""Publish the user-approved rules with an audit trail; preserve later trainer edits."""
from django.core.management.base import BaseCommand
from django.core.management import call_command
from django.db import transaction
from studio.models import KnowledgeArticle,PolicyRevision
from studio.policies import policy

class Command(BaseCommand):
    help='Apply approved policy 2026-11-25 and archive replaced text. Idempotent; later edits are preserved.'
    @transaction.atomic
    def handle(self,*args,**kwargs):
        call_command('seed_week7',stdout=self.stdout)
        data=policy();changed=0
        # Retain old draft text for reference, but never feed retired drafts to the assistant.
        KnowledgeArticle.objects.filter(slug__in=data.get('retired_slugs',[])).update(published=False)
        for row in data['articles']:
            slug=row['slug']
            if PolicyRevision.objects.filter(version=data['version'],article_slug=slug).exists():continue
            article=KnowledgeArticle.objects.filter(slug=slug).first()
            if article and PolicyRevision.objects.filter(article_slug=slug).exists():
                last=PolicyRevision.objects.filter(article_slug=slug).order_by('-applied_at','-pk').first()
                if article.body != last.applied.get('body'):
                    self.stdout.write(f'Збережено власну редакцію: {slug}.')
                    continue
            previous={k:getattr(article,k) for k in ('title','body','keywords','published')} if article else {}
            values={**row['uk'],'published':True}
            article,_=KnowledgeArticle.objects.update_or_create(slug=slug,defaults=values)
            PolicyRevision.objects.create(version=data['version'],article_slug=slug,previous=previous,applied=values)
            changed+=1
        self.stdout.write(self.style.SUCCESS(f"Застосовано редакцію {data['version']}: {changed} матеріалів. Повторний запуск не перезаписує пізніші правки тренерки."))
