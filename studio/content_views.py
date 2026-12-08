from django.shortcuts import render
from django.views.decorators.http import require_GET
from .models import KnowledgeArticle
from .article_locales import localized_articles, current_pricing_article
from .pricing import price_list
from .policies import policy, active
@require_GET
def about(request):
    return render(request, 'studio/about.html')
@require_GET
def rules(request):
    articles=localized_articles(KnowledgeArticle.objects.filter(published=True).exclude(slug__in=['prices','about-atmosfera']).order_by('title'))+[current_pricing_article()]
    definitions=[('Запис і підключення',('format','booking','joining','series','time')),('Скасування та паузи',('cancel','late-cancel','pause','trainer-cancel')),('Оплата й пакети',('prices','payment','package','refund')),('Підготовка й приватність',('preparation','levels','camera','recording','lateness','technical')),('Кабінет і зв’язок',('account','notifications','support'))]
    used={s for _,slugs in definitions for s in slugs}
    groups=[{'title':title,'articles':[a for slug in slugs for a in articles if a.slug==slug]} for title,slugs in definitions]
    extra=[a for a in articles if a.slug not in used]
    if extra:groups.append({'title':'Інші питання','articles':extra})
    return render(request,'studio/rules.html',{'policy_version':policy()['version'] if active() else '', 'groups':[g for g in groups if g['articles']]})

@require_GET
def prices(request):
    return render(request, "studio/prices.html", {"pricing":price_list()})

# Deferred rendering also allows the four main pages to compose these sections.
from django.template.response import TemplateResponse as render
