"""BG/BB adapter for pymc-marketing 1.2.0. No local likelihood formula.

The published library implements the distribution and predictive expectations.
This module validates application inputs, adapts data shapes and integrates
conditional probabilities. Historical custom implementation: bgbb_reference.py.
"""
import math
import itertools
from functools import lru_cache
NAMES=('alpha','beta','gamma','delta')

def validate(params,x,tx,n):
    if len(params)!=4 or any(not math.isfinite(p) or p<=0 for p in params):
        raise ValueError('Four positive finite parameters required')
    if any(type(v) is not int for v in (x,tx,n)) or not 0<=x<=tx<=n or (x==0 and tx!=0):
        raise ValueError('Require integer 0<=x<=tx<=n and tx=0 when x=0')

def summarize(sequence):
    if not sequence or any(type(v) is not int or v not in (0,1) for v in sequence):
        raise ValueError('Nonempty complete binary history required; unknown is not zero')
    return sum(sequence),max((i+1 for i,v in enumerate(sequence) if v),default=0),len(sequence)

@lru_cache(maxsize=1)
def _logp_function():
    import pymc as pm
    import pytensor as ptlib
    import pytensor.tensor as pt
    from pymc_marketing.clv.distributions import BetaGeoBetaBinom
    values=pt.lmatrix('recency_frequency');periods=pt.lvector('periods')
    params=[pt.dscalar(name) for name in NAMES]
    dist=BetaGeoBetaBinom.dist(*params,T=periods)
    return ptlib.function([values,periods,*params],pm.logp(dist,values))

def _logp(params,rows):
    import numpy as np
    vals=np.array([[tx,x] for x,tx,n in rows],dtype='int64')
    periods=np.array([n for x,tx,n in rows],dtype='int64')
    return _logp_function()(vals,periods,*params)

@lru_cache(maxsize=20000)
def _cached_logp(params,x,tx,n):
    return float(_logp(params,[(x,tx,n)])[0])

def log_likelihood(params,x,tx,n):
    validate(params,x,tx,n)
    return _cached_logp(tuple(params),x,tx,n)

@lru_cache(maxsize=16)
def _model(params):
    import xarray as xr
    import numpy as np
    from pymc_marketing.clv import BetaGeoBetaBinomModel
    m=BetaGeoBetaBinomModel()
    posterior=xr.Dataset({name:(('chain','draw'),np.array([[v]])) for name,v in zip(NAMES,params)})
    m.fit_result=xr.DataTree.from_dict({'posterior':posterior})
    return m

def count_distribution(params,x,tx,n,horizon=4):
    validate(params,x,tx,n)
    if type(horizon) is not int or not 1<=horizon<=8:raise ValueError('Horizon must be 1..8')
    futures=list(itertools.product([0,1],repeat=horizon))
    rows=[]
    for future in futures:
        extra=sum(future);last=max((i+1 for i,y in enumerate(future) if y),default=0)
        rows.append((x+extra,n+last if extra else tx,n+horizon))
    vals=_logp(params,rows);base=log_likelihood(params,x,tx,n);probs=[0.]*(horizon+1)
    for future,ll in zip(futures,vals):probs[sum(future)]+=math.exp(float(ll)-base)
    if abs(sum(probs)-1)>1e-7:raise ArithmeticError('Library conditional distribution is not normalized')
    return probs

def predict(params,x,tx,n,horizon=4):
    validate(params,x,tx,n)
    if type(horizon) is not int or horizon<1:raise ValueError('Positive integer horizon required')
    return _predict(tuple(params),x,tx,n,horizon).copy()

@lru_cache(maxsize=2000)
def _predict(params,x,tx,n,horizon):
    import numpy as np
    import pandas as pd
    m=_model(params)
    df=pd.DataFrame([dict(customer_id='profile',frequency=x,recency=tx,T=n)])
    if abs(params[2]-1)<1e-7:
        # Library closed-form expected_purchases divides by gamma-1.
        # At this removable singularity, integrate the library distribution.
        if horizon>8:raise ValueError('At gamma=1 horizon must be <=8')
        cumul=[0.]+[sum(j*p for j,p in enumerate(count_distribution(params,x,tx,n,h))) for h in range(1,horizon+1)]
    else:
        df_many=pd.concat([df.assign(customer_id=str(h),future_t=h) for h in range(1,horizon+1)],ignore_index=True)
        cumul=[0.]+np.asarray(m.expected_purchases(df_many)).reshape(-1).tolist()
    weekly=[cumul[i+1]-cumul[i] for i in range(horizon)]
    alive=float(np.asarray(m.expected_probability_alive(df,future_t=1)).reshape(-1)[0])
    any_visit=-math.expm1(log_likelihood(params,x,tx,n+horizon)-log_likelihood(params,x,tx,n))
    if any(not math.isfinite(v) or not -1e-7<=v<=1+1e-7 for v in weekly+[alive,any_visit]):
        raise ArithmeticError('Invalid library probability')
    return dict(p_alive_next=min(1.,max(0.,alive)),p_active_week=[min(1.,max(0.,v)) for v in weekly],expected_active_weeks=sum(weekly),p_any_next_horizon=min(1.,max(0.,any_visit)))

def fit(histories,starts=5):
    """Library MAP with explicit HalfFlat priors, compared with historical MLE."""
    import pandas as pd
    from pymc_marketing.clv import BetaGeoBetaBinomModel
    from pymc_extras.prior import Prior
    summaries=[summarize(h) for h in histories]
    data=pd.DataFrame([dict(customer_id=i,frequency=x,recency=tx,T=n) for i,(x,tx,n) in enumerate(summaries)])
    initial=[(2,3,1,15),(.7,2,.5,8),(4,2,2,30),(1,1,1,1),(3,5,.3,10)]
    runs=[]
    for start in initial[:starts]:
        try:
            model=BetaGeoBetaBinomModel(model_config={name:Prior('HalfFlat') for name in NAMES})
            model.fit(data=data,method='map',progressbar=False,random_seed=20261122,map_kwargs={'start':dict(zip(NAMES,start)),'maxeval':10000})
            params=[float(model.fit_result[name].values.reshape(-1)[0]) for name in NAMES]
            nll=-sum(log_likelihood(params,*v) for v in summaries)
            runs.append(dict(params=params,negative_log_likelihood=nll,status='completed',converged=None,boundary=None))
        except Exception as exc:runs.append(dict(status='failed',error=repr(exc)))
    good=[r for r in runs if r['status']=='completed' and math.isfinite(r['negative_log_likelihood'])]
    if not good:raise RuntimeError('No completed finite library fit')
    return dict(best=min(good,key=lambda r:r['negative_log_likelihood']),runs=runs,customers=len(histories),patterns=len(set(summaries)),parameter_order=list(NAMES),method='pymc-marketing 1.2.0 MAP; explicit HalfFlat priors',bounds_log=None)

def predict_batch(params,summaries,horizon=4):
    """Vectorized public library predictions, grouped by equal observation length."""
    import numpy as np
    import pandas as pd
    from collections import defaultdict
    if abs(params[2]-1)<1e-7:return [predict(params,*args,horizon) for args in summaries]
    groups=defaultdict(list);out=[None]*len(summaries)
    for idx,args in enumerate(summaries):
        validate(params,*args);groups[args[2]].append((idx,args))
    model=_model(tuple(params))
    for n,items in groups.items():
        df=pd.DataFrame([dict(customer_id=f'{i}_{h}',frequency=x,recency=tx,T=n,future_t=h) for i,(x,tx,n) in items for h in range(1,horizon+1)])
        cum=np.asarray(model.expected_purchases(df)).reshape(len(items),horizon)
        week=np.diff(np.column_stack([np.zeros(len(items)),cum]),axis=1)
        alive_df=pd.DataFrame([dict(customer_id=str(i),frequency=x,recency=tx,T=n) for i,(x,tx,n) in items])
        alive=np.asarray(model.expected_probability_alive(alive_df,future_t=1)).reshape(-1)
        rows=[args for i,args in items];base=_logp(params,rows);tail=_logp(params,[(x,tx,n+horizon) for x,tx,n in rows])
        for j,(idx,args) in enumerate(items):
            probabilities=week[j].tolist();anyp=-math.expm1(float(tail[j]-base[j]))
            if any(not math.isfinite(v) or not -1e-7<=v<=1+1e-7 for v in probabilities+[float(alive[j]),anyp]):raise ArithmeticError('Invalid library probability')
            out[idx]=dict(p_alive_next=float(alive[j]),p_active_week=probabilities,expected_active_weeks=sum(probabilities),p_any_next_horizon=min(1.,max(0.,anyp)))
    return out

def score_history(params,sequence,horizon=4,minimum_weeks=8):
    args=summarize(sequence)
    if len(sequence)<minimum_weeks:return dict(status='insufficient_history',observed_weeks=len(sequence),minimum_weeks=minimum_weeks)
    return dict(status='scored',observed_weeks=len(sequence),**predict(params,*args,horizon))
