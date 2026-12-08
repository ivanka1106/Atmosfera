from datetime import date
from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import transaction

from analytics import load, validate
from studio.models import Booking, Observation, Session


class Command(BaseCommand):
    help = 'Додати синтетичну історію та приклади розкладу.'

    @transaction.atomic
    def handle(self, *args, **options):
        rows = load(Path(__file__).resolve().parents[3] / 'demo_attendance.csv')
        validate(rows, date(2026, 10, 24))
        users, sessions = {}, {}
        for r in rows:
            uid, sid = r['user_id'], r['session_id']
            if uid not in users:
                user, created = get_user_model().objects.get_or_create(username=f'demo_{uid}')
                if created:
                    user.set_unusable_password()
                    user.save(update_fields=['password'])
                Observation.objects.get_or_create(participant=user, defaults={'start': r['observation_start']})
                users[uid] = user
            if sid not in sessions:
                sessions[sid], _ = Session.objects.get_or_create(demo_key=f'csv:{sid}', defaults={
                    'title': f'Практика йоги {sid}', 'discipline': 'Йога',
                    'day': r['session_date'], 'capacity': r['capacity'], 'status': r['session_status'],
                })
            Booking.objects.get_or_create(session=sessions[sid], participant=users[uid], defaults={
                'status': r['booking_status'], 'attendance': r['attendance_status'],
                'feedback_status': r['feedback_status'],
            })
        Session.objects.get_or_create(demo_key='empty', defaults={
            'title': 'Практика без бронювань', 'discipline': 'Йога',
            'day': '2026-10-24', 'capacity': 10, 'status': Session.Status.HELD,
        })
        for key, label, discipline in [('yoga','Ранкова практика','Йога'),('pilates','Основи пілатесу','Пілатес')]:
            Session.objects.get_or_create(demo_key=key, defaults={
                'title': label, 'discipline': discipline, 'day': '2026-10-24', 'capacity': 10,
            })
        self.stdout.write(self.style.SUCCESS(f'Демо: {len(users)} учасників, {len(rows)} записів історії.'))
