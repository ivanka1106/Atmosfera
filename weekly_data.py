"""Strict weekly CSV validation shared by web and CLI. Does not mutate the DB."""
import csv
from collections import defaultdict
from bgbb import summarize, predict_batch

COLUMNS = {'user_id', 'week', 'active', 'available', 'known', 'data_kind'}
KINDS = {'synthetic', 'reconstructed', 'documented'}

def score_csv(stream, artifact):
    reader = csv.DictReader(stream)
    if not reader.fieldnames or not COLUMNS.issubset(reader.fieldnames):
        raise ValueError('CSV повинен містити user_id, week, active, available, known, data_kind.')
    people = defaultdict(list)
    for count, row in enumerate(reader, 1):
        if count > 20000:
            raise ValueError('Ліміт - 20 000 рядків за один запуск.')
        uid = (row.get('user_id') or '').strip()
        if not uid or len(uid) > 150:
            raise ValueError(f'Рядок {count+1}: порожній або задовгий user_id.')
        try:
            week = int(row['week'])
        except (ValueError, TypeError):
            raise ValueError(f'Рядок {count+1}: week має бути цілим числом.') from None
        if not 1 <= week <= 104:
            raise ValueError(f'Рядок {count+1}: week має бути від 1 до 104.')
        people[uid].append((week, row))
    if not people:
        raise ValueError('CSV не містить спостережень.')
    out = []
    pending = []
    for uid, entries in sorted(people.items()):
        entries.sort(key=lambda entry: entry[0])
        rows = [entry[1] for entry in entries]
        weeks = [entry[0] for entry in entries]
        kinds = {row['data_kind'] for row in rows}
        common = dict(user_id=uid, observed_weeks=len(rows), model_trained_on=artifact['trained_on'])
        if weeks != list(range(1, len(rows)+1)) or len(kinds) != 1:
            out.append(dict(**common, status='review_data', reason='Дубль, пропущений тиждень або змішані джерела.'))
            continue
        kind = next(iter(kinds))
        if kind not in KINDS or any(row['available'] != '1' or row['known'] != '1' or row['active'] not in ('0','1') for row in rows):
            out.append(dict(**common, status='review_data', reason='Невідомий тип джерела, недоступний тиждень або невідомий факт активності.'))
            continue
        if len(rows)<8:
            forecast = dict(status='insufficient_history',observed_weeks=len(rows),minimum_weeks=8)
        else:
            pending.append((len(out),summarize([int(row['active']) for row in rows])))
            forecast = dict(status='scored',observed_weeks=len(rows))
        common.pop('observed_weeks')
        out.append(dict(**common, data_kind=kind, **forecast))
    if pending:
        predictions=predict_batch(artifact['params'],[args for idx,args in pending])
        for (idx,args),forecast in zip(pending,predictions):out[idx].update(forecast)
    return out
