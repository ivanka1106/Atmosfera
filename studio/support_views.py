from datetime import timedelta
from django import forms
from django.contrib.auth.decorators import login_required
from django.contrib.admin.views.decorators import staff_member_required
from django.core.paginator import Paginator
from django.db import transaction
from django.http import HttpResponse
from django.shortcuts import get_object_or_404,render,redirect
from django.utils import timezone
from django.views.decorators.http import require_http_methods
from .models import SupportRequest,SupportMessage,ClientNotification

class MessageForm(forms.Form):
    body=forms.CharField(label='Ваше повідомлення',max_length=2000,widget=forms.Textarea(attrs={'rows':4}))
class NewThreadForm(forms.Form):
    question=forms.CharField(label='Запитання до студії',max_length=500,widget=forms.Textarea(attrs={'rows':4}))

@login_required
@require_http_methods(['GET','POST'])
def inbox(request):
    if request.user.is_staff:return redirect('studio_inbox')
    form=NewThreadForm(request.POST or None)
    if request.method=='POST' and form.is_valid():
        if SupportRequest.objects.filter(participant=request.user,created_at__gte=timezone.now()-timedelta(minutes=5)).count()>=3:
            form.add_error(None,'Забагато нових звернень. Продовжіть наявне листування або спробуйте через 5 хвилин.')
        else:
            thread=SupportRequest.objects.create(participant=request.user,question=form.cleaned_data['question'])
            return redirect('support_thread',pk=thread.pk)
    threads=SupportRequest.objects.filter(participant=request.user).order_by('-created_at','-pk')
    return render(request,'studio/support_inbox.html',{'page':Paginator(threads,20).get_page(request.GET.get('page')),'form':form})

@staff_member_required
@require_http_methods(['GET'])
def studio_inbox(request):
    threads=SupportRequest.objects.select_related('participant').order_by('status','-created_at','-pk')
    status=request.GET.get('status','open')
    if status in ('open','closed'):threads=threads.filter(status=status)
    return render(request,'studio/support_inbox.html',{'page':Paginator(threads,30).get_page(request.GET.get('page')),'status':status})

@login_required
@require_http_methods(['GET','POST'])
@transaction.atomic
def support_thread(request,pk):
    qs=SupportRequest.objects.all() if request.user.is_staff else SupportRequest.objects.filter(participant=request.user)
    thread=get_object_or_404(qs.select_for_update().select_related('participant'),pk=pk)
    if request.method=='POST' and request.user.is_staff and request.POST.get('action') in ('close','reopen'):
        thread.status='closed' if request.POST['action']=='close' else 'open';thread.save(update_fields=['status'])
        return redirect('support_thread',pk=pk)
    form=MessageForm(request.POST or None)
    if request.method=='POST' and form.is_valid():
        if SupportMessage.objects.filter(author=request.user,created_at__gte=timezone.now()-timedelta(minutes=5)).count()>=10:
            form.add_error(None,'Забагато повідомлень. Спробуйте через кілька хвилин.')
        else:
            body=form.cleaned_data['body']
            SupportMessage.objects.create(thread=thread,author=request.user,is_studio=request.user.is_staff,body=body)
            thread.status='open';thread.save(update_fields=['status'])
            if request.user.is_staff:
                ClientNotification.objects.create(recipient=thread.participant,kind='studio_reply',title='Студія відповіла на ваше звернення',body=body[:1500])
            return redirect('support_thread',pk=pk)
    return render(request,'studio/support_thread.html',{'thread':thread,'thread_messages':thread.messages.select_related('author'),'form':form})

from django.template.response import TemplateResponse as render
