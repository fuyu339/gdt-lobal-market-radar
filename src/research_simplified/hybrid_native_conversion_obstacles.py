"""Private native H4 current role-conversion obstacle evidence, not formal A."""
from dataclasses import asdict,replace
import re
import pandas as pd
from .hybrid_math import digest,_stamp
from .hybrid_nonhorizontal_roles import _bind
from src.production.structure import Reaction
from src.production.structure.role_audit import audit_horizontal_role
from src.production.structure.reviewer import (_tr_atr,_verify_reaction,_independent_nested_event_id,digest as reviewer_digest)
CONVERSION_SCOPE='CURRENT_CONDITIONAL_NATIVE_H4_CONVERTED_ROLE_RETEST'

def exact_native_h4_conversion(frame,row,audit,exact_rows,identity,scope,*,synthetic):
    """Same-source complete native role/retest witness or explicit UNKNOWN.
    Market timestamps are source labels; no historical actual known_at.
    Retest is separate from original reaction ledger, never additional stars.
    """
    if scope.timeframe!='H4':return None,'D1_CONVERSION_FINER_SOURCE_UNPROVED'
    try:
        _bind(frame,scope,synthetic)
        if not frame['is_closed'].eq(True).all():return None,'CONVERSION_INCOMPLETE_NATIVE_BAR'
        z=row['zone'];lo,hi=float(z.zone_lower),float(z.zone_upper)
        if (row['method']!='horizontal' or row['geometry']is not True or row['anchor']is not True or z.active is not True or 'role_conversion'not in z.evidence_types or z.role_status!='VALID' or z.kind not in ('support','resistance') or z.zone_stars<3):return None,'CONVERSION_RAW_ROLE_UNPROVED'
        fresh=audit_horizontal_role(frame,z)
        if fresh!=audit or fresh.state!='MATCH' or fresh.expected_status!='VALID' or fresh.expected_role!=z.kind:return None,'CONVERSION_INDEPENDENT_LIFECYCLE_UNPROVED'
        anchors=tuple(int(frame.index.get_loc(t))for t in z.anchor_dates)
        candidates=[q for q in exact_rows if q[0]==fresh.original_kind and tuple(q[3])==anchors]
        if len(candidates)!=1 or tuple(float(v).hex()for v in candidates[0][1:3])!=(lo.hex(),hi.hex()):return None,'CONVERSION_INDEPENDENT_ORIGINAL_GEOMETRY_UNPROVED'
        path=fresh.event_path
        if len(path)<3 or path[-1][0]!='RETEST_CONFIRMED' or path[-2][0]!='BREAK':return None,'CONVERSION_LAST_EVENT_NOT_ACTIVE_RETEST'
        _,j,current,version=path[-1];_,b,previous,_=path[-2]
        if (not 0<=b<j<len(frame) or j-b>6 or previous not in ('support','resistance') or previous==current or current!=z.kind or version!=z.zone_version or j!=z.created_idx or j!=z.confirmed_idx or _stamp(z.created_at)!=_stamp(frame.index[j]) or _stamp(z.confirmed_at)!=_stamp(frame.index[j])):return None,'CONVERSION_CAUSAL_RETEST_UNPROVED'
        breaks=tuple(x[1]for x in path if x[0]=='BREAK')
        retained=tuple(Reaction(frame.index[i],frame.index[q],frame.index[end],i,q,v,m,state) for i,q,v,m,state,end in fresh.retained_ledger)
        if len(retained)!=z.test_count or not retained or any(x.available_idx>b for x in retained):return None,'CONVERSION_ORIGINAL_REACTION_LEDGER_UNPROVED'
        arrays=_tr_atr(frame)
        ids=tuple(_verify_reaction(frame,frame,replace(z,kind=fresh.original_kind),x,arrays,audited_break_indices=breaks)for x in retained)
        if not all(ids) or len(set(ids))!=len(ids):return None,'CONVERSION_ORIGINAL_REACTION_IDENTITIES_UNPROVED'
        retest_source_id=_independent_nested_event_id(frame,frame,z.kind,j,j)
        if retest_source_id is None or retest_source_id in ids:return None,'CONVERSION_RETEST_SOURCE_EVENT_UNPROVED'
        v=float(frame.iloc[j].low if z.kind=='support'else frame.iloc[j].high)
        retest_id=reviewer_digest(['ROLE_RETEST',str(frame.index[j]),z.kind,v,z.zone_id])
        if synthetic:
            completion=frame.index[j]+pd.Timedelta(hours=4)
        else:
            from src.collectors.hybrid_twelve_current import _h4_completion_floor
            completion=_h4_completion_floor(frame.index[j])
        if _stamp(completion)>_stamp(scope.captured_at):return None,'CONVERSION_RETEST_NOT_COMPLETE_AT_CAPTURE'
        material={'schema':'GDT_PRIVATE_NATIVE_H4_CONVERSION_RETEST_V1','scope':CONVERSION_SCOPE,'source_frame_sha256':scope.frame_digest,
            'source_identity':scope.source_id,'instrument_id':scope.instrument_id,'source_period':'H4','identity':identity,'bounds':[lo,hi],
            'current_role':z.kind,'original_role':fresh.original_kind,'previous_role':previous,'current_market_label':_stamp(frame.index[-1]),'captured_at':scope.captured_at,
            'break_source_label':_stamp(frame.index[b]),'retest_source_label':_stamp(frame.index[j]),'retest_nominal_completion':_stamp(completion),
            'role_audit_digest':reviewer_digest(asdict(fresh)),'original_reaction_ids':ids,'retest_source_event_id':retest_source_id,'retest_zone_event_id':retest_id,
            'actual_historical_known_at':None,'independent_star_credit':False,'formal':None,'score_authority':False}
        return {'method':'horizontal','identity':identity,'role':z.kind,'bounds':[lo,hi],'proof_id':digest(material),'role_scope':CONVERSION_SCOPE,'obstacle_kind':'role_conversion','conversion_evidence':material,'formal':None},'CONVERSION_NATIVE_H4_RETEST_AND_ORIGINAL_EVENTS_PROVED'
    except (TypeError,ValueError,KeyError,AttributeError,IndexError,OverflowError):return None,'CONVERSION_SOURCE_OR_INDEPENDENT_EVIDENCE_UNPROVED'

def valid_conversion_transport(row,inventory):
    """Archive replay checks V2 witness binding, not independently granting trust."""
    try:
        q=row['conversion_evidence'];ids=q['original_reaction_ids']
        return (row['method']=='horizontal' and row['role_scope']==CONVERSION_SCOPE and row['obstacle_kind']=='role_conversion' and row['role']in ('support','resistance') and q['scope']==CONVERSION_SCOPE and q['schema']=='GDT_PRIVATE_NATIVE_H4_CONVERSION_RETEST_V1' and q['source_frame_sha256']==inventory['source_frame_sha256'] and q['instrument_id']==inventory['instrument_id'] and q['current_market_label']==inventory['current_market_label'] and q['source_period']==inventory['period']=='H4'
                and digest([q['instrument_id'],q['source_identity'],q['source_period'],q['captured_at'],q['source_frame_sha256']])==inventory['snapshot_id']
                and q['current_role']==row['role'] and q['original_role'] in ('support','resistance') and q['previous_role'] in ('support','resistance') and q['previous_role']!=row['role'] and digest(q['identity'])==digest(row['identity']) and q['bounds']==row['bounds'] and digest(q)==row['proof_id'] and bool(ids) and len(ids)==len(set(ids)) and bool(q['retest_source_event_id']) and q['retest_source_event_id']not in ids
                and all(isinstance(x,str) and re.fullmatch('[0-9a-f]{64}',x) for x in [q['role_audit_digest'],q['retest_zone_event_id'],q['retest_source_event_id'],*ids])
                and _stamp(q['break_source_label'])<_stamp(q['retest_source_label'])<=_stamp(q['current_market_label']) and _stamp(q['retest_source_label'])<_stamp(q['retest_nominal_completion'])<=_stamp(q['captured_at']) and q['formal']is None and q['score_authority']is False and q['independent_star_credit']is False and q['actual_historical_known_at']is None)
    except (TypeError,ValueError,KeyError,AttributeError):return False
