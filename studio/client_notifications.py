from django.contrib import messages
from .models import Booking, ClientNotification


def booking_notice(booking, kind):
    session=booking.session
    when=f'{session.day:%d.%m.%Y}'
    if session.start_time:
        when+=f' о {session.start_time:%H:%M} за Києвом'
    titles={'booked':'Ваш запис підтверджено','cancelled':'Ваш запис скасовано','session_cancelled':'Тренер скасував заняття'}
    body=f'{session.title} · {when}.'
    if session.duration_minutes:
        body+=f' Тривалість: {session.duration_minutes} хв.'
    if kind=='session_cancelled':
        body+=' Відвідувати це заняття не потрібно. Оберіть іншу дату в розкладі.'
    if kind=='cancelled' and booking.cancellation_kind=='late':
        body+=' Пізнє скасування зафіксовано. Студія перевірить облік за правилами; автоматичного списання грошей немає.'
    elif kind=='cancelled' and booking.cancellation_kind=='early':
        body+=' Скасовано своєчасно. Заняття залишається в абонементі.'
    return ClientNotification.objects.create(recipient=booking.participant,booking=booking,kind=kind,title=titles[kind],body=body)
