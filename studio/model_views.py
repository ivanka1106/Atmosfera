"""Staff-only model scoring: reviewed database history, demo or optional CSV import."""
import csv,io,json
from datetime import date
from pathlib import Path
from django.conf import settings
from django.contrib.admin.views.decorators import staff_member_required
from django.core.paginator import Paginator
from django.http import HttpResponse,HttpResponseNotAllowed
from django.shortcuts import render
from django.utils import timezone
from weekly_data import score_csv
from .database_forecast import score_database

@staff_member_required
def model_forecast(request):
    if request.method not in ('GET','POST'):return HttpResponseNotAllowed(['GET','POST'])
    artifact=json.loads((Path(settings.BASE_DIR)/'model_artifacts/bgbb_parameters.json').read_text(encoding='utf-8'))
    source=request.POST.get('source','csv' if request.FILES.get('weekly_csv') else 'database') if request.method=='POST' else 'database'
    results=None;error=None;history_end=None
    values=request.POST if request.method=='POST' else request.GET
    try:
        cutoff=date.fromisoformat(values.get('cutoff') or timezone.localdate().isoformat())
        if cutoff>timezone.localdate():raise ValueError('Для прогнозу оберіть сьогоднішню або минулу дату.')
        participant=values.get('participant','').strip()
        if participant and (not participant.isdigit()):raise ValueError('Некоректний ідентифікатор учасника.')
        if source=='database':results,history_end=score_database(artifact,cutoff,participant or None)
        elif source=='demo':
            with (Path(settings.BASE_DIR)/'model_artifacts/synthetic_weekly_history.csv').open(encoding='utf-8-sig',newline='') as f:results=score_csv(f,artifact)
        elif source=='csv':
            upload=request.FILES.get('weekly_csv')
            if not upload:raise ValueError('Оберіть CSV із тижневою історією.')
            if upload.size>2*1024*1024:raise ValueError('Максимальний розмір CSV - 2 МБ.')
            results=score_csv(io.StringIO(upload.read().decode('utf-8-sig'),newline=''),artifact)
        else:raise ValueError('Невідоме джерело прогнозу.')
    except (UnicodeDecodeError,ValueError,csv.Error) as exc:
        error=str(exc);cutoff=timezone.localdate();participant=''
    if results is not None and request.method=='POST' and request.POST.get('output')=='json':
        response=HttpResponse(json.dumps(dict(model='BG/BB',implementation=artifact.get('implementation'),library_version=artifact.get('library_version'),trained_on=artifact['trained_on'],source=source,cutoff=cutoff.isoformat(),history_end=history_end.isoformat() if history_end else None,profiles=results),ensure_ascii=False,indent=2),content_type='application/json; charset=utf-8')
        response['Content-Disposition']='attachment; filename="bgbb_predictions.json"';return response
    query=request.GET.get('q','').strip()[:150]
    display=[]
    for result in results or []:
        if query and query.casefold() not in result['user_id'].casefold():continue
        row=dict(result)
        if row['status']=='scored':row.update(p_any_percent=100*row['p_any_next_horizon'],p_week_percent=[100*p for p in row['p_active_week']])
        display.append(row)
    page=Paginator(display,25).get_page(request.GET.get('page'))
    return render(request,'studio/model_forecast.html',dict(results=page if source=='database' else display,page=page,total=len(display),submitted=results is not None,error=error,source=source,cutoff=cutoff,participant=participant,query=query,history_end=history_end),status=400 if error else 200)

@staff_member_required
def model_sample(request):
    path=Path(settings.BASE_DIR)/'model_artifacts/synthetic_weekly_history.csv'
    response=HttpResponse(path.read_bytes(),content_type='text/csv; charset=utf-8')
    response['Content-Disposition']='attachment; filename="synthetic_weekly_history.csv"';return response

# Deferred rendering also allows the four main pages to compose these sections.
from django.template.response import TemplateResponse as render
