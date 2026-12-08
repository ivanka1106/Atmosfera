"""Descriptive attendance analysis; deterministic rules, no learned predictions."""
from collections import Counter, defaultdict
from datetime import timedelta
from engagement import analyze_engagement


def percent(n, d):
    return round(100 * n / d, 2) if d else None


def summarize(sessions, bookings):
    """Sessions are authoritative for capacity, including zero-booking classes."""
    held = [s for s in sessions if s['status'] == 'held']
    ids = {s['id'] for s in held}
    active = [b for b in bookings if b['session_id'] in ids and b['status'] == 'confirmed']
    counts = Counter(b['attendance'] for b in active)
    attended, absent, unknown = (counts[x] for x in ('attended', 'absent', 'unknown'))
    capacity = sum(s['capacity'] for s in held)
    return dict(held=len(held), capacity=capacity, attended=attended, absent=absent,
                unknown=unknown, confirmed=len(active),
                occupancy=percent(attended, capacity),
                attendance_rate=percent(attended, attended + absent),
                no_show_rate=percent(absent, attended + absent),
                completeness=percent(attended + absent, len(active)),
                cancelled_sessions=sum(s['status'] == 'cancelled' for s in sessions),
                cancelled_bookings=sum(b['status'] == 'cancelled' for b in bookings if b['session_id'] in ids))


def operational_report(sessions, bookings, cutoff):
    start = cutoff - timedelta(days=27)
    ss = [s for s in sessions if start <= s['day'] <= cutoff]
    ids = {s['id'] for s in ss}
    bb = [b for b in bookings if b['session_id'] in ids]
    by_discipline = []
    for label in sorted({s['discipline'] for s in ss}):
        subset = [s for s in ss if s['discipline'] == label]
        selected = {s['id'] for s in subset}
        by_discipline.append(dict(label=label, **summarize(subset, [b for b in bb if b['session_id'] in selected])))
    weeks = []
    for i in range(4):
        left = start + timedelta(days=i*7)
        right = left + timedelta(days=6)
        subset = [s for s in ss if left <= s['day'] <= right]
        selected = {s['id'] for s in subset}
        weeks.append(dict(label=f'{left:%d.%m} - {right:%d.%m}', **summarize(subset, [b for b in bb if b['session_id'] in selected])))
    classes=[]
    for s in ss:
        if s['status']=='held':
            classes.append(dict(title=s['title'], day=s['day'], discipline=s['discipline'],
                                **summarize([s],[b for b in bb if b['session_id']==s['id']])))
    return dict(start=start, cutoff=cutoff, overall=summarize(ss,bb), disciplines=by_discipline, weeks=weeks, classes=classes)


def sensitivity(rows, cutoff):
    if not rows:
        return []
    baseline={p['user_id']:p['segment'] for p in analyze_engagement(rows, cutoff)['profiles']}
    output=[]
    for gap in (7,14,21):
        for decline in (.25,.5,.75):
            result=analyze_engagement(rows, cutoff, gap=gap, decline=decline)
            profiles=result['profiles']
            eligible=[p for p in profiles if p['comparable28']]
            alerts=sum(p['segment']=='attention' for p in eligible)
            output.append(dict(gap=gap, decline=int(decline*100), eligible=len(eligible),
                               attention=alerts, share=percent(alerts,len(eligible)),
                               changed=sum(p['segment']!=baseline[p['user_id']] for p in profiles)))
    return output


ACTIONS={
    'attention':'Перевірити розклад, заплановані перерви та облік; за потреби запропонувати учаснику зручний формат. Причина спаду потребує уточнення.',
    'short_history':'Накопичувати історію; не робити висновок про спад або відтік.',
    'review_data':'Уточнити невідомі статуси відвідувань перед інтерпретацією.',
    'stable':'Продовжувати спостереження. Відсутність сигналу не гарантує утримання.',
    'no_visits':'Перевірити повноту обліку та наявність першого фактичного відвідування.',
}


def explain(profile):
    reasons={
        'attention': f"Перерва {profile['recency_days']} днів; візити: {profile['previous14']} у попередні 14 днів і {profile['recent14']} в останні 14.",
        'short_history':'Історія спостереження коротша за 28 днів.',
        'review_data':'У 28-денному вікні є невідомі статуси.',
        'stable':'Поточні пороги перерви та спаду не спрацювали.',
        'no_visits':'Підтверджених відвідувань немає.',
    }
    return dict(profile, explanation=reasons[profile['segment']], action=ACTIONS[profile['segment']])
