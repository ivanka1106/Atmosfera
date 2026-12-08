from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.core.exceptions import ValidationError
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods, require_POST
from .forms import SessionSeriesForm, ExtendSeriesForm
from .models import SessionSeries
from .recurrence import create_series, extend_series, occurrence_dates


@staff_member_required
@require_http_methods(['GET','POST'])
def series_create(request):
    form = SessionSeriesForm(request.POST if request.method == 'POST' else None)
    preview = None
    if request.method == 'POST' and form.is_valid():
        data = form.cleaned_data
        if request.POST.get('action') == 'preview':
            preview = occurrence_dates(data['start_date'],data['end_date'],[int(x) for x in data['weekdays']])
        elif request.POST.get('action') == 'create':
            try:
                series,count = create_series(data)
            except ValidationError as error:
                form.add_error(None,error)
            else:
                messages.success(request,f'Серію збережено. Створено занять: {count}.')
                return redirect('series_detail',pk=series.pk)
        else:
            form.add_error(None,'Оберіть перегляд або створення серії.')
    return render(request,'studio/series_form.html',{'form':form,'preview':preview})


@staff_member_required
@require_http_methods(['GET'])
def series_detail(request, pk):
    series = get_object_or_404(SessionSeries,pk=pk)
    return render(request,'studio/series_detail.html',{'series':series,'sessions':series.sessions.order_by('day'),'form':ExtendSeriesForm(initial={'end_date':series.end_date})})


@staff_member_required
@require_POST
def series_extend(request, pk):
    series = get_object_or_404(SessionSeries,pk=pk)
    form = ExtendSeriesForm(request.POST)
    if form.is_valid():
        try:
            series,count = extend_series(pk,form.cleaned_data['end_date'])
        except ValidationError as error:
            form.add_error(None,error)
        else:
            messages.success(request,f'Розклад збережено до {series.end_date:%d.%m.%Y}. Додано занять: {count}.')
            return redirect('series_detail',pk=pk)
    return render(request,'studio/series_detail.html',{'series':series,'sessions':series.sessions.order_by('day'),'form':form})

from django.template.response import TemplateResponse as render
