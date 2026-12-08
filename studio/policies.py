"""Approved studio policy. Operational clock uses Europe/Kyiv, independent of UI language."""
import json
from pathlib import Path
from functools import lru_cache
from datetime import datetime,timedelta,time
from zoneinfo import ZoneInfo
from django.utils import timezone

@lru_cache(maxsize=1)
def policy():
    return json.loads((Path(__file__).parent/'data/studio_policy.json').read_text(encoding='utf-8'))

def active():
    from .models import PolicyRevision
    return PolicyRevision.objects.filter(version=policy()['version']).exists()

def policy_now():
    return timezone.now().astimezone(ZoneInfo(policy()['timezone']))

def class_start(session):
    if session.start_time is None:return None
    return datetime.combine(session.day,session.start_time,ZoneInfo(policy()['timezone']))

def booking_deadline(session):
    start=class_start(session)
    return start-timedelta(minutes=policy()['booking_closes_minutes']) if start else None

def booking_open(session,now=None):
    deadline=booking_deadline(session)
    return bool(deadline and (now or policy_now())<=deadline)

def cancellation_deadline(session):
    return datetime.combine(session.day-timedelta(days=1),time(policy()['cancel_previous_day_hour']),ZoneInfo(policy()['timezone']))

def cancellation_kind(session,now=None):
    return 'early' if (now or policy_now())<=cancellation_deadline(session) else 'late'

def source_metadata(article):
    from hashlib import sha256
    for row in policy()['articles']:
        if row['slug']==article.slug and any(sha256(row[lang]['body'].encode()).digest()==sha256(article.body.encode()).digest() for lang in ('uk','en')):
            return {'policy_version':policy()['version'],'effective_date':policy()['version']}
    return {'policy_version':policy()['version'] if article.slug=='prices' else 'custom','effective_date':policy()['version'] if article.slug=='prices' else ''}
