from django.utils.translation import gettext_lazy as _
from time import perf_counter
from datetime import timedelta
from django import forms
from django.conf import settings
from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Count, Avg
from django.shortcuts import get_object_or_404, render, redirect
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_POST
from .assistant_engine import answer_question
from .local_rag import enabled as local_rag_enabled
from .models import AssistantEvent, ClientNotification, KnowledgeArticle, SupportRequest

class QuestionForm(forms.Form):
    question = forms.CharField(label=_('Ваше запитання'), max_length=500, widget=forms.Textarea(attrs={'rows': 2, 'placeholder': _('Наприклад: як скасувати запис?')}))
    use_generation = forms.BooleanField(label=_('Сформулювати відповідь мовною моделлю (запитання буде передано зовнішньому сервісу)'), required=False)

@login_required
@require_http_methods(['GET', 'POST'])
def assistant(request):
    form = QuestionForm(request.POST if request.method == 'POST' else None)
    enabled = local_rag_enabled() or bool(settings.ATMOSFERA_RAG_ENABLED and settings.ATMOSFERA_OPENAI_KEY and settings.ATMOSFERA_RAG_MODEL)
    # Local generation follows studio settings; clients only enter their question.
    # External providers retain their explicit consent control.
    if local_rag_enabled() or not enabled:
        form.fields.pop('use_generation')
    key = f'assistant_history_{request.user.pk}'
    if request.method == 'POST' and form.is_valid():
        since = timezone.now() - timedelta(minutes=1)
        if AssistantEvent.objects.filter(participant=request.user, created_at__gte=since).count() >= 15:
            form.add_error(None, _('Забагато запитань. Спробуйте через хвилину.'))
        else:
            start = perf_counter()
            use_generation = local_rag_enabled() or form.cleaned_data.get('use_generation', False)
            result = answer_question(request.user, form.cleaned_data['question'], use_generation)
            AssistantEvent.objects.create(participant=request.user, mode=result['mode'], source_slugs=[s['slug'] for s in result['sources']], latency_ms=round((perf_counter() - start) * 1000))
            request.session[key] = [result]
            return redirect('assistant')
    return render(request, 'studio/assistant.html', {'form': form, 'history': request.session.get(key, []), 'rag_enabled': enabled})

@login_required
@require_http_methods(['GET'])
def notifications(request):
    page = Paginator(ClientNotification.objects.filter(recipient=request.user), 20).get_page(request.GET.get('page'))
    return render(request, 'studio/notifications.html', {'page': page})

@login_required
@require_POST
def notification_read(request, pk):
    item = get_object_or_404(ClientNotification, pk=pk, recipient=request.user)
    if item.read_at is None:
        item.read_at = timezone.now()
        item.save(update_fields=['read_at'])
    return redirect('notifications')

@login_required
@require_POST
def support_create(request):
    form = QuestionForm(request.POST)
    if form.is_valid():
        since = timezone.now() - timedelta(minutes=5)
        if SupportRequest.objects.filter(participant=request.user, created_at__gte=since).count() >= 3:
            messages.error(request, _('Звернення вже збережено. Зачекайте перед новим зверненням.'))
        elif not SupportRequest.objects.filter(participant=request.user, question=form.cleaned_data['question'], status='open').exists():
            thread=SupportRequest.objects.create(participant=request.user, question=form.cleaned_data['question'])
            return redirect('support_thread',pk=thread.pk)
            messages.success(request, _('Звернення збережено для студії. Автоматична відповідь у реальному часі не передбачена.'))
        else:
            messages.info(request, _('Таке відкрите звернення вже є.'))
    else:
        messages.error(request, _('Введіть запитання довжиною до 500 символів.'))
    return redirect('assistant')

@staff_member_required
@require_http_methods(['GET'])
def assistant_stats(request):
    events = AssistantEvent.objects.all()
    return render(request, 'studio/assistant_stats.html', {'total': events.count(), 'modes': events.values('mode').annotate(count=Count('pk')), 'latency': events.aggregate(value=Avg('latency_ms'))['value'], 'published': KnowledgeArticle.objects.filter(published=True).count(), 'open_requests': SupportRequest.objects.filter(status='open').count()})

# Deferred rendering also allows the four main pages to compose these sections.
from django.template.response import TemplateResponse as render
