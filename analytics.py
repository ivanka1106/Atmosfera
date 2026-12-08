"""Atmosfera analytical prototype v0.1. Python 3.10+, standard library only."""
import argparse
import csv
import json
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

FIELDS = ['user_id','session_id','session_date','observation_start','capacity','session_status','booking_status','attendance_status','feedback_status','data_kind']

def load(path):
    with open(path, encoding='utf-8-sig', newline='') as f:
        reader = csv.DictReader(f)
        if reader.fieldnames != FIELDS:
            raise ValueError('CSV columns must be: ' + ','.join(FIELDS))
        return list(reader)

def validate(rows, cutoff):
    seen, sessions, starts, kinds = set(), {}, {}, set()
    if not rows:
        raise ValueError('Empty dataset')
    for i, r in enumerate(rows, 2):
        if not r['user_id'].strip() or not r['session_id'].strip():
            raise ValueError(f'Row {i}: missing identifier')
        key = r['user_id'], r['session_id']
        if key in seen:
            raise ValueError(f'Row {i}: duplicate user/session')
        seen.add(key)
        day, start = date.fromisoformat(r['session_date']), date.fromisoformat(r['observation_start'])
        if not start <= day <= cutoff:
            raise ValueError(f'Row {i}: date outside observation window')
        cap = int(r['capacity'])
        if not 1 <= cap <= 10:
            raise ValueError(f'Row {i}: capacity outside 1..10')
        for field, allowed in [('session_status',{'held','cancelled'}),('booking_status',{'confirmed','cancelled'}),('attendance_status',{'attended','absent','unknown'}),('feedback_status',{'yes','no','unknown'}),('data_kind',{'demo','real'})]:
            if r[field] not in allowed:
                raise ValueError(f'Row {i}: invalid {field}')
        if (r['session_status']=='cancelled' or r['booking_status']=='cancelled') and r['attendance_status']!='unknown':
            raise ValueError(f'Row {i}: cancelled record must have unknown attendance')
        if r['feedback_status']=='yes' and r['attendance_status']!='attended':
            raise ValueError(f'Row {i}: feedback without attendance')
        signature=(day,cap,r['session_status'])
        if r['session_id'] in sessions and sessions[r['session_id']] != signature:
            raise ValueError(f'Row {i}: inconsistent session')
        sessions[r['session_id']]=signature
        if r['user_id'] in starts and starts[r['user_id']]!=start:
            raise ValueError(f'Row {i}: inconsistent observation_start')
        starts[r['user_id']]=start
        kinds.add(r['data_kind'])
    if len(kinds)!=1:
        raise ValueError('Do not mix real and demo data')
    for sid, (_, cap, _) in sessions.items():
        if sum(r['session_id']==sid and r['attendance_status']=='attended' for r in rows)>cap:
            raise ValueError('Attendance exceeds capacity')

def ratio(n,d):
    return round(n/d,6) if d else None

def analyze(rows, cutoff, gap=14, decline=0.5):
    validate(rows,cutoff)
    active=[r for r in rows if r['session_status']=='held' and r['booking_status']=='confirmed']
    attended=[r for r in active if r['attendance_status']=='attended']
    absent=[r for r in active if r['attendance_status']=='absent']
    sessions={r['session_id']:int(r['capacity']) for r in rows if r['session_status']=='held'}
    metrics={'rows':len(rows),'users':len({r['user_id'] for r in rows}), 'held_sessions':len(sessions),
             'attended':len(attended),'absent':len(absent),'unknown':sum(r['attendance_status']=='unknown' for r in active),
             'attendance_rate':ratio(len(attended),len(attended)+len(absent)),
             'unknown_rate':ratio(sum(r['attendance_status']=='unknown' for r in active),len(active)),
             'feedback_coverage':ratio(sum(r['feedback_status']=='yes' for r in attended),len(attended)),
             'feedback_unknown_rate':ratio(sum(r['feedback_status']=='unknown' for r in attended),len(attended)),
             'occupancy_observed_sessions':ratio(len(attended),sum(sessions.values()))}
    profiles=[]; cohorts={}; eligible7=return7=0
    for uid in sorted({r['user_id'] for r in rows}):
        ur=[r for r in rows if r['user_id']==uid]
        days=sorted(date.fromisoformat(r['session_date']) for r in attended if r['user_id']==uid)
        start=date.fromisoformat(ur[0]['observation_start'])
        # Each window has exactly 14 calendar days, including the cutoff date.
        recent=sum(cutoff-timedelta(days=13)<=x<=cutoff for x in days)
        previous=sum(cutoff-timedelta(days=27)<=x<=cutoff-timedelta(days=14) for x in days)
        recency=(cutoff-days[-1]).days if days else None
        eligible=start<=cutoff-timedelta(days=27)
        unknown=any(r['attendance_status']=='unknown' and r['session_status']=='held' and r['booking_status']=='confirmed' and date.fromisoformat(r['session_date'])>=cutoff-timedelta(days=27) for r in ur)
        if not eligible: segment='short_history'; reason='Less than 28 days observed'
        elif unknown: segment='review_data'; reason='Unknown attendance in comparison window'
        elif not days: segment='no_visits'; reason='No confirmed attendance'
        elif recency>=gap: segment='attention'; reason=f'No visit for {recency} days'
        elif previous>=2 and recent<=previous*(1-decline): segment='attention'; reason=f'Visits declined from {previous} to {recent}'
        else: segment='stable'; reason='No configured attention rule triggered'
        profiles.append({'user_id':uid,'previous14':previous,'recent14':recent,'recency_days':recency,'segment':segment,'reason':reason})
        if days:
            first=days[0]
            if first+timedelta(days=7)<=cutoff:
                eligible7+=1;return7+=any(first<x<=first+timedelta(days=7) for x in days)
            cohort=(first-timedelta(days=first.weekday())).isoformat()
            bucket=cohorts.setdefault(cohort, {'size':0,'week1_eligible':0,'week1_returned':0})
            bucket['size']+=1
            # Week 1 relative to the individual's first visit: days 7 through 13.
            if first+timedelta(days=13)<=cutoff:
                bucket['week1_eligible']+=1
                bucket['week1_returned']+=any(first+timedelta(days=7)<=x<=first+timedelta(days=13) for x in days)
    metrics.update(return7_eligible=eligible7,return7_returned=return7,return7_rate=ratio(return7,eligible7))
    for bucket in cohorts.values():bucket['week1_rate']=ratio(bucket['week1_returned'],bucket['week1_eligible'])
    return {'version':'0.1','cutoff':cutoff.isoformat(),'data_kind':rows[0]['data_kind'], 'metrics':metrics,'segments':dict(Counter(p['segment'] for p in profiles)), 'profiles':profiles,'cohorts':cohorts,
            'limitations':['Synthetic data demonstrate software correctness only.' if rows[0]['data_kind']=='demo' else 'Observational data do not prove causality.', 'Observation start must represent continuous and complete record coverage.', 'Occupancy covers only sessions present in the export; empty sessions require a separate session table.', 'Rules are configurable heuristics, not calibrated churn probabilities.']}

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('csv');parser.add_argument('--cutoff',required=True);parser.add_argument('--output',default='results.json')
    parser.add_argument('--gap',type=int,default=14);parser.add_argument('--decline',type=float,default=.5)
    args=parser.parse_args()
    if args.gap<1 or not 0<args.decline<=1:parser.error('gap must be positive; decline must be in (0,1]')
    try:result=analyze(load(args.csv),date.fromisoformat(args.cutoff),args.gap,args.decline)
    except (ValueError,KeyError) as e:parser.exit(2,f'Data error: {e}\n')
    Path(args.output).write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(result['metrics'],ensure_ascii=False,indent=2))

if __name__=='__main__':main()
