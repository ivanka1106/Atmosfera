from datetime import date
from django.contrib.admin.views.decorators import staff_member_required
from django.db.models import Min, Max
from django.http import HttpResponseBadRequest
from django.shortcuts import render
from django.utils import timezone
from engagement import analyze_engagement
from .models import Session, Booking, Observation
from .insights import operational_report, sensitivity, explain
from .synthetic_cases import boundary_rows


@staff_member_required
def insights(request):
    try:
        cutoff=date.fromisoformat(request.GET['cutoff']) if 'cutoff' in request.GET else timezone.localdate()
    except ValueError:
        return HttpResponseBadRequest('Вкажіть дату РРРР-ММ-ДД.')
    sessions=list(Session.objects.filter(day__lte=cutoff).values('id','title','discipline','day','capacity','status'))
    bookings=list(Booking.objects.filter(session__day__lte=cutoff).select_related('session','participant'))
    source=[dict(session_id=b.session_id,status=b.status,attendance=b.attendance) for b in bookings]
    first=dict(Booking.objects.filter(session__day__lte=cutoff).values('participant_id').annotate(first=Min('session__day')).values_list('participant_id','first'))
    starts=dict(Observation.objects.values_list('participant_id','start'))
    rows=[dict(user_id=b.participant.username,session_id=str(b.session_id),session_date=b.session.day.isoformat(),
               observation_start=min(starts.get(b.participant_id,first[b.participant_id]),first[b.participant_id]).isoformat(),
               capacity=str(b.session.capacity),session_status=b.session.status,booking_status=b.status,
               attendance_status=b.attendance,feedback_status=b.feedback_status,data_kind='demo')
          for b in bookings if b.session.status in ('held','cancelled')]
    result=analyze_engagement(rows,cutoff) if rows else None
    profiles=[explain(p) for p in result['profiles']] if result else []
    report=operational_report(sessions,source,cutoff)
    latest=Session.objects.filter(status='held',day__lte=timezone.localdate()).aggregate(day=Max('day'))['day']
    return render(request,'studio/insights.html',dict(report=report,cutoff=cutoff,profiles=profiles,latest_day=latest,
        sensitivity=sensitivity(rows,cutoff),boundary_sensitivity=sensitivity(boundary_rows(cutoff),cutoff),summary=result['summary'] if result else {},
        attention_count=sum(p['segment']=='attention' for p in profiles)))


@staff_member_required
def model_experiment(request):
    import json
    from pathlib import Path
    from django.conf import settings
    from django.utils.translation import get_language
    r=json.loads((Path(settings.BASE_DIR)/'model_artifacts/library_comparison.json').read_text(encoding='utf-8'))
    r['versions']['pymc_marketing']=r['versions']['pymc-marketing']
    english=get_language().startswith('en')
    rows=[dict(name='PyMC-Marketing MAP',values=r['pymc']['test']),dict(name='lifetimes MLE',values=r['lifetimes']['test'])]
    rows += [dict(name=name,values=values) for name,values in r['reference_test'].items()]
    context=dict(comparison=r,comparison_rows=rows)
    if english:
        context.update(title='BG/BB library comparison',description='Same 400 synthetic participants; the production forecast uses PyMC-Marketing.',design='Fit: weeks 1–20. Validation: 21–24. Test origins: 24 and 28; four-week horizon. 800 participant-origin forecasts and 3200 weekly outcomes.',conclusion='BG/BB has no confirmed MAE advantage over Recent-4. Library substitution preserves the substantive findings.',reliability='Five PyMC MAP runs completed with finite scores. Three of five lifetimes runs converged; two failed. MAP uses explicit HalfFlat priors. Original custom results are retained as historical references.',pause='In the pause subgroup, PyMC BG/BB MAE is 1.3061 and Brier 0.3404. Beta-Bernoulli remains better (MAE 0.8660; Brier 0.2381).',runtime='The forecast requires the installed library stack. The first call may compile PyTensor graphs; this is not an internet latency benchmark.',labels=dict(method='Method',total='Predicted / observed',reliability='Fit diagnostics',pause='Temporary pause',reproduce='Reproduction',forecast='Open forecast'))
    else:
        context.update(title='Порівняння готових реалізацій BG/BB',description='400 синтетичних учасників. Робочий прогноз використовує PyMC-Marketing.',design='Навчання: тижні 1-20. Валідація: 21-24. Точки тестового прогнозу: 24 і 28. Горизонт: чотири тижні. 800 прогнозів і 3200 тижневих результатів.',conclusion='перевагу BG/BB за MAE не доведено відносно Recent-4. Перехід на бібліотеку зберігає основні висновки.',reliability='П’ять запусків PyMC MAP завершилися зі скінченними оцінками. Три з п’яти запусків lifetimes збіглися; два завершилися помилкою. Для MAP явно задано апріорні HalfFlat. Рядок BG/BB та базові методи збережено як історичні результати.',pause='У підгрупі з паузою для PyMC BG/BB отримано MAE 1,3061 та Brier 0,3404. Beta-Bernoulli краща: MAE 0,8660 та Brier 0,2381.',runtime='Прогноз потребує встановлених бібліотек. Перший запит може компілювати графи PyTensor. Це не оцінка інтернет-затримки.',labels=dict(method='Метод',total='Прогноз / факт',reliability='Діагностика оцінювання',pause='Тимчасова пауза',reproduce='Відтворення',forecast='Відкрити прогноз'))
    return render(request,'studio/model_experiment.html',context)

# Deferred rendering also allows the four main pages to compose these sections.
from django.template.response import TemplateResponse as render
