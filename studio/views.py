from . import policies
from django.utils.translation import gettext as site_gettext
from datetime import date
from django.contrib import messages
from .client_notifications import booking_notice

from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth.decorators import login_required
from django.contrib.auth import login
from django.views.decorators.http import require_http_methods
from .forms import ParticipantRegistrationForm
from django.db import transaction
from django.db.models import Count, Min, Q
from django.http import HttpResponseBadRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from engagement import analyze_engagement
from .models import BookingCancellation, Booking, Observation, Session, SessionSeries


def schedule(request):
    sessions = Session.objects.filter(status=Session.Status.SCHEDULED, day__gte=timezone.localdate()).annotate(
        reserved=Count('bookings', filter=Q(bookings__status=Booking.Status.CONFIRMED)))
    approved_policy_active = policies.active()
    for item in sessions:
        item.booking_open = policies.booking_open(item) if approved_policy_active else True
        item.booking_deadline = policies.booking_deadline(item) if approved_policy_active else None
        item.cancellation_deadline = policies.cancellation_deadline(item) if approved_policy_active else None
        item.late_window = policies.cancellation_kind(item)=='late' if approved_policy_active else False
    mine = set(Booking.objects.filter(participant=request.user, status=Booking.Status.CONFIRMED)
               .values_list('session_id', flat=True)) if request.user.is_authenticated else set()
    return render(request, 'studio/schedule.html', {'sessions': sessions, 'mine': mine, 'policy_version':policies.policy()['version'] if approved_policy_active else '', 'pricing':__import__('studio.pricing',fromlist=['price_list']).price_list()})


@login_required
@require_POST
@transaction.atomic
def change_booking(request, pk, action):
    if request.user.is_staff: return HttpResponse('Для запису використовуйте окремий клієнтський обліковий запис.',status=403)
    session = get_object_or_404(Session, pk=pk, status=Session.Status.SCHEDULED)
    booking = Booking.objects.filter(session=session, participant=request.user).first()
    active = booking and booking.status == Booking.Status.CONFIRMED
    if action == 'book':
        if session.day < timezone.localdate():
            return HttpResponse('Запис на минулу дату недоступний.', status=409)
        if policies.active() and not policies.booking_open(session):
            return HttpResponse(site_gettext('Самостійний запис закрито або час ще не заданий. Зверніться до студії.'), status=409)
        if active:
            return HttpResponse('Ви вже записані.', status=409)
        if policies.active() and (request.POST.get('policy_ack')!='1' or request.POST.get('policy_version')!=policies.policy()['version']):
            return HttpResponseBadRequest(site_gettext('Підтвердіть чинні правила перед записом. Оновіть сторінку розкладу.'))
        if session.bookings.filter(status=Booking.Status.CONFIRMED).count() >= session.capacity:
            return HttpResponse('Вільних місць немає.', status=409)
        booking, _ = Booking.objects.update_or_create(session=session, participant=request.user,
            defaults={'status': Booking.Status.CONFIRMED, 'attendance': Booking.Attendance.UNKNOWN})
        booking.booked_at = timezone.now()
        booking.cancelled_at = None
        booking.cancellation_kind = ''
        booking.cancellation_review = ''
        booking.policy_version = policies.policy()['version'] if policies.active() else ''
        booking.save(update_fields=['booked_at','cancelled_at','cancellation_kind','cancellation_review','policy_version'])
        notice = booking_notice(booking, 'booked')
        messages.success(request, notice.title + '. ' + notice.body, extra_tags=f'recipient-{request.user.pk}')
    elif action == 'cancel' and active:
        booking.status = Booking.Status.CANCELLED
        booking.cancelled_at = timezone.now()
        booking.cancellation_kind = policies.cancellation_kind(session) if booking.policy_version == policies.policy()['version'] else 'legacy'
        booking.cancellation_review = 'pending' if booking.cancellation_kind == 'late' else ''
        booking.save(update_fields=['status','cancelled_at','cancellation_kind','cancellation_review'])
        BookingCancellation.objects.create(booking=booking,occurred_at=booking.cancelled_at,policy_version=booking.policy_version,kind=booking.cancellation_kind,review=booking.cancellation_review)
        notice = booking_notice(booking, 'cancelled')
        messages.success(request, notice.title + '. ' + notice.body, extra_tags=f'recipient-{request.user.pk}')
    else:
        return HttpResponseBadRequest('Немає підтвердженого бронювання або невідома дія.')
    return redirect('schedule')


@staff_member_required
@require_POST
@transaction.atomic
def change_session(request, pk, action):
    session = get_object_or_404(Session, pk=pk, status=Session.Status.SCHEDULED)
    if action == 'hold' and session.day <= timezone.localdate():
        session.status = Session.Status.HELD
    elif action == 'cancel':
        session.status = Session.Status.CANCELLED
    else:
        return HttpResponseBadRequest('Позначити проведеним можна заняття за сьогодні або минулу дату.')
    session.save(update_fields=['status'])
    if session.status == Session.Status.CANCELLED:
        for booking in session.bookings.filter(status=Booking.Status.CONFIRMED).select_related('participant','session'):
            booking_notice(booking, 'session_cancelled')
    return redirect('dashboard')


@staff_member_required
@require_POST
@transaction.atomic
def attendance(request, pk):
    booking = get_object_or_404(Booking, pk=pk, status=Booking.Status.CONFIRMED,
                                session__status=Session.Status.HELD)
    value = request.POST.get('attendance')
    if value not in Booking.Attendance.values:
        return HttpResponseBadRequest('Невідомий статус.')
    booking.attendance = value
    if value != Booking.Attendance.ATTENDED:
        booking.feedback_status = 'unknown'
    booking.save(update_fields=['attendance', 'feedback_status'])
    return redirect('dashboard')


@staff_member_required
def dashboard(request):
    try:
        cutoff = date.fromisoformat(request.GET['cutoff']) if 'cutoff' in request.GET else timezone.localdate()
    except ValueError:
        return HttpResponseBadRequest('Вкажіть дату у форматі РРРР-ММ-ДД.')
    held = list(Session.objects.filter(day__lte=cutoff, status=Session.Status.HELD))
    bookings = list(Booking.objects.filter(session__in=held).select_related('session', 'participant'))
    first = dict(Booking.objects.values('participant_id').annotate(first=Min('session__day'))
                 .values_list('participant_id', 'first'))
    starts = dict(Observation.objects.values_list('participant_id', 'start'))
    rows = [dict(user_id=b.participant.username, session_id=str(b.session_id),
                 session_date=b.session.day.isoformat(),
                 observation_start=min(starts.get(b.participant_id, first[b.participant_id]),
                                       first[b.participant_id]).isoformat(),
                 capacity=str(b.session.capacity), session_status='held',
                 booking_status=b.status, attendance_status=b.attendance,
                 feedback_status=b.feedback_status, data_kind='demo') for b in bookings]
    result = analyze_engagement(rows, cutoff) if rows else None
    metrics = result['baseline']['metrics'] if result else {}
    capacity = sum(s.capacity for s in held)
    visits = metrics.get('attended', 0)
    return render(request, 'studio/dashboard.html', {
        'cutoff': cutoff, 'held_count': len(held), 'capacity': capacity,
        'visits': visits, 'unknown': metrics.get('unknown', 0),
        'occupancy': f'{100*visits/capacity:.2f}%' if capacity else '—',
        'profiles': result['profiles'] if result else [],
        'scheduled': Session.objects.filter(status=Session.Status.SCHEDULED),
        'bookings': [b for b in bookings if b.status == Booking.Status.CONFIRMED],
        'statuses': Booking.Attendance.choices,
        'late_cancellations': BookingCancellation.objects.filter(kind='late').select_related('booking__session','booking__participant').order_by('-occurred_at'), 'series_list': SessionSeries.objects.order_by('-pk'),
    })


@require_http_methods(["GET", "POST"])
def register(request):
    if request.user.is_authenticated:
        return redirect('schedule')
    form = ParticipantRegistrationForm(request.POST if request.method == 'POST' else None)
    if request.method == 'POST' and form.is_valid():
        user = form.save()
        login(request, user)
        return redirect('schedule')
    return render(request, 'studio/register.html', {'form': form})

# Deferred rendering also allows the four main pages to compose these sections.
from django.template.response import TemplateResponse as render
