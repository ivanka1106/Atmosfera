"""Repeat the control flow using an isolated temporary SQLite database."""
import os
import tempfile
from pathlib import Path

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'atmosfera.settings')
from django.conf import settings
temporary = tempfile.TemporaryDirectory(prefix='atmosfera-demo-')
settings.DATABASES['default']['NAME'] = str(Path(temporary.name) / 'verification.sqlite3')
import django
django.setup()
# This script deliberately reproduces the historical control date in an isolated database.
from unittest.mock import patch
from datetime import date as control_date
control_clock = patch('django.utils.timezone.localdate', return_value=control_date(2026,10,24))
control_clock.start()
from django.core.management import call_command
from django.contrib.auth import get_user_model
call_command('migrate', verbosity=0)
call_command('seed_demo')
call_command('publish_studio_content')
users = get_user_model().objects
users.create_user('demo_participant', password='LocalDemoParticipant_26')
users.create_superuser('demo_trainer', password='LocalDemoTrainer_26')
import argparse
parser=argparse.ArgumentParser()
parser.add_argument('--output',default='demo_evidence')
args=parser.parse_args()
evidence_dir = Path(args.output)
evidence_dir.mkdir(exist_ok=True)
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path
from statistics import median
from time import perf_counter
import json
import math

from django.contrib.auth import get_user_model
from django.db import connections
from django.test import Client
from django.test.utils import setup_test_environment
from django.urls import reverse
from studio.models import Booking, Session

setup_test_environment()
out = evidence_dir
cutoff = '2026-10-24'
trainer_url = reverse('dashboard') + '?cutoff=' + cutoff
session = Session.objects.get(title='Ранкова практика', status='scheduled')
from datetime import time,datetime
from zoneinfo import ZoneInfo
session.start_time=time(6);session.duration_minutes=60;session.save(update_fields=['start_time','duration_minutes'])
policy_clock=patch('studio.policies.policy_now',return_value=datetime(2026,10,23,20,0,tzinfo=ZoneInfo('Europe/Kyiv')))
policy_clock.start()
users = get_user_model().objects
participant = users.get(username='demo_participant')
trainer = users.get(username='demo_trainer')

visitor = Client(enforce_csrf_checks=True)
staff = Client(enforce_csrf_checks=True)

def post(client, url, fields):
    return client.post(url, fields, HTTP_X_CSRFTOKEN=client.cookies['csrftoken'].value)

def login(client, username, password):
    url = reverse('login')
    assert client.get(url).status_code == 200
    assert post(client, url, dict(username=username, password=password)).status_code == 302

def capture(label, response, expected):
    assert response.status_code == 200
    observed = tuple(response.context[k] for k in ('held_count','visits','capacity','occupancy','unknown'))
    assert observed == expected, observed
    assert f'{expected[1]} / {expected[2]}' in response.content.decode()
    assert expected[3] in response.content.decode()
    (out / f'{label}.html').write_bytes(response.content)
    return observed

login(visitor, participant.username, 'LocalDemoParticipant_26')
assert visitor.get(trainer_url).status_code == 302
assert visitor.get('/').status_code == 200
assert post(visitor, reverse('booking',args=[session.pk,'book']), {'policy_ack':'1','policy_version':'2026-11-28'}).status_code == 302
schedule = visitor.get(reverse('schedule'))
assert 'Заброньовано 1 з 10 місць.' in schedule.content.decode()
(out / '01-booking.html').write_bytes(schedule.content)
booking = Booking.objects.get(session=session, participant=participant)
assert booking.attendance == 'unknown'
login(staff, trainer.username, 'LocalDemoTrainer_26')
baseline = capture('00-baseline',staff.get(trainer_url),(28,147,280,'52.50%',1))
assert post(staff, reverse('session_action',args=[session.pk,'hold']), {}).status_code == 302
before = capture('02-before',staff.get(trainer_url),(29,147,290,'50.69%',2))
assert post(staff, reverse('attendance',args=[booking.pk]), {'attendance':'attended'}).status_code == 302
booking.refresh_from_db()
assert booking.attendance == 'attended'
result = staff.get(trainer_url)
after = capture('03-after',result,(29,148,290,'51.03%',1))
profile = next(p for p in result.context['profiles'] if p['user_id'] == participant.username)
assert profile['visits28'] == 1 and profile['segment'] == 'short_history'

def measure(client,path):
    t = perf_counter()
    response = client.get(path)
    elapsed = (perf_counter()-t)*1000
    assert response.status_code == 200
    return elapsed

stats = []
for label,path in [('Розклад',reverse('schedule')),('Панель тренера',trainer_url)]:
    for _ in range(5): measure(staff,path)
    values = sorted(measure(staff,path) for _ in range(40))
    stats.append(dict(label=label, n=len(values), median=round(median(values),2),
                      p95=round(values[math.ceil(len(values)*.95)-1],2)))
report=dict(baseline=baseline,before=before,after=after,profile_visits28=1,stats=stats)
(out/'verification.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps(report,ensure_ascii=False,indent=2))

connections.close_all()
temporary.cleanup()
print('Verification completed successfully.')
