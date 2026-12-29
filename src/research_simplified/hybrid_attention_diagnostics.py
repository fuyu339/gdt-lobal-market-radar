"""Price-free local Attention transport parity, not independent score authority."""
from collections import Counter
from math import isfinite,isclose
from .hybrid_math import _interval

T_KEYS=('test_count','zone_age','reaction','freshness','methods')
R_KEYS=('R_structure','R_slope','R_retracement')
METHODS=('PA','G1','G2','G3','G4','G5','G6')
def _scalar(v):
    return v is None or type(v) in (int,float) and isfinite(v) and 0<=v<=100

def identify(d):
    """Verify representation of existing conditional S, never award new atoms."""
    if d.get('M5')!='LOCKED' or d.get('publication')!='BLOCKED_PRIVATE_ONLY' or d.get('actual_order')is not False:
        return 'SCOPE_UNBOUND',None
    q=d.get('conditional_local_evidence')
    if not isinstance(q,dict) or q.get('attention_same_event')is not True:
        return 'LOCAL_ATTENTION_NOT_PROVED_OR_NOT_REQUESTED',None
    method=d['strategy']
    allowed=('PA_LATEST_B_PRIOR_CURRENT_EXACT_RAW_ROLE_CONDITIONAL' if method=='PA'
             else 'CONDITIONAL_SAME_CURRENT_EVENT' if method in ('G1','G2') else '')
    if q.get('attention_reason')!=allowed or not allowed or q.get('local_reference_target') is not None or q.get('reference_RR') is not None:
        return 'LOCAL_ATTENTION_SCOPE_UNBOUND',None
    a=q.get('attention_atoms')
    if not isinstance(a,dict) or set(a)!={'C','T',*R_KEYS} or not isinstance(a['T'],dict) or set(a['T'])!=set(T_KEYS):
        return 'LOCAL_ATTENTION_ATOMS_UNAVAILABLE_OR_MALFORMED',None
    values={'C':a['C'],**a['T'],**{k:a[k]for k in R_KEYS}}
    if not all(_scalar(v)for v in values.values()) or a['C'] is None:
        return 'LOCAL_ATTENTION_ATOMS_UNAVAILABLE_OR_MALFORMED',None
    expect=_interval([a['C'],_interval([a['T'][k]for k in T_KEYS],[.2]*5),
                      _interval([a[k]for k in R_KEYS],[.4,.3,.3])],[.4,.3,.3])
    old=(d.get('components')or{}).get('attention') or {}
    observed=q.get('local_attention_interval')
    parity=lambda x,y:type(x) in (int,float) and isfinite(x) and isclose(x,y,rel_tol=0,abs_tol=1e-10)
    if (not isinstance(observed,(list,tuple)) or len(observed)!=2 or
        not all(parity(x,y)for x,y in zip(observed,expect)) or
        not parity(old.get('lower'),expect[0]/10) or not parity(old.get('upper'),expect[1]/10)):
        return 'LOCAL_ATTENTION_TRANSPORT_PARITY_UNPROVED',None
    return 'CONDITIONAL_LOCAL_TRANSPORT_ARITHMETIC_PARITY_ONLY',values

def summarize(details):
    rows={}
    for d in details:
        m=d['strategy']
        if m not in METHODS:raise ValueError('ATTENTION_DIAGNOSTIC_STRATEGY')
        r=rows.setdefault(m,{'count':0,'status':Counter(),'known_atom_occurrences':Counter(),'unknown_atom_occurrences':Counter()})
        r['count']+=1
        status,a=identify(d);r['status'][status]+=1
        if a is not None:
            for k,v in a.items():r['known_atom_occurrences' if v is not None else 'unknown_atom_occurrences'][k]+=1
    return {'schema':'GDT_PRIVATE_LOCAL_ATTENTION_TRANSPORT_DIAGNOSTIC_V1','by_strategy':{m:{k:dict(v)if isinstance(v,Counter)else v for k,v in r.items()}for m,r in rows.items()},
            'score_authority':False,'independent_attention_atom_proved':False,'formal_RR_authority':False,
            'price_values_exported':False,'M5':'LOCKED','publication':'BLOCKED_PRIVATE_ONLY'}
