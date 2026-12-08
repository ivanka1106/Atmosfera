"""Four scrollable pages; existing domain views retain validation and authorization."""
import calendar
from copy import copy
from datetime import date
from functools import wraps
from django import forms
from django.contrib import messages
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth import get_user_model
from django.http import HttpResponseBadRequest
from django.db.models import Q
from django.shortcuts import render, redirect, get_object_or_404
from django.template.loader import render_to_string
from django.template.response import TemplateResponse
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_http_methods
from . import views, content_views, participant_views, assistant_views, insight_views
from . import model_views, weekly_views, workspace_views, support_views, series_views
from .models import Session, SupportRequest, ClientNotification, KnowledgeArticle

class KnowledgeForm(forms.ModelForm):
    class Meta:
        model=KnowledgeArticle
        fields=['title','body','keywords','published']
        labels={'title':'Назва правила або відповіді','body':'Текст для сайту й помічника','keywords':'Ключові слова для пошуку','published':'Опублікувати'}
        widgets={'body':forms.Textarea(attrs={'rows':7})}

class SessionForm(forms.ModelForm):
    class Meta:
        model=Session
        fields=['title','discipline','day','start_time','duration_minutes','capacity','meeting_url']
        widgets={'day':forms.DateInput(attrs={'type':'date'}),'start_time':forms.TimeInput(attrs={'type':'time'})}
    def clean_day(self):
        day=self.cleaned_data['day']
        if day<timezone.localdate():raise forms.ValidationError('Нову дату розкладу оберіть від сьогодні.')
        return day
    def clean_start_time(self):
        value=self.cleaned_data['start_time']
        if value is None:raise forms.ValidationError('Вкажіть час заняття за Києвом.')
        return value
    def clean_duration_minutes(self):
        value=self.cleaned_data['duration_minutes']
        if value is None:raise forms.ValidationError('Вкажіть тривалість заняття.')
        return value

def get_request(request):
    req=copy(request);req.method='GET';req.POST=request.POST.copy();req.POST.clear()
    return req

def fragment(response,name,request):
    if not isinstance(response,TemplateResponse):return response
    return render_to_string('studio/sections/'+name+'.html',response.context_data,request=request)

def page_return(view,page,anchor):
    """Mutation endpoints may return to their containing page, never an arbitrary URL."""
    @wraps(view)
    def wrapped(request,*args,**kwargs):
        response=view(request,*args,**kwargs)
        if request.method=='POST' and request.POST.get('return_page')==page and response.status_code in (301,302,303):
            return redirect(reverse(page)+('?view=overview' if page=='insights' else '')+'#'+anchor)
        return response
    return wrapped

@require_http_methods(["GET","POST"])
def schedule(request):
    read=get_request(request)
    profile_response=None
    if request.method=='POST':
        if request.GET.get('panel')!='profile' or not request.user.is_authenticated or request.user.is_staff:
            return HttpResponseBadRequest('Невідома дія.')
        profile_response=participant_views.profile(request)
        if profile_response.status_code in (301,302,303):return redirect(reverse('schedule')+'#my-classes')
    base=views.schedule(read)
    context=dict(base.context_data)
    today=timezone.localdate()
    try:
        month=date.fromisoformat(request.GET.get('month',today.strftime('%Y-%m')+'-01')+'-01' if len(request.GET.get('month',''))==7 else request.GET.get('month',today.strftime('%Y-%m')+'-01'))
        if not 1900<=month.year<=2200:raise ValueError()
    except ValueError:return HttpResponseBadRequest('Оберіть коректний місяць.')
    counts={}
    for item in context['sessions']:
        counts[item.day]=counts.get(item.day,0)+1
    context['calendar_weeks']=[[{'day':d,'current':d.month==month.month,'count':counts.get(d,0)} for d in week] for week in calendar.Calendar().monthdatescalendar(month.year,month.month)]
    context['calendar_month']=month;context['month_title']=['Січень','Лютий','Березень','Квітень','Травень','Червень','Липень','Серпень','Вересень','Жовтень','Листопад','Грудень'][month.month-1]
    context['rules_html']=fragment(content_views.rules(read),'rules',request)
    if request.user.is_authenticated and not request.user.is_staff:
        profile_response=profile_response or participant_views.profile(read)
        for booking in profile_response.context_data['bookings']:
            url=booking.session.meeting_url
            booking.session.safe_meeting_url=url if url.startswith(('https://','http://')) else ''
        context['profile_html']=fragment(profile_response,'profile',request)
        context['client_notifications']=ClientNotification.objects.filter(recipient=request.user)[:30]
    return render(request,'studio/four_schedule.html',context)

def threads_context(request):
    threads=SupportRequest.objects.select_related('participant').prefetch_related('messages').order_by('-created_at','-pk')
    if not request.user.is_staff:threads=threads.filter(participant=request.user)
    return {'threads':threads,'new_thread_form':support_views.NewThreadForm(),'message_form':support_views.MessageForm()}

def support_action(request):
    panel=request.GET.get('panel')
    if panel=='thread':
        try:pk=int(request.POST.get('thread',''))
        except ValueError:return HttpResponseBadRequest('Некоректне звернення.')
        return support_views.support_thread(request,pk)
    if panel=='escalate':return assistant_views.support_create(request)
    if panel=='new':return support_views.inbox(request)
    return None

@require_http_methods(["GET","POST"])
def assistant(request):
    active_view='support' if request.GET.get('panel') in ('thread','escalate','new') else request.GET.get('view','chat')
    if active_view not in ('chat','rules','support'):return HttpResponseBadRequest('Невідомий розділ.')
    if active_view=='rules':
        return render(request,'studio/four_assistant.html',{'active_view':'rules','rules_html':fragment(content_views.rules(get_request(request)),'rules',request)})
    if not request.user.is_authenticated:
        return render(request,'studio/four_assistant.html',{'active_view':active_view,'login_form':AuthenticationForm(request),'login_next':reverse('assistant')+'?view='+active_view})
    result=None;support_error=None
    if request.method=='POST' and request.GET.get('panel') in ('thread','escalate','new'):
        if request.user.is_staff and request.GET.get('panel')=='new':return HttpResponseBadRequest('Нові клієнтські звернення створюються з клієнтського облікового запису.')
        result=support_action(request)
        if result.status_code in (301,302,303):return redirect(reverse('assistant')+'?view=support#support')
        if not isinstance(result,TemplateResponse):return result
        support_error=result.context_data.get('form')
        result=None
    if result is None:result=assistant_views.assistant(get_request(request) if request.GET.get('panel') in ('thread','escalate','new') else request)
    if result.status_code in (301,302,303):return redirect(reverse('assistant')+'#answer')
    context=threads_context(request);context.update(result.context_data);context.update(active_view=active_view,assistant_html=fragment(result,'assistant',request),support_error=support_error)
    return render(request,'studio/four_assistant.html',context)

@require_http_methods(["GET","POST"])
def analytics(request):
    if not request.user.is_authenticated:
        return render(request,'studio/four_analytics.html',{'login_form':AuthenticationForm(request),'login_next':reverse('insights')})
    if not request.user.is_staff:
        return render(request,'studio/four_analytics.html',status=403)
    read=get_request(request);selected=request.GET.get('panel','');response=None
    mapping={'forecast':'model','review':'model','settings':'assistant','thread':'assistant','knowledge':'assistant','session':'overview','series':'overview'}
    active=mapping.get(selected,request.GET.get('view','overview'))
    if active not in ('overview','model','assistant','clients'):return HttpResponseBadRequest('Невідомий розділ.')
    targets={'forecast':model_views.model_forecast,'review':weekly_views.weekly_review,'settings':workspace_views.studio_settings,'series':series_views.series_create}
    session_form=SessionForm(request.POST if request.method=='POST' and selected=='session' else None)
    article_id=request.POST.get('article') if selected=='knowledge' and request.method=='POST' else request.GET.get('article')
    article=None
    if article_id:
        if not article_id.isdigit():return HttpResponseBadRequest('Некоректний матеріал.')
        article=get_object_or_404(KnowledgeArticle.objects.exclude(slug__in=['prices','about-atmosfera']),pk=int(article_id))
    knowledge_form=KnowledgeForm(request.POST if request.method=='POST' and selected=='knowledge' else None,instance=article,initial={'published':True} if article is None else None)
    if request.method=='POST':
        if selected=='knowledge':
            if knowledge_form.is_valid():
                item=knowledge_form.save(commit=False)
                if not item.pk:
                    import uuid
                    item.slug='rule-'+uuid.uuid4().hex[:16]
                item.save()
                messages.success(request,'Матеріал збережено. Опубліковані правила відразу доступні на сайті та для пошуку помічником.')
                return redirect(reverse('insights')+'?view=assistant&article='+str(item.pk)+'#knowledge')
        elif selected=='session':
            if session_form.is_valid():
                session_form.save();messages.success(request,'Заняття додано до календаря.')
                return redirect(reverse('insights')+'?view=overview#journal')
        elif selected in targets:
            response=targets[selected](request)
            if response.status_code in (301,302,303):return redirect(reverse('insights')+'?view='+active+'#'+selected)
            if not isinstance(response,TemplateResponse):return response
        elif selected=='thread':
            response=support_action(request)
            if response.status_code in (301,302,303):return redirect(reverse('insights')+'?view=assistant#support')
            if not isinstance(response,TemplateResponse):return response
        else:return HttpResponseBadRequest('Невідома дія.')
    groups={
        'overview':[('overview','insights',insight_views.insights),('journal','dashboard',views.dashboard),('series','series_form',series_views.series_create)],
        'model':[('forecast','model_forecast',model_views.model_forecast),('review','weekly_review',weekly_views.weekly_review),('experiment','model_experiment',insight_views.model_experiment)],
        'assistant':[('settings','studio_settings',workspace_views.studio_settings),('assistant-stats','assistant_stats',assistant_views.assistant_stats)],
        'clients':[]}
    sections=[];overview_context={}
    for key,name,view in groups[active]:
        part=response if selected==key and isinstance(response,TemplateResponse) else view(read)
        if not isinstance(part,TemplateResponse):return part
        if key=='overview':overview_context=part.context_data
        sections.append({'id':key,'html':fragment(part,name,request)})
    context=threads_context(request) if active=='assistant' else {}
    context.update(overview_context)
    clients=get_user_model().objects.filter(is_staff=False).select_related('participantprofile').order_by('username') if active=='clients' else []
    client_query=request.GET.get('q','').strip()[:100]
    if active=='clients' and client_query:
        clients=clients.filter(Q(username__icontains=client_query)|Q(first_name__icontains=client_query)|Q(last_name__icontains=client_query)|Q(email__icontains=client_query))
    context.update(sections=sections,active_view=active,session_form=session_form,participants=clients,client_query=client_query,knowledge_form=knowledge_form,selected_article=article,
        articles=KnowledgeArticle.objects.exclude(slug__in=['prices','about-atmosfera']).order_by('title') if active=='assistant' else [],
        all_rules=KnowledgeArticle.objects.exclude(slug__in=['prices','about-atmosfera']).order_by('title') if active=='assistant' else [])
    if selected=='thread' and isinstance(response,TemplateResponse):context['support_error']=response.context_data.get('form')
    return render(request,'studio/four_analytics.html',context)
