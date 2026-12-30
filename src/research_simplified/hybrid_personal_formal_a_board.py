"""Current private A-board consumer; historical path reports never enter it.

The complete current producer is an explicit in-process dependency, not a JSON
field, input callback, list of submitted V2 paths or B-score promotion. The
current runner's blocked lifecycle inventory cannot furnish that dependency yet.
"""
from dataclasses import dataclass
from datetime import datetime,timezone
from collections import Counter
import sqlite3
from math import isfinite
from src.collectors.hybrid_personal_catalog import rows as roster_rows
from src.production.decisions import combine_asset,rank_boards

UTC=timezone.utc

def _time(v):
    t=v if isinstance(v,datetime) else datetime.fromisoformat(v)
    if t.tzinfo is None:raise ValueError('FORMAL_A_CLOCK')
    return t.astimezone(UTC)

@dataclass(frozen=True)
class CurrentAssetEvaluation:
    """Producer contract: construct only after same-process source, calendar,
    current known price/quote/cost, exhaustive event and full runner validation.
    current_market_verified requires independent current (not historical cutoff)
    evidence; this consumer does NOT infer that evidence from market labels.
    runtime is the original orchestrate_verified_asset result, not an input file.
    """
    asset:dict
    snapshot_id:str
    decision_at:datetime
    market_as_of:datetime
    current_market_verified:bool
    runtime:dict

@dataclass(frozen=True)
class CurrentInventory:
    """Returns exclusively from the future exact in-process current producer.
    Explicit synthetic fixture lane can exercise ranking, never formal A."""
    lane:str
    decision_at:datetime
    evaluations:tuple
    producer_blockers:tuple=()

@dataclass(frozen=True)
class _BoardResult:
    lane:str
    pools:dict
    diagnostics:dict
    def actual_pool(self,pool):
        row=self.pools[pool]
        return row if self.lane=='PRIVATE_CURRENT_PRODUCT' and row['status'] in ('CURRENT_FORMAL_A_COMPLETE','PARTIAL_VERIFIED_SCOPE') else None
    def serialized(self):
        complete=all(self.pools[k]['status']=='CURRENT_FORMAL_A_COMPLETE' and self.actual_pool(k) is not None for k in ('global','etf'))
        any_verified=any(self.actual_pool(k) is not None for k in ('global','etf'))
        return {'status':'CURRENT_FORMAL_A_COMPLETE' if complete else 'PARTIAL_VERIFIED_SCOPE' if any_verified else 'CURRENT_FORMAL_A_INCOMPLETE',
                'formal_market_inventory_complete':complete,'formal_A_board_complete':complete,
                'pools':self.pools,'diagnostics':self.diagnostics,'M5':'LOCKED','publication':'BLOCKED_PRIVATE_ONLY'}

def _unknown(reason):
    return _BoardResult('PRIVATE_CURRENT_PRODUCT',{pool:{'status':'NOT_RUN_EVIDENCE_INCOMPLETE','displayed_assets':None,'entries':None,'reason':reason}
                for pool in ('global','etf')},{'reason':reason})

def _assess(item,base,cut,synthetic):
    if type(item)is not CurrentAssetEvaluation:raise ValueError('FORMAL_A_TYPED_EVALUATION_REQUIRED')
    a=item.asset;r=item.runtime
    # Source quality and clock are independently established by the producer;
    # frozen identity and current decision must agree, not just path RR.
    if (not isinstance(a,dict) or any(a.get(k)!=v for k,v in base.items()) or
        not isinstance(item.snapshot_id,str) or not item.snapshot_id or
        _time(item.decision_at)!=cut or _time(item.market_as_of)>cut or
        (not synthetic and item.current_market_verified is not True) or
        not isinstance(r,dict) or r.get('instrument_id')!=base['instrument_id'] or
        r.get('snapshot_id')!=item.snapshot_id or r.get('synthetic_fixture') is not synthetic or
        r.get('status')!='COMPLETED' or not all(r.get(m+'_analysis_completed') is True for m in ('pa','g'))):
        raise ValueError('FORMAL_A_ASSET_SCOPE_OR_CURRENT_INVENTORY_INCOMPLETE')
    if not synthetic:
        rev=r.get('independent_runtime_inventory')or{}
        if (r.get('formal_replay_verified') is not True or rev.get('formal_replay_verified') is not True or
            rev.get('live_inventory_ready') is not True or (r.get('causal_replay')or{}).get('status')!='COMPLETED' or
            (r.get('stages',{}).get('formal_data')or{}).get('status')!='COMPLETED'):
            raise ValueError('FORMAL_A_FORMAL_RUNTIME_EVIDENCE_INCOMPLETE')
    plans=r.get('formal_plans')
    if not isinstance(plans,(list,tuple)) or any(not isinstance(p,dict) for p in plans):raise ValueError('FORMAL_A_PLAN_INVENTORY_SHAPE')
    identities=[]
    for p in plans:
        if (p.get('instrument_id')!=base['instrument_id'] or p.get('symbol')!=base['symbol'] or p.get('snapshot_id')!=item.snapshot_id or
            p.get('method') not in ('PA','G') or p.get('timeframe') not in base.get('required_execution',()) or p.get('synthetic_fixture') is not synthetic or
            not isinstance(p.get('event_id'),str) or not p['event_id'] or not isinstance(p.get('path_id'),str) or not p['path_id']):
            raise ValueError('FORMAL_A_PLAN_SCOPE_OR_LANE')
        if not synthetic and _time(p.get('analysis_cutoff'))!=cut:raise ValueError('FORMAL_A_PLAN_NOT_CURRENT_DECISION')
        identities.append((p['method'],p['event_id'],p['timeframe'],p['path_id']))
    if len(identities)!=len(set(identities)):raise ValueError('FORMAL_A_DUPLICATE_PLAN')
    for m in ('pa','g'):
        if r.get(m+'_status') not in ('ELIGIBLE','INSUFFICIENT','NO_SIGNAL'):
            raise ValueError('FORMAL_A_METHOD_UNKNOWN')
        if r[m+'_status']=='NO_SIGNAL' and any(p['method']==m.upper() for p in plans):raise ValueError('FORMAL_A_METHOD_INVENTORY_CONFLICT')
    # Recompute all original gates and original direction conflicts from all
    # plans together (never select one path by RR); frozen rank remains sole.
    combined=combine_asset({**a,'snapshot_id':item.snapshot_id,
        **{m+'_status':r[m+'_status'] for m in ('pa','g')},
        **{m+'_analysis_completed':True for m in ('pa','g')}},plans,allow_synthetic=synthetic)
    if not synthetic and any(p.get('eligible') is True and
        (p.get('formal_path_rr_receipt_verified') is not True or
         _time((p.get('formal_path_rr_evidence')or{}).get('actual_known_at'))!=cut) for p in combined['plans']):
        raise ValueError('FORMAL_A_QUALIFIED_PATH_NOT_CURRENT_RECEIPT')
    if combined.get('eligible') is None or any(p.get('eligible') is None for p in combined['plans']):
        raise ValueError('FORMAL_A_UNRESOLVED_CANDIDATE_QUALIFICATION')
    return combined

def _consume(batch,analysis_at,*,synthetic=False,authorized_assets=None):
    """Private implementation used only by production_current or explicit
    isolated tests. No serialized input API and no caller-supplied roster."""
    cut=_time(analysis_at)
    lane='SYNTHETIC_ONLY' if synthetic else 'PRIVATE_CURRENT_PRODUCT'
    if type(batch)is not CurrentInventory or batch.lane!=lane or _time(batch.decision_at)!=cut or type(batch.evaluations)is not tuple:
        return _unknown('FORMAL_A_RUNTIME_INVENTORY_NOT_CURRENT_OR_TYPED')
    bases={a['instrument_id']:a for a in roster_rows()}
    # The authorized universe is fixed by the independently controlled daily
    # caller before collection/analysis, never inferred from producer rows.
    # Synthetic full-roster controls can omit it; actual calls must supply it.
    scope=set(bases) if synthetic and authorized_assets is None else set(authorized_assets or ())
    if not scope or not scope<=bases.keys() or (not synthetic and not _scope_allowed(scope,bases)):
        return _unknown('FORMAL_A_AUTHORIZED_SCOPE_INVALID_OR_FROZEN')
    from src.production.integration.current_v2_genesis_contexts import (
        V2VerifiedGenesisAssetEvaluation,assess_verified_v2_genesis_evaluation)
    rows={};bad={};seen=set()
    for item in batch.evaluations:
        if (type(item) not in (CurrentAssetEvaluation,V2VerifiedGenesisAssetEvaluation)
                or (synthetic and type(item)is V2VerifiedGenesisAssetEvaluation)
                or not isinstance(item.asset,dict)):
            return _unknown('FORMAL_A_RUNTIME_INVENTORY_NOT_CURRENT_OR_TYPED')
        aid=item.asset.get('instrument_id')
        if aid not in scope:return _unknown('FORMAL_A_ROSTER_SCOPE_MISMATCH')
        if aid in seen:
            bad[aid]='FORMAL_A_DUPLICATE_ASSET';rows.pop(aid,None);continue
        seen.add(aid)
        try:
            rows[aid]=(assess_verified_v2_genesis_evaluation(item,bases[aid],cut)
                       if type(item)is V2VerifiedGenesisAssetEvaluation else _assess(item,bases[aid],cut,synthetic))
        except (ValueError,TypeError,KeyError,AttributeError,ArithmeticError) as e:
            bad[aid]=str(e) if str(e).startswith('FORMAL_A_') else 'FORMAL_A_RUNTIME_EVIDENCE_INVALID'
    pools={}
    for pool in ('global','etf'):
        # All genuinely authorized current assets in this pool must be
        # independently complete before any A ranking. A nonauthorized target
        # or locked asset is never silently a completed negative. Reserve
        # fallback only uses authorized, complete reserve members.
        target={a['instrument_id'] for a in bases.values() if a['pool']==pool or (pool=='global' and a['pool']=='reserve')}
        expected=target & scope
        coverage={'verified_assets':len(expected&rows.keys()),'required_assets':len(expected),
                  'target_assets':len(target),'uncovered_target_assets':len(target-rows.keys())}
        if not expected or not expected<=rows.keys():
            pools[pool]={'status':'NOT_RUN_EVIDENCE_INCOMPLETE','displayed_assets':None,'entries':None,
                         **coverage,'missing_or_unresolved_assets':len(expected-rows.keys())}
            if not expected:pools[pool]['reason']='FORMAL_A_NO_AUTHORIZED_ASSETS_IN_POOL'
            continue
        ranking=rank_boards([rows[a] for a in sorted(expected)])
        entries=ranking['boards'][pool+'_opportunities']
        # Keep exact original decision and selected plan, never new score math.
        pools[pool]={'status':'SYNTHETIC_RANKING_REHEARSAL_ONLY' if synthetic else 'CURRENT_FORMAL_A_COMPLETE' if expected==target else 'PARTIAL_VERIFIED_SCOPE',
                     'displayed_assets':None if synthetic else len(entries),'entries':None if synthetic else entries,
                     'synthetic_entries':entries if synthetic else None,
                     **coverage,'authorized_scope_complete':True,'target_scope_complete':expected==target,
                     'excluded':ranking['excluded'],'reserve_used':ranking['reserve_used']}
    # RR evidence from the inventory stays distinct from the separately
    # computed path-packet report. Count exact actual current receipts, not
    # synthetic/reference arithmetic, scores, or merely eligible labels.
    verified_rr=0
    if not synthetic:
        for row in rows.values():
            for plan in row.get('plans',()):
                receipt=plan.get('formal_path_rr_evidence') or {}
                value=receipt.get('formal_net_RR')
                try:
                    same_clock=_time(receipt.get('actual_known_at'))==cut
                except (ValueError,TypeError,AttributeError):same_clock=False
                if (plan.get('formal_path_rr_receipt_verified') is True and
                        type(value) in (int,float) and isfinite(value) and same_clock):
                    verified_rr+=1
    # Blockers are diagnostic only, never an inventory-completion input.
    producer={a:r for a,r in batch.producer_blockers if a in scope and isinstance(r,str)}
    return _BoardResult(lane,pools,{'reason_counts':dict(Counter(list(bad.values())+list(producer.values()))),
                                   'synthetic_only':synthetic,'decision_at':cut.isoformat(),
                                   'actual_current_inventory_verified_rr_paths':verified_rr if not synthetic and rows else None})

def _scope_allowed(scope,universe):
    from src.collectors import hybrid_personal_catalog as catalog
    return bool(scope) and scope<=universe.keys() and not any(
        a=='G30' or universe[a]['symbol'].replace('/','').upper() in catalog.PRIMARY+catalog.SIX_EXPANSION for a in scope)


def production_current(directory,*,assets,analysis_at,state_db=None):
    """The only production route to the A consumer. The exact module and
    function below must be implemented as the independent *complete current*
    producer, never an importer of precomputed result JSON. It must generate
    CurrentInventory from verified approved source/market/quote/lifecycle
    evidence and run the original exhaustive candidate runner in process.
    Until that complete producer exists, ordinary B/report stays available and
    both A pools remain UNKNOWN. No caller callback or success bool accepted.
    """
    if directory is None:return _unknown('FORMAL_A_CURRENT_EVIDENCE_UNAVAILABLE')
    wanted=tuple(assets);authorized=set(wanted)
    universe={a['instrument_id']:a for a in roster_rows()}
    if len(wanted)!=len(authorized) or not _scope_allowed(authorized,universe):
        return _unknown('FORMAL_A_AUTHORIZED_SCOPE_INVALID_OR_FROZEN')
    try:
        from src.production.integration.current_inventory_producer import produce_actual_current_inventory
    except ImportError:
        return _unknown('FORMAL_A_COMPLETE_CURRENT_PRODUCER_NOT_IMPLEMENTED')
    try:
        if state_db is not None:
            from dataclasses import replace
            from src.production.lifecycle.formal_current_inventory_state import produce_and_checkpoint
            # Exactly one actual producer invocation; continuity checking and
            # private SQLite checkpoint precede any formal A ranking.
            inventory,receipt=produce_and_checkpoint(state_db,directory,assets=wanted,analysis_at=analysis_at)
            board=_consume(inventory,analysis_at,authorized_assets=authorized)
            safe={k:receipt[k] for k in ('status','scope_count','checkpoint_count','M5')}
            return replace(board,diagnostics={**board.diagnostics,'event_state_checkpoint':safe})
        inventory=produce_actual_current_inventory(directory,assets=wanted,analysis_at=analysis_at)
        # Offline readers without a disposable verified state copy may still
        # report missing evidence, but must never promote an uncheckpointed
        # actual candidate (no previous event continuity was checked).
        if inventory.evaluations:return _unknown('FORMAL_A_CURRENT_EVENT_STATE_REQUIRED')
        return _consume(inventory,analysis_at,authorized_assets=authorized)
    except (ValueError,TypeError,KeyError,AttributeError,ArithmeticError,OSError,sqlite3.Error):return _unknown('FORMAL_A_CURRENT_PRODUCER_OR_STATE_REJECTED')
