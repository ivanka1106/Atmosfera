from django.contrib.auth.decorators import login_required
from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth.views import LoginView
from django.contrib.auth import get_user_model
from django.shortcuts import redirect,render
from django.views.decorators.http import require_GET,require_http_methods
from django.core.paginator import Paginator
from django.conf import settings
from django.utils import timezone
from .models import PolicyRevision,KnowledgeArticle,SupportRequest
from .policies import policy

@login_required
@require_GET
def account_home(request):
    return redirect('insights') if request.user.is_staff else redirect('/classes/#my-classes')

class StudioLoginView(LoginView):
    template_name='studio/login.html'
    redirect_authenticated_user=True
    next_page='/account/'
trainer_login=StudioLoginView.as_view(extra_context={'studio_login':True})

@staff_member_required
@require_GET
def participants(request):
    qs=get_user_model().objects.filter(is_staff=False).order_by('username')
    query=request.GET.get('q','').strip()[:100]
    if query:qs=qs.filter(username__icontains=query)
    return render(request,'studio/participants.html',{'page':Paginator(qs,25).get_page(request.GET.get('page')),'query':query})

@staff_member_required
@require_http_methods(['GET','POST'])
def studio_settings(request):
    from .models import AssistantConfiguration
    from .local_rag import enabled,probe_local_model
    from .assistant_engine import answer_question
    notice=''
    config=AssistantConfiguration.objects.filter(pk=1).first()
    if request.method=='POST':
        action=request.POST.get('action')
        if action not in ('probe','enable','disable','generate_test'):
            from django.http import HttpResponseBadRequest
            return HttpResponseBadRequest('Невідома дія.')
        config,_=AssistantConfiguration.objects.get_or_create(pk=1)
        if action=='disable':
            config.enabled=False;config.save(update_fields=['enabled']);notice='Локальну генерацію вимкнено. Довідка та листування продовжують працювати.'
        elif action in ('probe','enable'):
            result=probe_local_model();config.last_check=result;config.checked_at=timezone.now()
            fields=['last_check','checked_at']
            if action=='enable':
                config.enabled=bool(result['available'] and settings.ATMOSFERA_RAG_BACKEND=='ollama');fields.append('enabled')
            config.save(update_fields=fields);notice=result['message']
        else:
            result=answer_question(request.user,'Коли можна скасувати ранкову практику?',settings.ATMOSFERA_RAG_BACKEND=='ollama' and enabled())
            config.last_generation={'actual_mode':result['mode'],'generation_status':result.get('generation_status'),'answer':result['answer'],'sources':[s['slug'] for s in result['sources']],'model':settings.ATMOSFERA_RAG_MODEL}
            config.generation_checked_at=timezone.now();config.save(update_fields=['last_generation','generation_checked_at'])
            notice='Отримано відповідь мовної моделі. Перевірте зміст і джерела нижче.' if result['mode']=='rag' else 'Фактичної генерації не підтверджено. Показано довідку або резервну відповідь.'
    return render(request,'studio/studio_settings.html',{'policy_version':policy()['version'],'policy_count':PolicyRevision.objects.filter(version=policy()['version']).count(),'expected_policy_count':len(policy()['articles']),'published_count':KnowledgeArticle.objects.filter(published=True).count(),'rag_configured':enabled(),'rag_state':config,'notice':notice,'rag_backend':settings.ATMOSFERA_RAG_BACKEND,'rag_model':settings.ATMOSFERA_RAG_MODEL,'open_requests':SupportRequest.objects.filter(status='open').count()})

# Deferred rendering also allows the four main pages to compose these sections.
from django.template.response import TemplateResponse as render
