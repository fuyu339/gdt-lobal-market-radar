"""Exact completed D1/H4 synthetic current-role C/R arithmetic.

No fused T, actual-known time, production data or incremental score authority.
Original A of G3–6 never supplies current/new-role Attention.
"""
from .hybrid_math import _c,_partial_R,_interval,digest
from math import isfinite

def completed_context(frame,points,atr,derived_frame,derived_points,derived_atr):
    """Recompute common R only once per exact source prefix/clock view."""
    def material(f,p,a):
        close=float(f.close.iloc[-1])
        if not all(isfinite(v) and v>0 for v in (close,a)):return None
        r=_partial_R(f,p,a)
        return close,a,{k:r[k] for k in ('R_structure','R_slope','R_retracement')}
    start=material(frame,points,atr)
    end=material(derived_frame,derived_points,derived_atr)
    if start is None or start!=end:return None
    return start

def calculate(proof,context,derived_bounds):
    """Price-independent score transport from exact audited role geometry."""
    if context is None:return None
    close,atr,r=context
    lo,hi=map(float,proof.bounds);dlo,dhi=map(float,derived_bounds)
    if (not all(isfinite(v) for v in (lo,hi,dlo,dhi))
        or not (0<lo<=hi and 0<dlo<=dhi) or (lo,hi)!=(dlo,dhi)):return None
    start={'C':_c(max(0.,lo-close,close-hi),atr),**r}
    rr=_interval([start[k] for k in ('R_structure','R_slope','R_retracement')],[.4,.3,.3])
    return {'schema':'GDT_SYNTHETIC_NESTED_CURRENT_CR_V1','role_proof_id':proof.proof_id,
            'source_frame_sha256':proof.source_frame_sha256,'source_label':proof.source_label,
            'role':proof.role,'method':proof.method,'atoms':start,'R_interval':rr,
            'S_interval_without_T':_interval([start['C'],None,rr],[.4,.3,.3]),
            'completed_clock_arithmetic_parity':True,'score_authority':False,
            'Attention':None,'M5':'LOCKED','publication':'BLOCKED_PRIVATE_ONLY'}

def verify_candidate(detail):
    """Only existing exact current PA/G12 owner evidence may transport C/R."""
    from .hybrid_nested_member_quality import verify_candidate as member
    try:
        if detail['strategy'] not in ('PA','G1','G2'):return None
        t=member(detail)
        if t is None or t['role_stage']!='CURRENT_SAME_ROLE_RAW_MEMBER':return None
        q=detail['nested_d1_current_CR'];r=detail['nested_d1_role_receipt']
        if (q.get('schema')!='GDT_SYNTHETIC_NESTED_CURRENT_CR_V1'
            or r.get('nested_current_CR_sha256')!=digest(q)
            or q['role_proof_id']!=r['role_proof_id']
            or q['source_frame_sha256']!=r['source_frame_sha256']
            or q['source_label']!=detail['current_market_label']
            or q['role']!=detail['original_role'] or q['method']!=detail['position_type']
            or q['M5']!='LOCKED' or q['publication']!='BLOCKED_PRIVATE_ONLY'
            or q['completed_clock_arithmetic_parity'] is not True
            or q['score_authority'] is not False or q['Attention'] is not None):return None
        a=q['atoms']
        if (set(a)!= {'C','R_structure','R_slope','R_retracement'}
            or a['C'] not in (100,85,70,55,35,15)
            or a['R_structure'] not in (None,0,25,50,75,100)
            or a['R_slope'] not in (None,100,85,70,50,30,15)
            or a['R_retracement'] is not None):return None
        rr=_interval([a[k] for k in ('R_structure','R_slope','R_retracement')],[.4,.3,.3])
        if q['R_interval']!=rr or q['S_interval_without_T']!=_interval([a['C'],None,rr],[.4,.3,.3]):return None
        return {'atoms':a,'R_interval':rr,'S_interval_without_T':q['S_interval_without_T'],
            'conditional_raw_member_S_interval':_interval([a['C'],t['T_interval'],rr],[.4,.3,.3]),
            'fused_T':None,'Attention':None,'score_authority':False}
    except (ValueError,KeyError,TypeError,ArithmeticError,AttributeError):return None
