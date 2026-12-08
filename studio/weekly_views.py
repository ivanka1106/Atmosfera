from datetime import timedelta
from django import forms
from django.contrib.auth import get_user_model
from django.contrib.admin.views.decorators import staff_member_required
from django.db import transaction
from django.shortcuts import render,redirect
from django.utils import timezone
from django.views.decorators.http import require_http_methods
from .models import WeeklyObservation
from .database_forecast import last_complete_sunday,week_facts

class ReviewForm(forms.Form):
    participant=forms.ModelChoiceField(label='Учасник',queryset=get_user_model().objects.none())
    start=forms.DateField(label='Початок: понеділок',widget=forms.DateInput(attrs={'type':'date'},format='%Y-%m-%d'))
    end=forms.DateField(label='Кінець: неділя',widget=forms.DateInput(attrs={'type':'date'},format='%Y-%m-%d'))
    data_kind=forms.ChoiceField(label='Походження даних',choices=[('','Оберіть джерело'),('documented','Підтверджений журнал сайту'),('synthetic','Синтетичний приклад'),('reconstructed','Відновлені записи')])
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs);self.fields['participant'].queryset=get_user_model().objects.filter(is_staff=False,is_active=True).order_by('username')
    def clean(self):
        data=super().clean();start=data.get('start');end=data.get('end')
        if start and end:
            if start.weekday()!=0 or end.weekday()!=6 or end<start or (end-start).days>727 or end>last_complete_sunday(timezone.localdate()):
                raise forms.ValidationError('Оберіть завершені повні тижні від понеділка до неділі, не більше 104 тижнів. Поточний незавершений тиждень не включається.')
        return data

@staff_member_required
@require_http_methods(['GET','POST'])
@transaction.atomic
def weekly_review(request):
    end=last_complete_sunday(timezone.localdate());start=end-timedelta(days=83)
    initial={'start':start,'end':end,'participant':request.GET.get('participant'),'data_kind':''}
    bound=request.POST if request.method=='POST' else request.GET if request.GET.get('start') else None
    form=ReviewForm(bound,initial=initial);rows=[];saved=False
    if bound and form.is_valid():
        data=form.cleaned_data;user=data['participant'];day=data['start'];idx=0
        while day<=data['end']:
            record=WeeklyObservation.objects.filter(participant=user,week_start=day).first();facts=week_facts(user,day)
            if request.method=='POST':
                available=request.POST.get(f'available_{idx}')=='1' and facts['classes']>0 and not facts['partial']
                known=request.POST.get(f'known_{idx}')=='1' and not facts['unknown'] and not facts['partial']
                record,_=WeeklyObservation.objects.update_or_create(participant=user,week_start=day,defaults={'available':available,'known':known,'data_kind':data['data_kind'],'reviewed_by':request.user})
                saved=True
            rows.append({'idx':idx,'start':day,'end':day+timedelta(days=6),'facts':facts,'record':record})
            idx+=1;day+=timedelta(weeks=1)
    return render(request,'studio/weekly_review.html',{'form':form,'rows':rows,'saved':saved})

# Deferred rendering also allows the four main pages to compose these sections.
from django.template.response import TemplateResponse as render
