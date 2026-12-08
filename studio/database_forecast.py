"""Forecast only reviewed complete weekly observations; never invent zero activity."""
import csv,io
from datetime import timedelta
from django.contrib.auth import get_user_model
from django.utils import timezone
from .models import WeeklyObservation,Booking,Session,Observation
from weekly_data import score_csv

def last_complete_sunday(cutoff):
    # The current day is not treated as completed observation time.
    cutoff=min(cutoff,timezone.localdate()-timedelta(days=1))
    return cutoff-timedelta(days=(cutoff.weekday()+1)%7)

def observation_start(user):
    entry=Observation.objects.filter(participant=user).first()
    if entry:return entry.start
    first=Booking.objects.filter(participant=user).order_by('session__day').values_list('session__day',flat=True).first()
    joined=timezone.localtime(user.date_joined).date()
    return min(joined,first) if first else joined

def week_facts(user,start):
    end=start+timedelta(days=6)
    held=Session.objects.filter(status='held',day__range=(start,end))
    bookings=Booking.objects.filter(participant=user,status='confirmed',session__in=held)
    return {'active':bookings.filter(attendance='attended').exists(),'unknown':bookings.filter(attendance='unknown').exists(),'classes':held.count(),'partial':start<observation_start(user)}

def score_database(artifact,cutoff,participant=None):
    last=last_complete_sunday(cutoff)
    users=get_user_model().objects.filter(is_staff=False,is_active=True).order_by('username')
    if participant:users=users.filter(pk=participant)
    output=[]
    for user in users:
        records=list(WeeklyObservation.objects.filter(participant=user,week_start__lte=last-timedelta(days=6)).order_by('week_start'))
        common={'user_id':user.username,'model_trained_on':artifact['trained_on'],'data_kind':'documented','observed_weeks':0,'history_end':last.isoformat(),'participant_pk':user.pk}
        if not records:
            output.append({**common,'status':'review_data','reason':'Тижневу історію ще не перевірено. Відкрийте перевірку спостережень.'});continue
        start=records[0].week_start
        n=(last-timedelta(days=6)-start).days//7+1
        if n>104:
            output.append({**common,'status':'review_data','reason':'Історія перевищує 104 тижні. Потрібна окрема перевірка сумісності моделі.'});continue
        bydate={r.week_start:r for r in records};stream=io.StringIO();writer=csv.writer(stream)
        writer.writerow(['user_id','week','active','available','known','data_kind'])
        for idx in range(n):
            day=start+timedelta(weeks=idx);record=bydate.get(day);facts=week_facts(user,day)
            available=bool(record and record.available and facts['classes'] and not facts['partial'])
            known=bool(record and record.known and not facts['unknown'] and not facts['partial'])
            writer.writerow([user.username,idx+1,int(facts['active']),int(available),int(known),record.data_kind if record else 'documented'])
        stream.seek(0);row=score_csv(stream,artifact)[0]
        row.update(history_start=start.isoformat(),history_end=last.isoformat(),participant_pk=user.pk)
        if row['status']=='review_data':row['reason']='Є неперевірені, недоступні чи неповні тижні або різне походження даних. Нулі не підставляються. Перевірте історію.'
        output.append(row)
    return output,last
