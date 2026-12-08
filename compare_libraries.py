import sys,json,time,platform,importlib.metadata,csv,warnings
from pathlib import Path
import numpy as np,pandas as pd,xarray as xr
from lifetimes import BetaGeoBetaBinomFitter
from pymc_marketing.clv import BetaGeoBetaBinomModel
from pymc_extras.prior import Prior
B=Path(__file__).resolve().parent
import argparse
parser=argparse.ArgumentParser();parser.add_argument('--output',default='model_output');args=parser.parse_args()
OUTPUT=Path(args.output);OUTPUT.mkdir(parents=True,exist_ok=True)
import bgbb_reference as reference
from run_reference_experiment import generate,evaluate,calibration,cluster_interval
P=json.load(open(B/'model_artifacts/bgbb_reference_parameters.json'))['params']
NAMES=['alpha','beta','gamma','delta']
people=generate(20261122)
def frame(n,people=people):
 return pd.DataFrame([dict(customer_id=p['user_id'],frequency=sum(p['sequence'][:n]),recency=reference.summarize(p['sequence'][:n])[1],T=n) for p in people])
def inject(params):
 m=BetaGeoBetaBinomModel();m.fit_result=xr.DataTree.from_dict({'posterior':xr.Dataset({k:(('chain','draw'),np.array([[v]])) for k,v in zip(NAMES,params)})})
 return m
def pm_predict(m,df):
 cumul=np.array([np.asarray(m.expected_purchases(df,future_t=h)).reshape(-1) for h in [1,2,3,4]])
 return np.diff(np.vstack([np.zeros((1,len(df))),cumul]),axis=0).T
result={'versions':{k:importlib.metadata.version(k) for k in ['pymc-marketing','pymc','lifetimes','numpy','scipy','pandas']},'python':platform.python_version(),'training_weeks':[1,20],'validation_weeks':[21,24],'test_origins':[24,28],'seed':20261122,'synthetic':True}
print('Fixed-parameter comparison',flush=True)
df=frame(24);model=inject(P);start=time.perf_counter();pmfixed=pm_predict(model,df);result['pymc_fixed_seconds']=time.perf_counter()-start
lt=BetaGeoBetaBinomFitter();lt.params_=pd.Series(P,index=NAMES)
x=df.frequency.to_numpy();tx=df.recency.to_numpy();n=df["T"].to_numpy();cum=np.array([lt.conditional_expected_number_of_purchases_up_to_time(h,x,tx,n) for h in [1,2,3,4]]);ltfixed=np.diff(np.vstack([np.zeros((1,len(df))),cum]),axis=0).T
ref=np.array([reference.predict(P,*reference.summarize(p['sequence'][:24]))['p_active_week'] for p in people])
result['fixed_parameters_max_weekly_difference']={'pymc_vs_reference':float(abs(pmfixed-ref).max()),'lifetimes_vs_reference':float(abs(ltfixed-ref).max())};print(result['fixed_parameters_max_weekly_difference'],flush=True)
starts=[(2,3,1,15),(.7,2,.5,8),(4,2,2,30),(1,1,1,1),(3,5,.3,10)]
fits={}
for name in ['lifetimes','pymc']:
 runs=[]
 for idx,initial in enumerate(starts):
  print('FIT',name,idx,flush=True);start=time.perf_counter()
  try:
   if name=='lifetimes':
    m=BetaGeoBetaBinomFitter(penalizer_coef=0);tr=frame(20);m.fit(tr.frequency,tr.recency,tr['T'],initial_params=np.log(np.array(initial)),tol=1e-9);params=m.params_.to_list()
   else:
    m=BetaGeoBetaBinomModel(model_config={k:Prior('HalfFlat') for k in NAMES});m.fit(data=frame(20),method='map',progressbar=False,random_seed=20261122,map_kwargs={'start':dict(zip(NAMES,initial)),'maxeval':10000});params=[float(m.fit_result[k].values.reshape(-1)[0]) for k in NAMES]
   nll=-sum(reference.log_likelihood(params,*reference.summarize(p['sequence'][:20])) for p in people)
   runs.append(dict(start=list(initial),params=params,nll=nll,seconds=time.perf_counter()-start,status='completed'))
   print('RESULT',runs[-1],flush=True)
  except Exception as e:
   runs.append(dict(start=list(initial),status='failed',error=repr(e),seconds=time.perf_counter()-start));print(runs[-1],flush=True)
  result[name]={'runs':runs};(OUTPUT/'comparison.json').write_text(json.dumps(result,indent=2))
 good=[r for r in runs if r['status']=='completed' and np.isfinite(r['nll'])]
 if good:fits[name]=min(good,key=lambda r:r['nll'])['params'];result[name]['selected_params']=fits[name]
# Score only the actual library public predictor after fitting; reference does not generate library predictions.
def score(params,name,cohort,origins):
 rows=[];m=inject(params) if name=='pymc' else BetaGeoBetaBinomFitter()
 if name=='lifetimes':m.params_=pd.Series(params,index=NAMES)
 for origin in origins:
  df=frame(origin,cohort)
  if name=='pymc':pred=pm_predict(m,df)
  else:
   args=(df.frequency.to_numpy(),df.recency.to_numpy(),df['T'].to_numpy());cum=np.array([m.conditional_expected_number_of_purchases_up_to_time(h,*args) for h in [1,2,3,4]]);pred=np.diff(np.vstack([np.zeros((1,len(df))),cum]),axis=0).T
  for p,probs in zip(cohort,pred):
   y=np.array(p['sequence'][origin:origin+4]);err=float(probs.sum()-y.sum());rows.append(dict(user_id=p['user_id'],origin=origin,actual=int(y.sum()),predicted=float(probs.sum()),error=err,brier=float(np.mean((probs-y)**2)),logloss=float(np.mean(-y*np.log(np.clip(probs,1e-12,1-1e-12))-(1-y)*np.log(np.clip(1-probs,1e-12,1-1e-12)))),probabilities=probs.tolist(),observations=y.tolist()))
 return dict(mae=float(np.mean([abs(r['error']) for r in rows])),rmse=float(np.sqrt(np.mean([r['error']**2 for r in rows]))),brier=float(np.mean([r['brier'] for r in rows])),logloss=float(np.mean([r['logloss'] for r in rows])),predicted_total=sum(r['predicted'] for r in rows),actual_total=sum(r['actual'] for r in rows)),rows
for name,params in fits.items():
 result[name]['validation'],_=score(params,name,people,[20]);result[name]['test'],rows=score(params,name,people,[24,28]);result[name]['stress_pause'],_=score(params,name,[p for p in generate(20261222,stress=True) if p['scenario']=='temporary_pause'],[24,28]);(OUTPUT/f'{name}_test_predictions.json').write_text(json.dumps(rows,indent=2));print(name,result[name]['test'],flush=True)
result['reference_test']=json.load(open(B/'model_artifacts/model_results.json'))['test']
(OUTPUT/'comparison.json').write_text(json.dumps(result,indent=2));print('COMPLETED',flush=True)

artifact=json.load(open(B/'model_artifacts/bgbb_parameters.json'));artifact['params']=result['pymc']['selected_params']
(OUTPUT/'bgbb_parameters.json').write_text(json.dumps(artifact,indent=2))
