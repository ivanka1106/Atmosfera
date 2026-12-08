"""Reproducible synthetic BG/BB experiment. No access to studio db.sqlite3."""
import argparse, csv, json, math, platform
from pathlib import Path
from collections import Counter
import numpy as np
import scipy
from bgbb_reference import fit, predict, summarize, log_likelihood

SEED=20261122
PARAMS=(2.,3.,1.2,18.)


def generate(seed,customers=400,weeks=32,stress=False):
    rng=np.random.default_rng(seed)
    out=[]
    for i in range(customers):
        p=rng.beta(PARAMS[0],PARAMS[1]);q=rng.beta(PARAMS[2],PARAMS[3])
        alive=True;seq=[]
        pause=stress and i%3==0
        for t in range(weeks):
            if pause:
                # Deliberate violation: temporary pause then possible return; no permanent dropout.
                y=0 if 16<=t<24 else int(rng.random()<p)
            else:
                if alive and rng.random()<q:alive=False
                y=int(alive and rng.random()<p)
            seq.append(y)
        out.append(dict(user_id=f'S{i//10+1:02d}_U{i%10+1:02d}',studio=f'S{i//10+1:02d}',
                        discipline=['Йога','Пілатес','Стретчинг'][i%3],sequence=seq,
                        scenario='temporary_pause' if pause else 'permanent_dropout',data_kind='synthetic'))
    return out


def forecasts(params,seq,h=4):
    n=len(seq);x=sum(seq)
    bg=predict(params,*summarize(seq),h)
    return {'BG/BB':bg['p_active_week'],
            'Beta-Bernoulli':[(x+1)/(n+2)]*h,
            'Recent-4':[sum(seq[-4:])/len(seq[-4:])]*h,
            'Zero':[0.]*h}


def evaluate(params,people,origins):
    details={name:[] for name in ['BG/BB','Beta-Bernoulli','Recent-4','Zero']}
    for person in people:
        seq=person['sequence']
        for origin in origins:
            actual=seq[origin:origin+4]
            for name,prob in forecasts(params,seq[:origin]).items():
                details[name].append(dict(user_id=person['user_id'],origin=origin,actual=sum(actual),
                    predicted=sum(prob),brier=float(np.mean([(p-y)**2 for p,y in zip(prob,actual)])),
                    logloss=float(np.mean([-y*math.log(max(1e-12,p))-(1-y)*math.log(max(1e-12,1-p)) for p,y in zip(prob,actual)])),
                    probabilities=prob,observations=actual,scenario=person['scenario']))
    metrics={}
    for name,rows in details.items():
        errors=np.array([r['predicted']-r['actual'] for r in rows])
        metrics[name]=dict(mae=float(np.abs(errors).mean()),rmse=float(np.sqrt((errors**2).mean())),
            brier=float(np.mean([r['brier'] for r in rows])),logloss=float(np.mean([r['logloss'] for r in rows])),
            predicted_total=float(sum(r['predicted'] for r in rows)),actual_total=sum(r['actual'] for r in rows))
    return metrics,details


def cluster_interval(details,base,seed):
    # Paired bootstrap by studio (10 users each), retaining all origins per studio.
    grouped={}
    for name in ['BG/BB',base]:
        vals={}
        for r in details[name]:
            studio=r['user_id'].split('_')[0]
            vals.setdefault(studio,[]).append(abs(r['predicted']-r['actual']))
        grouped[name]=np.array([np.mean(vals[k]) for k in sorted(vals)])
    diff=grouped['BG/BB']-grouped[base]
    rng=np.random.default_rng(seed)
    means=diff[rng.integers(0,len(diff),size=(2000,len(diff)))].mean(axis=1)
    return dict(comparison='BG/BB minus '+base,mae_difference=float(diff.mean()),
                ci95=np.quantile(means,[.025,.975]).tolist(),resamples=2000,cluster='synthetic studio')


def calibration(rows):
    pairs=[(p,y) for r in rows for p,y in zip(r['probabilities'],r['observations'])]
    bins=[]
    for left in [0,.1,.25,.5,.75]:
        right={0:.1,.1:.25,.25:.5,.5:.75,.75:1.000001}[left]
        bucket=[(p,y) for p,y in pairs if left<=p<right]
        bins.append(dict(left=left,right=min(1,right),n=len(bucket),
                         predicted=float(np.mean([p for p,y in bucket])) if bucket else None,
                         observed=float(np.mean([y for p,y in bucket])) if bucket else None))
    return bins


def main(output):
    output=Path(output);output.mkdir(parents=True,exist_ok=True)
    people=generate(SEED)
    fitted=fit([p['sequence'][:20] for p in people])
    params=fitted['best']['params']
    validation,_=evaluate(params,people,[20])
    test,details=evaluate(params,people,[24,28])
    # Independently generated repeats; same parameters, no tuning on these samples.
    replications=[]
    for seed in (SEED+1,SEED+2,SEED+3,SEED+4,SEED+5):
        metrics,_=evaluate(params,generate(seed),[24,28]);replications.append(dict(seed=seed,metrics=metrics))
    stress=generate(SEED+100,stress=True)
    stress_metrics,stress_details=evaluate(params,stress,[24,28])
    pause_people=[p for p in stress if p['scenario']=='temporary_pause']
    pause_metrics,_=evaluate(params,pause_people,[24,28])
    result=dict(model='BG/BB',version='1.0',seed=SEED,synthetic=True,
        design=dict(studios=40,participants=400,weeks=32,acquisition='initial visit before week 1, excluded from repeat sequence',
                    fit_weeks='1-20 only',validation_weeks='21-24',test_weeks='25-32, two fixed four-week origins',
                    fitted_parameters_frozen=True,no_hyperparameter_selection_on_test=True,
                    weekly_definition='at least one visit in a fully observed available week; every generated week available',
                    no_capacity_or_payment_simulation=True),
        generator_params=PARAMS,fit=fitted,validation=validation,test=test,
        confidence=[cluster_interval(details,b,SEED+400+i) for i,b in enumerate(['Beta-Bernoulli','Recent-4'])],
        calibration=calibration(details['BG/BB']),replications=replications,
        stress=dict(description='Every third participant can pause weeks17-24 and return; violates absorbing dropout.',
                    all=stress_metrics,temporary_pause_only=pause_metrics),
        versions=dict(python=platform.python_version(),numpy=np.__version__,scipy=scipy.__version__))
    examples=[]
    for name,seq in [('regular',[1,1,0,1]*6),('stopped',[1,1,0,1]*3+[0]*12),
                     ('pause_return',[1,1,0,1]*3+[0]*8+[1,0,1,1]),('new',[1,0])]:
        pred=predict(params,*summarize(seq),4)
        examples.append(dict(case=name,observed_weeks=len(seq),active_weeks=sum(seq),history=seq,**pred))
    result['examples']=examples
    (output/'model_results.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    artifact=dict(model='BG/BB',params=params,parameter_order=fitted['parameter_order'],trained_on='synthetic cohort only',
                  training_seed=SEED,training_weeks=20,time_convention='dropout at beginning of opportunity',
                  output='active weeks, not number of visits',min_recommended_history=8)
    (output/'bgbb_parameters.json').write_text(json.dumps(artifact,ensure_ascii=False,indent=2),encoding='utf-8')
    with (output/'synthetic_weekly_history.csv').open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.writer(f);w.writerow(['user_id','studio','discipline','week','active','available','known','data_kind'])
        for p in people:
            for t,y in enumerate(p['sequence'],1):w.writerow([p['user_id'],p['studio'],p['discipline'],t,y,1,1,'synthetic'])
    with (output/'test_predictions.csv').open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.writer(f);w.writerow(['model','user_id','origin','actual_active_weeks','expected_active_weeks','brier'])
        for name,rows in details.items():
            for r in rows:w.writerow([name,r['user_id'],r['origin'],r['actual'],r['predicted'],r['brier']])
    print(json.dumps({'params':params,'fit':fitted['best'],'test':test,'confidence':result['confidence'],
                      'stress_pause':pause_metrics},indent=2))

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--output',default='model_output');args=parser.parse_args();main(args.output)
