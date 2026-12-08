"""BG/BB, Fader/Hardie/Shang (2010), equations 5, 11-13.
Time convention: dropout at BEGINNING of an opportunity. No binomial
coefficient in likelihood of one ordered history. Runtime uses stdlib only.
"""
import math
from collections import Counter


def logbeta(a,b):
    return math.lgamma(a)+math.lgamma(b)-math.lgamma(a+b)


def logsumexp(values):
    top=max(values)
    return top+math.log(sum(math.exp(x-top) for x in values))


def validate(params,x,tx,n):
    if len(params)!=4 or any(not math.isfinite(p) or p<=0 for p in params):
        raise ValueError('Four positive finite parameters required')
    if any(type(v) is not int for v in (x,tx,n)) or not 0<=x<=tx<=n or (x==0 and tx!=0):
        raise ValueError('Require integer 0<=x<=tx<=n and tx=0 when x=0')


def log_likelihood(params,x,tx,n):
    validate(params,x,tx,n)
    a,b,g,d=params
    base=logbeta(a,b)+logbeta(g,d)
    terms=[logbeta(a+x,b+n-x)+logbeta(g,d+n)-base]
    terms += [logbeta(a+x,b+t-x)+logbeta(g+1,d+t)-base for t in range(tx,n)]
    return logsumexp(terms)


def summarize(sequence):
    if not sequence or any(type(v) is not int or v not in (0,1) for v in sequence):
        raise ValueError('Nonempty complete binary history required; unknown is not zero')
    return sum(sequence),max((i+1 for i,v in enumerate(sequence) if v),default=0),len(sequence)


def predict(params,x,tx,n,horizon=4):
    validate(params,x,tx,n)
    if type(horizon) is not int or horizon<1:raise ValueError('Positive integer horizon required')
    a,b,g,d=params
    ll=log_likelihood(params,x,tx,n)
    base=logbeta(a,b)+logbeta(g,d)+ll
    weekly=[math.exp(logbeta(a+x+1,b+n-x)+logbeta(g,d+n+k)-base) for k in range(1,horizon+1)]
    alive=math.exp(logbeta(a+x,b+n-x)+logbeta(g,d+n+1)-base)
    any_visit=-math.expm1(log_likelihood(params,x,tx,n+horizon)-ll)
    return dict(p_alive_next=min(1.,max(0.,alive)),p_active_week=weekly,
                expected_active_weeks=sum(weekly),p_any_next_horizon=min(1.,max(0.,any_visit)))


def fit(histories,starts=5):
    """Bounded multi-start maximum likelihood, log parameters; SciPy offline only."""
    import numpy as np
    from scipy.optimize import minimize
    from scipy.special import betaln, logsumexp as lse
    patterns=Counter(summarize(s) for s in histories)
    keys=list(patterns);weights=np.array([patterns[k] for k in keys])
    def objective(z):
        a,b,g,d=np.exp(z);den=betaln(a,b)+betaln(g,d);vals=[]
        for x,tx,n in keys:
            terms=[betaln(a+x,b+n-x)+betaln(g,d+n)]
            if tx<n:
                ts=np.arange(tx,n)
                terms.extend(betaln(a+x,b+ts-x)+betaln(g+1,d+ts))
            vals.append(lse(terms)-den)
        return -float(np.dot(vals,weights))
    initial=[(2,3,1,15),(.7,2,.5,8),(4,2,2,30),(1,1,1,1),(3,5,.3,10)]
    bounds=[(-5,8)]*4
    runs=[]
    for p in initial[:starts]:
        r=minimize(objective,np.log(p),method='L-BFGS-B',bounds=bounds,options={'maxiter':600,'ftol':1e-11})
        runs.append(dict(params=np.exp(r.x).tolist(),negative_log_likelihood=float(r.fun),
                         converged=bool(r.success),message=str(r.message),iterations=int(r.nit),
                         boundary=bool(any(abs(v-lo)<1e-3 or abs(v-hi)<1e-3 for v,(lo,hi) in zip(r.x,bounds)))))
    candidates=[r for r in runs if r['converged'] and math.isfinite(r['negative_log_likelihood'])]
    if not candidates:raise RuntimeError('No converged fit')
    best=min(candidates,key=lambda r:r['negative_log_likelihood'])
    return dict(best=best,runs=runs,customers=len(histories),patterns=len(keys),parameter_order=['alpha','beta','gamma','delta'],
                bounds_log=[-5,8],method='multistart maximum likelihood, L-BFGS-B')


def count_distribution(params,x,tx,n,horizon=4):
    """Exact predictive count distribution via ordered future histories (h<=8)."""
    import itertools
    validate(params,x,tx,n)
    if type(horizon) is not int or not 1<=horizon<=8:raise ValueError('Horizon must be 1..8')
    ll=log_likelihood(params,x,tx,n);probs=[0.]*(horizon+1)
    for future in itertools.product([0,1],repeat=horizon):
        extra=sum(future)
        last=max((i+1 for i,y in enumerate(future) if y),default=0)
        new_tx=n+last if extra else tx
        probs[extra]+=math.exp(log_likelihood(params,x+extra,new_tx,n+horizon)-ll)
    return probs


def score_history(params,sequence,horizon=4,minimum_weeks=8):
    """Refuse unknown/unavailable periods; never silently turn them into absences."""
    args=summarize(sequence)
    if len(sequence)<minimum_weeks:
        return {'status':'insufficient_history','observed_weeks':len(sequence),'minimum_weeks':minimum_weeks}
    return dict(status='scored',observed_weeks=len(sequence),**predict(params,*args,horizon))
