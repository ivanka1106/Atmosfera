"""Explicit engagement features and reproducible offline export, Python 3.10+."""
import argparse
import csv
import html
import json
from datetime import date, timedelta
from pathlib import Path

from analytics import analyze, load, ratio

LABELS = {
    'stable': 'Без сигналу за поточними правилами',
    'attention': 'Потребує уваги',
    'review_data': 'Перевірити дані',
    'short_history': 'Коротка історія',
    'no_visits': 'Немає підтверджених візитів',
}


def analyze_engagement(rows, cutoff, gap=14, decline=0.5):
    if not isinstance(gap, int) or isinstance(gap, bool) or gap < 1:
        raise ValueError('gap must be a positive integer')
    if not 0 < decline <= 1:
        raise ValueError('decline must be in (0,1]')
    base = analyze(rows, cutoff, gap, decline)
    first_day = cutoff - timedelta(days=27)
    profiles = []
    for base_profile in base['profiles']:
        uid = base_profile['user_id']
        records = [r for r in rows if r['user_id'] == uid]
        observed_start = date.fromisoformat(records[0]['observation_start'])
        window = [r for r in records
                  if first_day <= date.fromisoformat(r['session_date']) <= cutoff
                  and r['session_status'] == 'held'
                  and r['booking_status'] == 'confirmed']
        visits = [r for r in window if r['attendance_status'] == 'attended']
        absent = sum(r['attendance_status'] == 'absent' for r in window)
        unknown = sum(r['attendance_status'] == 'unknown' for r in window)
        history_complete = observed_start <= first_day
        comparable = history_complete and unknown == 0
        previous = base_profile['previous14']
        recent = base_profile['recent14']
        active_weeks = len({(date.fromisoformat(r['session_date']) - first_day).days // 7
                            for r in visits}) if comparable else None
        change = round(100 * (recent - previous) / previous, 6) if comparable and previous else None
        p = dict(base_profile)
        p.update(
            segment_label=LABELS[p['segment']],
            observation_start=observed_start.isoformat(),
            observed_days=(cutoff - observed_start).days + 1,
            full28=history_complete,
            attendance_unknown28=unknown,
            comparable28=comparable,
            visits28=len(visits),
            active_weeks4=active_weeks,
            frequency_change_pct=change,
            attended28=len(visits),
            absent28=absent,
            known_bookings28=len(visits) + absent,
            attendance_rate28=ratio(len(visits), len(visits) + absent),
            feedback_yes28=sum(r['feedback_status'] == 'yes' for r in visits),
            feedback_unknown28=sum(r['feedback_status'] == 'unknown' for r in visits),
            feedback_rate28=ratio(sum(r['feedback_status'] == 'yes' for r in visits), len(visits)),
        )
        profiles.append(p)
    return {
        'version': '0.2',
        'cutoff': cutoff.isoformat(),
        'window28': [first_day.isoformat(), cutoff.isoformat()],
        'previous14': [first_day.isoformat(), (cutoff - timedelta(days=14)).isoformat()],
        'recent14': [(cutoff - timedelta(days=13)).isoformat(), cutoff.isoformat()],
        'data_kind': base['data_kind'],
        'parameters': {'gap_days': gap, 'decline_fraction': decline},
        'profiles': profiles,
        'segments': base['segments'],
        'summary': {
            'users': len(profiles),
            'full28_users': sum(p['full28'] for p in profiles),
            'comparable28_users': sum(p['comparable28'] for p in profiles),
            'active_all_four_weeks_users': sum(p['active_weeks4'] == 4 for p in profiles),
        },
        'baseline': base,
        'limitations': base['limitations'] + [
            'visits28 counts confirmed visits; with unknown or short history it is partial.',
            'active_weeks4 and frequency_change_pct are null for incomplete histories or unknown attendance.',
            'Feedback measures trainer service, not participant engagement itself.',
            'Calendar availability, holidays and planned pauses require trainer review.',
        ],
    }


def export(result, destination):
    destination = Path(destination)
    destination.mkdir(parents=True, exist_ok=True)
    (destination / 'engagement.json').write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    with (destination / 'engagement_profiles.csv').open('w', encoding='utf-8-sig', newline='') as file:
        writer = csv.DictWriter(file, fieldnames=list(result['profiles'][0]))
        writer.writeheader()
        writer.writerows(result['profiles'])
    fields = ['user_id', 'visits28', 'previous14', 'recent14', 'recency_days',
              'active_weeks4', 'frequency_change_pct', 'segment_label']
    names = ['Учасник', 'Візити 28 днів', 'Попередні 14', 'Останні 14',
             'Днів без візиту', 'Активні тижні з 4', 'Зміна частоти %', 'Статус']
    def display(value):
        return 'N/A' if value is None else html.escape(str(value))
    head = ''.join('<th>' + name + '</th>' for name in names)
    body = ''.join('<tr>' + ''.join('<td>' + display(p[k]) + '</td>' for k in fields) + '</tr>'
                   for p in result['profiles'])
    kind = ('Усі вхідні дані штучні. Це технічна перевірка алгоритму.'
            if result['data_kind'] == 'demo' else 'Спостережні дані не доводять причинного ефекту.')
    page = '''<!doctype html><html lang="uk"><meta charset="utf-8">
<title>Atmosfera аналітика v0.2</title><style>
body{font:16px system-ui;max-width:1280px;margin:32px auto;padding:0 20px;color:#172b29}
table{border-collapse:collapse;width:100%}th,td{border:1px solid #ccd8d5;padding:9px;text-align:left}
th{background:#eaf3ef}p{line-height:1.5}</style><h1>Atmosfera Yoga Online</h1>'''
    page += f'<p>Аналітичний модуль v0.2 · зріз {result["cutoff"]}</p><p>{kind}</p>'
    page += '<p>Залученість описується частотою, давністю й регулярністю фактичних відвідувань. '
    page += 'Сигнали є евристиками, а не прогнозом імовірності відтоку.</p>'
    page += '<table><tr>' + head + '</tr>' + body + '</table>'
    page += '<p>N/A: недостатній період обліку, невідомі статуси або нульова база порівняння. '
    page += 'Візити за неповної історії — лише підтверджена кількість, а не повна оцінка активності. '
    page += '«Без сигналу» не означає гарантованого утримання.</p></html>'
    (destination / 'engagement.html').write_text(page, encoding='utf-8')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('csv')
    parser.add_argument('--cutoff', required=True)
    parser.add_argument('--output-dir', default='output')
    parser.add_argument('--gap', type=int, default=14)
    parser.add_argument('--decline', type=float, default=0.5)
    args = parser.parse_args()
    try:
        result = analyze_engagement(load(args.csv), date.fromisoformat(args.cutoff), args.gap, args.decline)
        export(result, args.output_dir)
    except (ValueError, KeyError) as error:
        parser.exit(2, f'Data error: {error}\n')
    print(json.dumps(result['summary'], ensure_ascii=False, indent=2))
    print('Files created:', str(Path(args.output_dir).resolve()))


if __name__ == '__main__':
    main()
