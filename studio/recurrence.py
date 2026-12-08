"""Weekly schedules materialize separate sessions; historical rows are never rewritten."""
from datetime import timedelta
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from .models import Session, SessionSeries


def occurrence_dates(start, end, weekdays):
    return [start + timedelta(days=i) for i in range((end-start).days+1)
            if (start + timedelta(days=i)).weekday() in weekdays]


def _populate(series, start, end):
    count = 0
    for day in occurrence_dates(start, end, series.weekdays):
        _, created = Session.objects.get_or_create(series=series, day=day, defaults={
            'title': series.title, 'discipline': series.discipline,
            'capacity': series.capacity, 'status': Session.Status.SCHEDULED,
            'start_time': series.start_time, 'duration_minutes': series.duration_minutes})
        count += created
    return count


@transaction.atomic
def create_series(data):
    fields = {key: data[key] for key in ('title','discipline','start_date','end_date','start_time','duration_minutes','capacity')}
    fields['weekdays'] = sorted(set(int(x) for x in data['weekdays']))
    existing = SessionSeries.objects.filter(request_key=data['request_key']).first()
    if existing:
        # A browser retry is safe even after the period was extended.
        same = all(getattr(existing,k) == v for k,v in fields.items() if k != 'end_date')
        if not same or fields['end_date'] > existing.end_date:
            raise ValidationError('Ця форма вже використана з іншими параметрами. Відкрийте нову форму.')
        return existing, 0
    dates = occurrence_dates(fields['start_date'],fields['end_date'],fields['weekdays'])
    if not dates or dates[0] < timezone.localdate() or (fields['end_date']-fields['start_date']).days > 365:
        raise ValidationError('Перевірте період та дні нового розкладу.')
    series = SessionSeries(request_key=data['request_key'], **fields)
    series.full_clean()
    series.save()
    return series, _populate(series,series.start_date,series.end_date)


@transaction.atomic
def extend_series(pk, end):
    series = SessionSeries.objects.select_for_update().get(pk=pk)
    if end <= series.end_date:
        return series, 0
    if (end - series.end_date).days > 365:
        raise ValidationError('За один раз можна продовжити серію не більше ніж на 365 днів.')
    start = max(series.end_date + timedelta(days=1), timezone.localdate())
    count = _populate(series,start,end)
    series.end_date = end
    series.save(update_fields=['end_date'])
    return series,count
