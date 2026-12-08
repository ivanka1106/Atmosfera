"""Separate, explicit synthetic boundary cases; never inserted in the user database."""
from datetime import timedelta


def boundary_rows(cutoff):
    rows=[]
    for uid, offsets in [('case_gap10_drop50',[24,20,10]),
                         ('case_gap17_single',[17]),
                         ('case_drop25',[26,24,22,20,12,6,1])]:
        for i,offset in enumerate(offsets):
            rows.append(dict(user_id=uid,session_id=f'{uid}_{i}',
                session_date=(cutoff-timedelta(days=offset)).isoformat(),
                observation_start=(cutoff-timedelta(days=60)).isoformat(),
                capacity='10',session_status='held',booking_status='confirmed',
                attendance_status='attended',feedback_status='unknown',data_kind='demo'))
    return rows
