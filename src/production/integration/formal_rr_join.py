"""Per-path Chapter 29 RR evidence classification, not a trade/rank signer.

Called only by the existing in-process adapter after its source validation.
A detached or conditional reference is not equivalent to an adapter run.
The existing original all-gate strategy decision remains separate.
"""
from hashlib import sha256
import json
from math import isfinite
import pandas as pd
from src.production.decisions.score import audit_execution_binding, SCOPE_KEYS


def _receipt(out):
    out['receipt_sha256']=sha256(json.dumps(out,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()
    return out


def unknown(path,reason,*,synthetic=False):
    """Missing upstream evidence is UNKNOWN, not a negative market result."""
    return _receipt({'schema':'GDT_FORMAL_PATH_NET_RR_EVIDENCE_V1','path_id':path,'M5':'LOCKED',
        'lane':'SYNTHETIC_ONLY'if synthetic else'FORMAL_ADAPTER_ONLY',
        'classification':'UNKNOWN','formal_rr_pass':None,'formal_net_RR':None,
        'synthetic_classification':'UNKNOWN'if synthetic else None,'synthetic_net_RR':None,'actual_known_at':None,
        'scope_sha256':None,'execution_binding_sha256':None,'obstacle_universe_verified':False,'arithmetic_verified':False,
        'formal_trade_eligible':None,'actual_fill':None,'reason':reason})


def _high_rr_review(plan, synthetic):
    # Actual source review requires independently authenticated review/known
    # clock evidence. The current adapter boolean alone cannot prove it.
    # Synthetic typed receipt can exercise the frozen high-RR decision.
    if not synthetic:return False
    key={'PA':'pa_execution_clock_evidence','G':'g_execution_clock_evidence'}.get(plan.get('method'))
    receipt=plan.get(key) if key else None
    score=plan.get('score_receipt')
    return (isinstance(receipt,dict) and receipt.get('rr_high_reviewed') is True
            and plan.get('rr_high_reviewed') is True
            and isinstance(score,dict) and isinstance(score.get('inputs'),dict)
            and score['inputs'].get('rr_high_reviewed') is True)


def classify_bound_plan(plan,*,synthetic,obstacle_complete,protection_verified,entry_reference_verified,
                        cost_review_status,source_clock_verified=False,clock_times=None):
    """Independent arithmetic join over this exact completed adapter path.

    Adapter—not this helper—authenticates full signal-time obstacle archive,
    protection and quote/typed costs. A complete synthetic fixture can test
    positive/negative arithmetic but cannot confer actual formal authority.
    A lower-than-threshold result is negative only with all those operands
    verified. Missing, invalid, or high-RR unreviewed evidence is UNKNOWN.
    """
    lane='SYNTHETIC_ONLY'if synthetic else'FORMAL_ADAPTER_ONLY'
    out=unknown(plan.get('path_id'),'SOURCE_OR_PATH_PROOF_UNVERIFIED',synthetic=synthetic)
    out.pop('receipt_sha256')
    out['scope_sha256']=sha256(json.dumps({k:plan.get(k)for k in SCOPE_KEYS},sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()
    def finish(reason):
        out['reason']=reason;return _receipt(out)
    if obstacle_complete is not True:return finish('FULL_EFFECTIVE_OBSTACLE_UNIVERSE_UNPROVED')
    out['obstacle_universe_verified']=True
    if protection_verified is not True:return finish('STRUCTURAL_PROTECTION_UNPROVED')
    if entry_reference_verified is not True or plan.get('quote_verified') is not True:return finish('ACTUAL_DIRECTIONAL_ENTRY_REFERENCE_UNPROVED')
    if plan.get('cost_verified') is not True or cost_review_status!=('SYNTHETIC_VERIFIED' if synthetic else 'VERIFIED'):
        return finish('ALL_IN_TYPED_COST_UNPROVED')
    if plan.get('synthetic_fixture') is not synthetic:return finish('LANE_BINDING_UNPROVED')
    valid,reason=audit_execution_binding(plan,require_actual_source=not synthetic)
    if valid is not True:return finish(reason)
    out['arithmetic_verified']=True
    out['execution_binding_sha256']=sha256(json.dumps(plan['execution_binding'],sort_keys=True,separators=(',',':'),allow_nan=False,default=str).encode()).hexdigest()
    rr=plan.get('rr_net')
    if type(rr) not in (float,int) or not isfinite(rr):return finish('VERIFIED_NET_RR_UNAVAILABLE')
    if not synthetic:
        # Exact actual-known clock joined from source adapter audit. The
        # existing PA contract lacks a typed effective/known cost clock;
        # an asserted review status alone cannot supply these timestamps.
        if source_clock_verified is not True or not isinstance(clock_times,dict):
            return finish('ACTUAL_EFFECTIVE_COST_OR_SOURCE_CLOCK_UNPROVED')
        keys={'zone_known_at','obstacle_known_at','reference_at','current_at','quote_verified_at',
              'cost_verified_at','cost_effective_at','cost_valid_through','decision_at'}
        if set(clock_times)!=keys:return finish('ACTUAL_EFFECTIVE_COST_OR_SOURCE_CLOCK_UNPROVED')
        try:
            t={k:pd.Timestamp(v)for k,v in clock_times.items()}
            if any(pd.isna(v) or v.tzinfo is None for v in t.values()):return finish('ACTUAL_CLOCK_INCOMPLETE')
            if not (t['zone_known_at']<=t['obstacle_known_at']<t['reference_at']<=t['current_at']<=t['quote_verified_at']==t['decision_at']
                    and t['cost_effective_at']<=t['reference_at']<=t['current_at']<=t['cost_valid_through']
                    and t['cost_verified_at']<=t['decision_at'] and t['decision_at']<=pd.Timestamp.now(tz='UTC')
                    and t['decision_at']==pd.Timestamp(plan['analysis_cutoff'])):
                return finish('ACTUAL_CLOCK_OR_COST_APPLICABILITY_UNPROVED')
            out['actual_known_at']=max(t[k]for k in ('zone_known_at','obstacle_known_at','quote_verified_at','cost_verified_at')).isoformat()
        except (ValueError,TypeError,KeyError,OverflowError):return finish('ACTUAL_CLOCK_INCOMPLETE')
    if plan.get('method')=='PA':
        from .pa_execution_clock import verify_plan_clock
        clock_ok,clock_reason=verify_plan_clock(plan,synthetic=synthetic,actual_known_at=out['actual_known_at'])
        if clock_ok is not True:
            out['actual_known_at']=None
            return finish(clock_reason)
    if plan.get('method')=='G':
        from .g_adapter import verify_g_execution_clock
        clock_ok,clock_reason=verify_g_execution_clock(plan,synthetic=synthetic,actual_known_at=out['actual_known_at'])
        if clock_ok is not True:
            out['actual_known_at']=None
            return finish(clock_reason)
    if rr<1.5:classification='PROVED_NEGATIVE';reason='VERIFIED_NET_RR_BELOW_1_5'
    elif rr>8 and not _high_rr_review(plan,synthetic):classification='UNKNOWN';reason='HIGH_RR_REVIEW_REQUIRED'
    else:classification='QUALIFIED';reason='VERIFIED_NET_RR_GATE_ONLY'
    if synthetic:
        out['synthetic_classification']=classification
        out['synthetic_net_RR']=rr
    else:
        out['classification']=classification
        out['formal_rr_pass']=True if classification=='QUALIFIED'else False if classification=='PROVED_NEGATIVE'else None
        out['formal_net_RR']=rr
    return finish(reason)


def verify_join_for_plan(plan,*,allow_synthetic=False):
    """Recheck the exact adapter-emitted RR receipt at the decision boundary.

    This is plan/receipt integrity, not a detached source or clock signer.
    In-process adapters alone authenticate the original obstacle universe,
    executable quote, typed costs and actual-known time. A missing receipt
    never grants eligibility; invalid/unknown evidence is not a proved loss.
    """
    out={'classification':'UNKNOWN','synthetic_classification':None,
         'gate':None,'receipt_verified':False,'reason':'FORMAL_PATH_RR_RECEIPT_MISSING'}
    r=plan.get('formal_path_rr_evidence')
    if r is None:return out
    synthetic=plan.get('synthetic_fixture') is True
    def reject(reason):return {**out,'reason':reason}
    try:
        if (not isinstance(r,dict) or set(r)!=set(unknown(None,'',synthetic=synthetic))
            or r['schema']!='GDT_FORMAL_PATH_NET_RR_EVIDENCE_V1' or r['M5']!='LOCKED'
            or r['lane']!=('SYNTHETIC_ONLY'if synthetic else'FORMAL_ADAPTER_ONLY')
            or r['path_id']!=plan.get('path_id') or r['formal_trade_eligible'] is not None or r['actual_fill'] is not None
            or r['receipt_sha256']!=_receipt({k:v for k,v in r.items()if k!='receipt_sha256'})['receipt_sha256']):
            return reject('FORMAL_PATH_RR_RECEIPT_BINDING_MISMATCH')
        scope=sha256(json.dumps({k:plan.get(k)for k in SCOPE_KEYS},sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()
        if r['scope_sha256']!=scope:return reject('FORMAL_PATH_RR_SCOPE_BINDING_MISMATCH')
        if synthetic:
            if (allow_synthetic is not True or r['classification']!='UNKNOWN'
                or r['formal_rr_pass']is not None or r['formal_net_RR']is not None or r['actual_known_at']is not None):
                return reject('FORMAL_PATH_RR_SYNTHETIC_AUTHORITY_FORBIDDEN')
            classification=r['synthetic_classification'];rr=r['synthetic_net_RR']
        else:
            if r['synthetic_classification']is not None or r['synthetic_net_RR']is not None:
                return reject('FORMAL_PATH_RR_ACTUAL_LANE_MISMATCH')
            classification=r['classification'];rr=r['formal_net_RR']
        expect={'QUALIFIED':True,'PROVED_NEGATIVE':False,'UNKNOWN':None}
        if classification not in expect:return reject('FORMAL_PATH_RR_CLASSIFICATION_INVALID')
        if not synthetic and r['formal_rr_pass'] is not expect[classification]:
            return reject('FORMAL_PATH_RR_CLASSIFICATION_PASS_MISMATCH')
        if rr is None:
            if classification!='UNKNOWN':return reject('FORMAL_PATH_RR_MATH_MISSING')
            return {**out,'receipt_verified':True,'reason':r['reason'],
                    'synthetic_classification':'UNKNOWN'if synthetic else None}
        if (type(rr)not in (int,float) or not isfinite(rr) or rr!=plan.get('rr_net')
            or r['obstacle_universe_verified']is not True or r['arithmetic_verified']is not True):
            return reject('FORMAL_PATH_RR_MATH_BINDING_MISMATCH')
        execution=sha256(json.dumps(plan['execution_binding'],sort_keys=True,separators=(',',':'),allow_nan=False,default=str).encode()).hexdigest()
        if r['execution_binding_sha256']!=execution:return reject('FORMAL_PATH_RR_EXECUTION_HASH_MISMATCH')
        valid,reason=audit_execution_binding(plan,require_actual_source=not synthetic)
        if valid is not True:return reject(reason)
        if plan.get('method')=='PA':
            from .pa_execution_clock import verify_plan_clock
            clock_ok,clock_reason=verify_plan_clock(plan,synthetic=synthetic,actual_known_at=r['actual_known_at'])
            if clock_ok is not True:return reject(clock_reason)
        if plan.get('method')=='G':
            from .g_adapter import verify_g_execution_clock
            clock_ok,clock_reason=verify_g_execution_clock(plan,synthetic=synthetic,actual_known_at=r['actual_known_at'])
            if clock_ok is not True:return reject(clock_reason)
        if not synthetic:
            if r['actual_known_at']is None:return reject('FORMAL_PATH_RR_ACTUAL_KNOWN_CLOCK_MISSING')
            known=pd.Timestamp(r['actual_known_at']);cutoff=pd.Timestamp(plan['analysis_cutoff'])
            if (pd.isna(known)or pd.isna(cutoff)or known.tzinfo is None or cutoff.tzinfo is None
                or not known<=cutoff<=pd.Timestamp.now(tz='UTC')):
                return reject('FORMAL_PATH_RR_ACTUAL_KNOWN_CLOCK_MISMATCH')
        wanted='PROVED_NEGATIVE'if rr<1.5 else'UNKNOWN'if rr>8 and not _high_rr_review(plan,synthetic) else'QUALIFIED'
        if classification!=wanted:return reject('FORMAL_PATH_RR_THRESHOLD_PARITY_MISMATCH')
        return {'classification':'UNKNOWN'if synthetic else classification,
            'synthetic_classification':classification if synthetic else None,'gate':expect[classification],
            'receipt_verified':True,'reason':r['reason']}
    except (ValueError,TypeError,KeyError,AttributeError,OverflowError):
        return reject('FORMAL_PATH_RR_RECEIPT_INVALID')
