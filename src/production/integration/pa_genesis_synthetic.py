"""Explicit synthetic-only current PA producer for the exact genesis ABI.

Inputs are raw typed quotes/cost/context. Original prior/signal snapshots
are reconstructed by the complete genesis demand producer; no caller
outcome/state or actual authority is accepted. Currently proves the narrow
same-signal E1 lane with all siblings independently non-triggered or
original geometric exclusions. Other histories stay UNKNOWN.
"""
from dataclasses import dataclass,replace
from .formal_v2_clock import V2VerifiedSnapshot
from .historical_inventory import _digest,_utc,_slot
from .historical_inventory_v2 import _snapshot_catalog
from .pa_adapter import HistoricalPAEvidence,evaluate_pa_adapter
from .pa_historical_lifecycle import birth_pa_paths
from .pa_e1_lifecycle import PAE1Decision,replay_pa_e1
from .pa_slot_resolution import resolve_pa_slot,PATHS
from .automatic_strategy import QuoteArchiveInput,TimedCostInput
from .current_event_candidate_v2 import _pa_e1_binding,_canonical
from .formal_rr_join import verify_join_for_plan
from src.production.pa import PAContext
from src.production.decisions import assess_plan

@dataclass(frozen=True)
class SyntheticPAContextInput:
    context:PAContext
    quote_archive:QuoteArchiveInput
    timed_cost:TimedCostInput


def rehearse_synthetic_current_pa(slot,frames,asset,cutoff,prior,signal,item):
    out={'status':'UNKNOWN','candidate':None,'actual_current_event_verified':False,'formal_exhaustive':False,'M5':'LOCKED'}
    try:
        def need(v,reason):
            if not v:raise ValueError(reason)
        need(type(item)is SyntheticPAContextInput and type(item.context)is PAContext
            and type(item.quote_archive)is QuoteArchiveInput and type(item.timed_cost)is TimedCostInput
            and item.quote_archive.evidence_kind=='SYNTHETIC' and item.timed_cost.basis.evidence_kind=='SYNTHETIC'
            and all(type(x)is V2VerifiedSnapshot and x.universe.root.lane=='SYNTHETIC_ONLY' for x in (prior,signal)),
            'SYNTHETIC_PA_EXPLICIT_TYPED_LANE_REQUIRED')
        c=_utc(cutoff);f=frames[slot.timeframe]
        need(slot.method=='PA' and slot.signal_idx==len(f)-1 and _utc(f.index[-1])==_utc(slot.cutoff)
             and _utc(signal.universe.root.decision_at)==_utc(slot.cutoff),
             'SYNTHETIC_PA_LATEST_SIGNAL_EXACT_CLOCK_REQUIRED')
        pc=_snapshot_catalog(prior,rules_hash=slot.rules_hash,synthetic=True)
        sc=_snapshot_catalog(signal,rules_hash=slot.rules_hash,synthetic=True)
        z=next((z for z in pc.zones if z.zone.zone_id==slot.zone_id),None)
        need(z is not None and _slot('PA',asset,slot.timeframe,slot.signal_idx,slot.pattern_start_idx,pc,sc,slot.rule,
              slot.direction,z,slot.snapshot_id,slot.rules_hash)==slot,'SYNTHETIC_PA_EXACT_ORIGINAL_SLOT_REQUIRED')
        h=HistoricalPAEvidence(slot.snapshot_id,slot.instrument_id,slot.timeframe,slot.rule,pc.as_of,sc.as_of,
            dict(pc.prefix_digests),dict(sc.prefix_digests),z.zone,z.parent,tuple(sc.obstacles),
            z.linked_parent_id,'REBUILT_FROM_APPROVED_PREFIX',_digest([pc.evidence_id,sc.evidence_id]),
            True,True,True,True,dict(signal.direction_by_tf),signal.higher_retracement,signal.higher_structure_verified,True)
        ctx=replace(item.context,atr20_before=None,atr20_verified=None,midpoint_structure_proven=None)
        need(_utc(ctx.analysis_cutoff)==c,'SYNTHETIC_PA_EXACT_CURRENT_DECISION_REQUIRED')
        b=birth_pa_paths(frames,asset,slot,ctx,h,synthetic_fixture=True)
        if b.get('status')=='TECHNICAL_NEGATIVE_SLOT_RECOMPUTED':
            return {**out,'status':'SYNTHETIC_PA_ORIGINAL_TECHNICAL_NEGATIVE','birth':b}
        need(b.get('status')=='PARTIAL_TECHNICAL_PATH_BIRTHS' and b.get('canonical_pa_signal_event_id')==_canonical(slot,'PA'),
             'SYNTHETIC_PA_ORIGINAL_TECHNICAL_BIRTH_UNVERIFIED')
        d=PAE1Decision(frames,c,ctx,item.quote_archive,item.timed_cost)
        e1=replay_pa_e1(frames,asset,slot,ctx,h,(d,),synthetic_fixture=True)
        result=evaluate_pa_adapter(frames,asset,slot.snapshot_id,slot.signal_idx,slot.direction,ctx,h,as_of=c,pattern_name=slot.rule,
            synthetic_fixture=True,quote_archive=item.quote_archive,timed_cost=item.timed_cost)
        plans=result.get('plans') or [];rd=result.get('result')or{}
        need(result.get('status')=='RUN' and len(plans)==8 and set(p['path_id'] for p in plans)==PATHS,
             'SYNTHETIC_PA_ORIGINAL_ALL_PATH_ADAPTER_UNVERIFIED')
        coverage=resolve_pa_slot(b,{'E1':e1},result,f,asset,slot,item.quote_archive,ctx,decision_at=c,cutoff=c,synthetic_fixture=True)
        need(coverage.get('technical_slot_complete') is True and coverage.get('canonical_pa_signal_event_id')==_canonical(slot,'PA'),
             'SYNTHETIC_PA_ORIGINAL_ALL_EIGHT_LIFECYCLES_UNVERIFIED')
        active={x['path_id']:x for x in plans if x.get('status') in ('CURRENT','ELIGIBLE')}
        need(set(active)=={'E1'} and {n for n,v in coverage['paths'].items()if v['state']=='CURRENT'}=={'E1'},
             'SYNTHETIC_PA_ONLY_ORIGINAL_E1_CURRENT_SUPPORTED')
        e=active['E1']
        _pa_e1_binding(slot,b['pending_e1'],e1,e,rd,f.index[-1],c,len(f)-1,synthetic=True)
        join=verify_join_for_plan(e,allow_synthetic=True)
        need(join.get('receipt_verified') is True and join.get('gate') in (True,False)
             and assess_plan({**asset,'snapshot_id':slot.snapshot_id},e,allow_synthetic=True).get('eligible') in (True,False),
             'SYNTHETIC_PA_ORIGINAL_CURRENT_GATE_UNVERIFIED')
        from .runner import PACandidate
        return {**out,'status':'SYNTHETIC_PA_ALL_EIGHT_CURRENT_MAPPED','coverage':coverage,
            'candidate':PACandidate(b['canonical_pa_signal_event_id'],slot.signal_idx,slot.direction,ctx,h,slot.rule,
                 item.quote_archive,item.timed_cost,None),'canonical_event_id':b['canonical_pa_signal_event_id']}
    except (ValueError,TypeError,KeyError,AttributeError,IndexError,ArithmeticError)as ex:
        return {**out,'reason':str(ex) if type(ex)is ValueError else 'SYNTHETIC_PA_RAW_CONTRACT_REJECTED'}
