"""Independently reviewed raw auxiliary observation witnesses.

A projected level changes with the native bar, not the original model.
Neutral boxes, completion and confluence evidence do not create formal A roles.
"""
import math
from .formal_obstacle_v2 import digest,_time,_sha
from .full_fusion_audit import _hash
from . import _id

def _same(a,b):return math.isclose(a,b,rel_tol=1e-12,abs_tol=1e-12)

def _anchor_identity(rec):
    # Original recognition anchor ordering is grouped by channel side, not
    # globally sorted. Use original checked recognition verbatim.
    return tuple(tuple(x)for x in rec['anchor_time_price_confirmations'])

def dynamic_model_for_draft(d):
    """Recheck stored original recognition and exact native projection.

    Returns stable model identity only. Dynamic projected bounds are not a
    version field; the exact observation retains them independently.
    """
    try:
        w=d.auxiliary_witness
        if (d.method not in ('trendline','channel') or d.disposition!='VERIFIED_AUXILIARY'
                or d.current_role not in ('support','resistance') or not _sha(d.dynamic_review_digest)
                or type(w)is not dict or w.get('kind')!='DYNAMIC_INDEPENDENT_NATIVE_REVIEW'
                or w.get('proof_sha256')!=digest({k:v for k,v in w.items() if k!='proof_sha256'})):
            return None
        a=w['dynamic_audit'];rec=a['recognition'];origin={k:v for k,v in rec.items() if k!='recognition_sha256'}
        if (_hash(a)!=d.dynamic_review_digest or a['state']!='VERIFIED'
                or rec['recognition_sha256']!=digest(origin) or rec['raw_zone_id']!=d.stable_id
                or (rec['method'],rec['timeframe'],rec['role'])!=(d.method,d.period,d.current_role)
                or rec['actual_publication_verified'] is not False or rec['formal_role_or_version_verified'] is not False
                or _time(rec['market_recognition_at'])!=_time(d.raw_created_at)
                or _time(rec['market_recognition_at'])!=_time(d.raw_confirmed_at)
                or rec['recognition_idx']!=a['known_idx']):return None
        rows=_anchor_identity(rec);count=3 if d.method=='trendline' else 5
        if len(rows)!=count or any(len(x)!=5 for x in rows):return None
        idx=tuple(x[1]for x in rows);vals=tuple(float(x[3])for x in rows);times=tuple(x[2]for x in rows)
        p=w['projected_idx'];at=_time(w['projected_at'])
        if (type(p)is not int or any(type(i)is not int or not 0<=i<=p for i in idx)
                or list(idx[:3])!=sorted(set(idx[:3])) or len(set(idx))!=len(idx)
                or (count==5 and not idx[0]<idx[3]<idx[4])
                or _id(d.period,d.current_role,times,d.method)!=d.stable_id
                or not _time(rec['market_recognition_at'])<=at<=_time(w['market_as_of'])<=_time(d.source_available_by)
                or not all(_time(x[2])<=_time(x[4])<=_time(rec['market_recognition_at']) for x in rows)
                or not all(math.isfinite(v) and v>0 for v in vals)):
            return None
        slope=(vals[1]-vals[0])/(idx[1]-idx[0]);base=vals[0]-slope*idx[0]
        shift=0. if count==3 else sum(vals[j]-(base+slope*idx[j])for j in (3,4))/2
        projected=base+slope*p+shift
        if (not all(_same(x,y)for x,y in ((slope,rec['slope_per_period']),(shift,rec['parallel_offset']),
                   (projected,a['projected_boundary']),(projected,w['projected_boundary']),
                   (base+slope*rec['recognition_idx']+shift,rec['projected_boundary_at_recognition'])))
                or not d.bounds or not all(_same(projected,x) for x in d.bounds)):
            return None
        identity=w['recognition_source_witness']
        if (identity.get('witness_sha256')!=digest({k:v for k,v in identity.items() if k!='witness_sha256'})
                or identity.get('origin_recognition_sha256')!=rec['recognition_sha256']
                or _time(identity.get('current_market_as_of'))!=_time(w['market_as_of'])
                or identity.get('same_source_reaction_identity_verified') is not True
                or identity.get('actual_historical_registry_known_time_verified') is not False
                or identity.get('formal_role_or_version_verified') is not False
                or tuple(identity.get('source_event_ids',()))!=tuple(d.reaction_ids)
                or len(d.reaction_ids)!=len(set(d.reaction_ids)) or not d.reaction_ids):return None
        return {'recognition_sha256':rec['recognition_sha256'],'raw_id':d.stable_id,
                'role':d.current_role,'method':d.method,'timeframe':d.period,
                'anchors':[list(x)for x in rows],'slope':slope,'intercept':base+shift,
                'market_recognition_at':rec['market_recognition_at'],'formal_role_ready':False}
    except (ValueError,TypeError,KeyError,AttributeError,IndexError,OverflowError):return None

def auxiliary_witness(a,z,review,frames):
    """Actual independently checked reviewer fields only; no role synthesis."""
    if frames is None:return None
    try:
        m=a['method'];tf=a['timeframe'];f=frames[tf].loc[frames[tf].index<=_time(review.as_of)]
        if m in ('trendline','channel') and a['disposition']=='VERIFIED_AUXILIARY':
            da=a['dynamic_role_audit'];rec=da['recognition']
            if da['state']!='VERIFIED' or not rec or not len(f):return None
            anchors=tuple(_time(v)for v in z.anchor_dates)
            if anchors!=tuple(_time(x[2]) for x in rec['anchor_time_price_confirmations']):return None
            if any(f.index[x[1]]!=_time(x[2]) for x in rec['anchor_time_price_confirmations']):return None
            w={'kind':'DYNAMIC_INDEPENDENT_NATIVE_REVIEW','dynamic_audit':da,
               'recognition_source_witness':a['dynamic_recognition_source_witness'],
               'projected_idx':len(f)-1,'projected_at':str(f.index[-1]),'market_as_of':str(review.as_of),
               'projected_boundary':da['projected_boundary']}
        elif m=='density' and a['disposition']=='VERIFIED_AUXILIARY' and a['current_role']=='both':
            matches=[r for r in review.verified_auxiliary_obstacles if r[:3]==(tf,m,z.zone_id)]
            if len(matches)!=1 or a['basis']!='AUDITED_HISTORICAL_DENSITY_BOTH_ROLES':return None
            receipt=matches[0][-1]
            anchors=tuple(str(x)for x in z.anchor_dates)
            if len(set(anchors))<6 or tuple(receipt[2])!=anchors or z.confirmed_idx!=len(f)-1:return None
            w={'kind':'DENSITY_NEUTRAL_SNAPSHOT_ONLY','anchors':anchors,'independent_density_review':receipt,
               'grid_width_diagnostic':a.get('density_grid_width_witness'),
               'directional_A_origin':False,'formal_role_ready':False}
        elif m=='impulse_origin' and a.get('impulse_completion'):
            # Preserve independent completion candidate, not 13.2 role grant.
            from .section_12_4_completion import completion_receipt_hash_bound
            proof=a['impulse_completion']
            if not completion_receipt_hash_bound(proof):return None
            w={'kind':'IMPULSE_COMPLETION_ONLY','completion':proof,'independent_position_role_verified':False}
        elif m=='fibonacci':
            # Raw projection is diagnostic/confluence only; no role.
            w={'kind':'FIBONACCI_CONFLUENCE_ONLY','raw_digest':a['raw_digest'],'directional_A_origin':False}
        elif m=='gap':
            # Existing independent reviewer only recognizes a sponsored
            # synthetic nonmechanical gap. Actual gap role remains unresolved.
            w={'kind':'GAP_REVIEW_DIAGNOSTIC_ONLY','raw_digest':a['raw_digest'],'basis':a['basis'],'formal_role_ready':False}
        elif a['disposition']=='VERIFIED_CONVERTED':
            rows=[r for r in review.verified_converted_obstacles if r[:3]==(tf,m,z.zone_id)]
            if len(rows)!=1:return None
            w={'kind':'INDEPENDENT_CONVERSION_RETEST_ONLY','original_role':a['original_role'],'converted_role':a['current_role'],
               'role_path':a['role_path'],'retest':rows[0][-1],'version_lineage_verified':False}
        else:return None
        return {**w,'proof_sha256':digest(w)}
    except (ValueError,TypeError,KeyError,AttributeError,IndexError,OverflowError):return None
