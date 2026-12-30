"""V2 actual-only independent source and registry readback.

The existing registry authenticates immutable candidate membership, not a
trusted formal event signer. A successful readback is never formal clearance.
"""
import sqlite3
import pandas as pd
from .formal_obstacle_v2 import Universe,PERIODS,METHODS,verify,digest,_time,inspect_independent_audits
from .formal_obstacle_v2_source import ActualAttentionRequest,Blocked,_approved_current_source,_utc_nested_prefix_receipt
from .registry import ZoneRegistry,candidate_prefix_commitment
from .automatic import calculate_automatic_structure
from .reviewer import review_automatic_structure
from .full_fusion_audit import audit_full_fused_candidate_roles,_hash
from .formal_replay import _availability_digests
from src.production.integration.pa_adapter import historical_prefix_digests
from src.production.__main__ import rule_hash

def _member_map(full,batch,registry,scope,known):
    """Exact independently detected fused membership and registry lineage."""
    records={};rows=full['rows']
    if len(rows)!=len(batch['zones']):raise ValueError('FUSED_REGISTRY_CARDINALITY_MISMATCH')
    for zid,row in rows.items():
        a=[x for x in batch['zones'] if (x['timeframe'],x['kind'],x['zone_lower'],x['zone_upper'],tuple(x['constituent_ids']))==
             (row['timeframe'],row['kind'],*row['bounds'],tuple(row['constituents']))]
        if len(a)!=1:raise ValueError('FUSED_REGISTRY_MEMBER_NOT_EXACT')
        x=a[0]
        if registry.get_version(scope,x['zone_id'],x['zone_version'],known)!=x:raise ValueError('FUSED_REGISTRY_VERSION_NOT_EXACT')
        if not _time(x['first_known_at'])<=_time(x['version_known_at'])<=known:raise ValueError('FUSED_REGISTRY_VERSION_CLOCK_INVALID')
        records[zid]=x
    if len({x['zone_id']for x in records.values()})!=len(records):raise ValueError('FUSED_REGISTRY_MEMBER_REUSE')
    for zid,row in rows.items():
        x=records[zid];p=records.get(row['actual_parent_id'])
        if row['actual_parent_id'] is not None and p is None:raise ValueError('FUSED_REGISTRY_PARENT_ABSENT')
        if (x['parent_zone_id'],x['parent_zone_version'])!=((p['zone_id'],p['zone_version'])if p else (None,None)):raise ValueError('FUSED_REGISTRY_PARENT_VERSION_MISMATCH')
    return records

def read_actual_v2_registry(u,*,db_path,registry,registry_scope,source_snapshot_id=None,native_calendar=None):
    """Read legally approved data, independently recompute and read registry.
    No caller-provided frames, booleans or hashes are treated as authority.
    No transport of source prices; no license grant or formal trade approval.
    """
    out={'schema':'GDT_V2_ACTUAL_REGISTRY_READBACK_V1','status':'UNKNOWN','source_verified':False,
         'prefix_verified':False,'candidate_registry_verified':False,'independent_methods_recomputed':False,
         'typed_raw_identity_verified':False,'typed_roles_reconciled':False,'source_authority_verified':False,
         'trusted_registry_clock_verified':False,'formal_obstacle_set_verified':False,'formal_net_RR':None,'formal_trade_eligible':None,'M5':'LOCKED'}
    def done(reason):
        result={**out,'reason':reason};return {**result,'receipt_sha256':digest(result)}
    try:
        if type(u)is not Universe or u.root.lane!='ACTUAL_REVIEW_ONLY':return done('ACTUAL_V2_SCOPE_REQUIRED')
        if type(registry)is not ZoneRegistry or not isinstance(registry_scope,str) or not registry_scope.strip():return done('ACTUAL_REGISTRY_OBJECT_REQUIRED')
        r=u.root;market,decision,reviewed,known=map(_time,(r.market_as_of,r.decision_at,r.actual_verified_at,r.registry_known_at))
        if not market<=decision<=reviewed<=known<=pd.Timestamp.now(tz='UTC') or r.rules_hash!=rule_hash() or r.execution_timeframe not in {'D1','H4'}:return done('ACTUAL_ROOT_CLOCK_OR_RULESET_MISMATCH')
        q=ActualAttentionRequest(db_path,r.snapshot_id if source_snapshot_id is None else source_snapshot_id,r.instrument_id,r.execution_timeframe,market,decision)
        frames,source,_=_approved_current_source(q,market,decision,lambda *a,**k:None,**({} if native_calendar is None else {'native_calendar':native_calendar}))
        out['source_verified']=True
        if set(frames)!=set(PERIODS) or market not in frames[r.execution_timeframe].index:return done('ACTUAL_EXACT_FOUR_PERIOD_ROOT_REQUIRED')
        # Native source loader already independently checked complete explicitly
        # reviewed H4 nesting after raw approval. Keep original UTC gate unchanged.
        if native_calendar is None:
            cal=_utc_nested_prefix_receipt(frames,market,decision,r.instrument_id,source)
            if cal['verified']is not True:return done('ACTUAL_EXACT_SOURCE_NESTING_REQUIRED')
        if historical_prefix_digests(frames,market)!=dict(r.prefix_digests) or _availability_digests(frames,market,decision)!=dict(r.availability_digests):return done('ACTUAL_PREFIX_OR_AVAILABILITY_MISMATCH')
        out['prefix_verified']=True
        batch=registry.as_of(registry_scope,known)
        if not batch or batch.get('batch_id')!=r.registry_batch_id or _time(batch['known_at'])!=known or batch.get('formal_eligible')is not False or batch.get('status')!='CANDIDATE_ONLY':return done('ACTUAL_EXACT_CANDIDATE_BATCH_NOT_FOUND')
        expected=candidate_prefix_commitment(frames,market,known,r.execution_timeframe,snapshot_id=r.snapshot_id,event_frame=frames['H4'])
        if expected!=batch.get('prefix_commitment'):return done('ACTUAL_REGISTRY_PREFIX_MISMATCH')
        detected=calculate_automatic_structure(frames,market,execution_tf=r.execution_timeframe,event_frame=frames['H4'],include_raw_evidence=True)
        review=review_automatic_structure(frames,market,instrument_id=r.instrument_id,event_frame=frames['H4'],detected=detected,availability_cutoff=decision)
        full=audit_full_fused_candidate_roles(frames,frames['H4'],market,detected,instrument_id=r.instrument_id,availability_cutoff=decision)
        inv=inspect_independent_audits(review,full)
        if len(inv.get('inventory',()))!=28 or not review.raw_geometry_complete or len(review.method_results)!=28:return done('ACTUAL_INDEPENDENT_METHOD_REVIEW_INCOMPLETE')
        out.update(independent_methods_recomputed=True,review_sha256=review.proof_digest,fusion_sha256=full['proof_sha256'],method_count=28)
        if r.audit_digest!=digest([review.proof_digest,full['proof_sha256']]):return done('ACTUAL_INDEPENDENT_AUDIT_ROOT_MISMATCH')
        records=_member_map(full,batch,registry,registry_scope,known)
        out.update(candidate_registry_verified=True,registry_batch_id=batch['batch_id'],registry_version_count=len(records),
                   registry_member_binding_sha256=digest(sorted((z,x['zone_id'],x['zone_version'])for z,x in records.items())))
        rows={(x.period,x.method):x for x in u.methods};raw={};method_review={}
        for row in review.method_results:
            key=row[:2]
            if key in method_review:return done('ACTUAL_DUPLICATE_METHOD_REVIEW')
            method_review[key]=row
        for x in review.candidate_receipts:
            k=x['zone_id']
            if k in raw:return done('ACTUAL_DUPLICATE_RAW_ID')
            raw[k]=x
        if set(rows)!={(t,m)for t in PERIODS for m in METHODS} or len(u.methods)!=28:return done('V2_TYPED_METHOD_INVENTORY_MISSING')
        for key,row in rows.items():
            ids=tuple(sorted(k for k,x in raw.items()if (x['timeframe'],x['method'])==key))
            if tuple(sorted(row.raw_ids))!=ids or row.review_reference!=_hash([method_review[key]]):return done('V2_TYPED_RAW_SET_OR_REVIEW_REFERENCE_MISMATCH')
        out['typed_raw_identity_verified']=True
        valid,reason=verify(u)
        if not valid:return done('V2_TYPED_UNIVERSE_UNPROVED:'+reason)
        for x in u.exclusions:
            a=raw.get(x.raw_id)
            if a is None or a['disposition']!='EXCLUDED_THIS_CUTOFF' or x.reason!=a['basis'] or x.proof_digest!=_hash(a):return done('V2_TYPED_EXCLUSION_NOT_IN_ACTUAL_REVIEW')
        for x in u.members:
            a=raw.get(x.stable_id)
            if (a is None or a['disposition']not in {'VERIFIED_HORIZONTAL','VERIFIED_AUXILIARY','VERIFIED_CONVERTED'}
                or x.role!=a['current_role'] or x.bounds!=tuple(a['geometry']) or x.role_proof_digest!=_hash(a)
                or tuple(x.reaction_ids)!=tuple(a['reaction_event_ids']) or _time(x.confirmed_at)!=_time(a['raw_confirmed_at'])
                or _time(x.known_at)!=_time(a['known_at'])):return done('V2_TYPED_ROLE_NOT_IN_ACTUAL_REVIEW')
            if a['disposition']=='VERIFIED_CONVERTED':
                rr=[q for q in review.verified_converted_obstacles if q[:3]==(x.period,x.method,x.stable_id)]
                if len(rr)!=1 or x.conversion is None:return done('V2_CONVERTED_RETEST_MISSING')
                ret=rr[0][-1];c=x.conversion
                event=next((y for y in reversed(a['role_path'])if y[0]=='RETEST_CONFIRMED'),None)
                native=frames[x.period].loc[:market]
                if (event is None or not 0<=event[1]<len(native) or c.original_role!=a['original_role'] or event[2]!=x.role or tuple(ret[0])!=tuple(x.reaction_ids) or ret[1]!=c.retest_event_id or ret[2]!=c.independent_role_audit_digest or _time(c.retest_at)!=_time(native.index[event[1]]) or _time(x.created_at)!=_time(c.retest_at) or _time(x.confirmed_at)!=_time(c.retest_at)):
                    return done('V2_CONVERTED_RETEST_NOT_IN_ACTUAL_REVIEW')
            elif x.conversion is not None:return done('V2_CONVERSION_NOT_IN_ACTUAL_REVIEW')
            if x.method in {'trendline','channel'}:
                da=a.get('dynamic_role_audit') or {};rec=da.get('recognition')
                native=frames[x.period].loc[:market]
                # Independent closed native projection, using original pivots
                # and model recognition, never refit to the reference entry.
                if (x.dynamic is None or rec is None or x.dynamic.recognition!=rec
                    or x.dynamic.projected_idx!=len(native)-1 or da.get('state')!='VERIFIED'
                    or da.get('projected_boundary') is None
                    or not all(abs(v-da['projected_boundary'])<=max(1e-12,abs(v)*1e-12) for v in x.bounds)):
                    return done('V2_NATIVE_DYNAMIC_RECOGNITION_UNPROVED')
            hits=[(z,row)for z,row in full['rows'].items()if x.stable_id in row['constituents']]
            if len(hits)!=1 or not hits[0][1]['all_actual_members_verified']:return done('V2_RAW_ROLE_TO_FUSED_REGISTRY_UNPROVED')
        for f in u.fusions:
            row=full['rows'].get(f.fused_id)
            events=tuple(event[0] for event in row.get('full_event_ledger',())) if row else ()
            if (row is None or set(f.member_ids)!=set(row['constituents']) or f.bounds!=tuple(row['bounds'])
                or f.role!=row['kind'] or row['all_actual_members_verified']is not True or row['local_ledger_verified']is not True
                or row['parent_link_exact']is not True or f.boundary_proof_digest!=_hash(row)
                or len(set(events))!=len(events) or set(f.ledger)!=set(events)):return done('V2_FUSION_ROLE_OR_PARENT_REGISTERED_PROOF_UNPROVED')
        if review.unresolved_obstacle_candidates or full.get('raw_unresolved_candidate_roles') or full.get('raw_omitted_candidate_roles_unresolved'):return done('ACTUAL_RAW_ROLE_OR_OMISSION_UNKNOWN')
        out['typed_roles_reconciled']=True
        return done('ACTUAL_CANDIDATE_REGISTRY_MATCHED_BUT_TRUSTED_RAW_ROLE_VERSION_CLOCK_AND_FORMAL_EVENT_SIGNER_MISSING')
    except Blocked as ex:return done(str(ex).split(':',1)[0])
    except (ValueError,TypeError,AttributeError,KeyError,OverflowError,IndexError,sqlite3.Error,OSError) as ex:return done('ACTUAL_V2_READBACK_UNVERIFIED:'+type(ex).__name__)
