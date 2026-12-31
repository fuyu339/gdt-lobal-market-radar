"""Separate V2 complete inception-root current context, never V1 promotion.

This optional bootstrap path requires an actual independently registered
official inception source proof and every V2 actual historical clock since
the first eligible frozen warmup. It is not the ordinary rolling daily scan.
No actual seed, context, score, or result accepted from persisted JSON.
"""
from dataclasses import dataclass
import sqlite3
from .historical_inventory import _digest,_utc,_iso
from .historical_genesis_inventory_v2 import (enumerate_actual_v2_genesis_requirements,rehearse_v2_genesis_requirements)
from .current_inventory_contexts import (_audit_recomputed_actual_requirements,_assemble_local_candidate_scope,
                                         _rehearse_recomputed_requirements)
from .pa_adapter import historical_prefix_digests
from src.production.structure.formal_replay import _availability_digests
from src.production.structure.formal_current_freshness import (CurrentFreshnessEvidence,verify_actual_current_freshness,parse_registered)

@dataclass(frozen=True)
class V2VerifiedGenesisCurrentContexts:
    """Actual complete V2 bootstrap, constructed exclusively after rederivation.

    Original typed candidates/inventories are retained, but this is not a
    V1 RuntimeInventoryProof or a V1 transactional replay envelope. A V2
    consumer must use the exact separately verified source/slot proof.
    """
    source_lane:str
    instrument_id:str
    snapshot_id:str
    decision_at:str
    market_as_of:str
    source_snapshot_id:str
    rules_hash:str
    official_genesis_review_sha256:str
    complete_slot_requirements_sha256:str
    event_state_sha256:str
    current_freshness_review_sha256:str
    proof_sha256:str
    contexts:object
    active_event_ids:tuple
    terminal_event_ids:tuple
    pending_methods:tuple
    canonical_slot_states:tuple
    requirement_scope:dict
    source_prefix_digests:dict

@dataclass(frozen=True)
class V2CanonicalSlotState:
    """Recomputed exact original slot/canonical event membership, not a live seed token."""
    slot_id:str
    method:str
    timeframe:str
    signal_at:str
    prior_as_of:str
    prior_evidence_id:str
    signal_evidence_id:str
    zone_id:str|None
    zone_version:object
    kind:str
    canonical_event_id:str|None
    last_closed_at:str
    rule:str
    direction:str
    zone_freeze_proof_id:str|None

@dataclass(frozen=True)
class V2VerifiedGenesisAssetEvaluation:
    """Distinct actual V2 in-process proof and original frozen decision.

    Never import this object from JSON and never relabel as a V1 replay.
    The persistence layer may retain the canonical state as replay hints;
    this type is only minted after complete independent actual recomputation.
    """
    proof:V2VerifiedGenesisCurrentContexts
    asset:dict
    method_states:dict
    formal_plans:tuple
    asset_decision:dict

@dataclass(frozen=True)
class V2GenesisSlotInputSource:
    """Optional raw typed packet selection, never detached slot outcomes."""
    group:object
    named_requests:object
    root:object
    pa_index:object
    freshness_evidence:object

@dataclass(frozen=True)
class V2GenesisAssetInputs:
    """Raw typed evidence for independent evaluation, not a result envelope."""
    frames:object
    asset:dict
    snapshot_id:str
    genesis_request:object
    genesis_evidence:object
    freshness_evidence:object
    catalog_clocks:object
    slot_inputs:tuple=()
    slot_input_source:V2GenesisSlotInputSource|None=None
    native_calendar:object|None=None

def _canonical_states(req,review,local):
    by={s.slot_id:s for s in req['slots']}
    states=[]
    for r in review['rows']:
        s=by[r['slot_id']]
        states.append(V2CanonicalSlotState(s.slot_id,s.method,s.timeframe,s.cutoff,s.prior_as_of,s.prior_evidence_id,
            s.signal_evidence_id,s.zone_id,s.zone_version,r['kind'],r.get('canonical_event_id'),r['last_bar'],s.rule,s.direction,s.zone_freeze_proof_id))
    states=tuple(sorted(states,key=lambda s:s.slot_id))
    _need(len(states)==len(by)==len({s.slot_id for s in states}),'V2_GENESIS_STATE_SLOT_MEMBERSHIP_MISMATCH')
    _need(_digest(sorted([[s.slot_id,s.kind,s.canonical_event_id,s.last_closed_at] for s in states]))==local.event_state_sha256,
          'V2_GENESIS_STATE_DIGEST_MISMATCH')
    _need(tuple(sorted(s.canonical_event_id for s in states if s.kind in ('PENDING','CURRENT')))==local.active_event_ids
          and tuple(sorted(s.canonical_event_id for s in states if s.kind=='TERMINAL'))==local.terminal_event_ids,
          'V2_GENESIS_STATE_CANONICAL_MEMBERSHIP_MISMATCH')
    return states

def _need(ok,reason):
    if not ok:raise ValueError(reason)
def _blocked(reason):
    return {'status':'BLOCKED','reason':reason,'verified_contexts':None,'actual_evaluation':None,'initial_active_seed_verified':False,
            'actual_current_inventory_complete':False,'formal_exhaustive':False,'live_inventory_ready':False,
            'formal_A_board_complete':False,'M5':'LOCKED'}

def _current_freshness(frames,request,evidence,cutoff,*,native_calendar=None):
    _need(type(evidence)is CurrentFreshnessEvidence and _utc(request.decision_at)==_utc(cutoff),
          'V2_GENESIS_CURRENT_INDEPENDENT_FRESHNESS_REQUIRED')
    fresh=verify_actual_current_freshness(request,evidence,native_calendar=native_calendar)
    _need(fresh.get('source_authority_verified')is True and fresh.get('actual_latest_market_verified')is True
          and _utc(fresh.get('analysis_at'))==_utc(cutoff) and _utc(fresh.get('market_as_of'))==_utc(request.market_as_of),
          'V2_GENESIS_CURRENT_ACTUAL_MARKET_UNVERIFIED')
    r=parse_registered(evidence);market=_utc(request.market_as_of)
    _need(r['source_prefix_digests']==historical_prefix_digests(frames,market)
          and r['source_availability_digests']==_availability_digests(frames,market,_utc(cutoff)),
          'V2_GENESIS_CURRENT_FRESHNESS_SOURCE_BYTES_MISMATCH')

def _original_contexts(local,asset,frames,cutoff,proof,*,synthetic):
    from .runner import CandidateInventory,VerifiedAssetContexts
    from .current_inventory_contexts import V2LocalCandidateSet
    _need(type(local)is V2LocalCandidateSet and local.source_lane==('SYNTHETIC_ONLY' if synthetic else 'ACTUAL_REVIEW_ONLY'),
          'V2_GENESIS_CONTEXT_CONSTRUCTOR_LANE_MISMATCH')
    c=_utc(cutoff);prefix=historical_prefix_digests(frames,c)
    def inventory(method,candidates):
        return CandidateInventory(method,asset['instrument_id'],local.snapshot_id,c,local.rules_hash,proof,prefix,
                    tuple(sorted(asset['required_execution'])),tuple(x.candidate_id for x in candidates),
                    not synthetic,not synthetic,not synthetic)
    return VerifiedAssetContexts(inventory('PA',local.pa_candidates),inventory('G',local.g_candidates),
                                local.pa_candidates,local.g_candidates)

def _select_genesis_slot_inputs(source,req,frames,asset,*,snapshot_id,cutoff,rules_hash,genesis_request,freshness_evidence,catalog_clocks):
    """Select exact typed packets only after independent complete enumeration."""
    from .current_inventory_producer import _Group
    from .formal_v2_transport import PreparedRequest,private_dir
    from pathlib import Path
    from collections.abc import Mapping
    _need(type(source)is V2GenesisSlotInputSource,'V2_GENESIS_SLOT_INPUT_SOURCE_TYPED_GROUP_REQUIRED')
    g=source.group
    if type(g)is _Group:
        db_path=g.primary.db_path
    else:
        # This fixed source group independently loads the complete approved
        # source before any path packets. It also supports truly empty
        # candidate inventories, without manufacturing a fake primary event.
        try:
            from .current_genesis_input_loader import GenesisSourceGroup
        except ImportError:
            raise ValueError('V2_GENESIS_SLOT_INPUT_SOURCE_TYPED_GROUP_REQUIRED')
        _need(type(g)is GenesisSourceGroup,'V2_GENESIS_SLOT_INPUT_SOURCE_TYPED_GROUP_REQUIRED')
        db_path=g.source_db_path
    _need(g.asset==asset and g.snapshot_id==snapshot_id and g.rules_hash==rules_hash
          and _utc(g.decision_at)==_utc(cutoff) and _utc(g.market_as_of)==_utc(genesis_request.market_as_of)
          and g.source_snapshot_id==genesis_request.snapshot_id
          and str(db_path)==str(genesis_request.db_path)
          and set(g.frames)==set(frames) and all(frames[k].equals(g.frames[k]) for k in frames)
          and type(source.freshness_evidence)is CurrentFreshnessEvidence and source.freshness_evidence==freshness_evidence,
          'V2_GENESIS_SLOT_INPUT_SOURCE_EXACT_CURRENT_SCOPE_MISMATCH')
    _need(isinstance(source.named_requests,Mapping) and all(type(v)is PreparedRequest and v.synthetic is False and
          v.universe.root.lane=='ACTUAL_REVIEW_ONLY' and v.asset==asset and v.universe.root.snapshot_id==snapshot_id
          and v.universe.root.rules_hash==rules_hash and isinstance(v.current_source_snapshot_id,str) and bool(v.current_source_snapshot_id)
          and str(v.db_path)==str(genesis_request.db_path) for v in source.named_requests.values())
          and isinstance(source.pa_index,Mapping),'V2_GENESIS_SLOT_INPUT_SOURCE_ACTUAL_PACKETS_REQUIRED')
    from .current_inventory_slot_inputs import assemble_slot_inputs
    return assemble_slot_inputs(g,req,named_requests=source.named_requests,catalog_clocks=catalog_clocks,
              root=private_dir(Path(source.root)),pa_index=source.pa_index,freshness=freshness_evidence)

def build_verified_v2_genesis_contexts(frames,asset,*,snapshot_id,cutoff,rules_hash,genesis_request,genesis_evidence,
                                       freshness_evidence,catalog_clocks,slot_inputs=(),slot_input_source=None,native_calendar=None):
    """Recompute all legally possible slots from official prewarmup empty root.

    Can return actual complete original CandidateInventory only here after:
    exact official inception review, complete raw source and known current
    freshness, every historical V2 root through the decision, and original
    typed adapter/lifecycle resolution for every demanded slot. If any older
    active event/state is not reconstructible, refuse completeness. Never
    accepts a supplied prior 'verified' boolean or prior serialized result.
    """
    try:
        from src.production.__main__ import rule_hash
        _need(rules_hash==rule_hash(),'V2_GENESIS_CURRENT_FROZEN_RULES_HASH_MISMATCH')
        req=enumerate_actual_v2_genesis_requirements(frames,asset,snapshot_id=snapshot_id,cutoff=cutoff,rules_hash=rules_hash,
            genesis_request=genesis_request,genesis_evidence=genesis_evidence,catalog_clocks=catalog_clocks,**({'native_calendar':native_calendar} if native_calendar is not None else {}))
        _need(req.get('status')=='ACTUAL_V2_GENESIS_REQUIREMENTS_VERIFIED' and req.get('requirements_verified')is True
              and req.get('source_authority_verified')is True and req.get('initial_pre_warmup_seed_verified')is True,
              'V2_GENESIS_ACTUAL_COMPLETE_HISTORICAL_REQUIREMENTS_UNVERIFIED')
        _current_freshness(frames,genesis_request,freshness_evidence,cutoff,native_calendar=native_calendar)
        if slot_input_source is not None:
            _need(type(slot_inputs)is tuple and not slot_inputs,'V2_GENESIS_MULTIPLE_SLOT_INPUT_SOURCES_FORBIDDEN')
            slot_inputs=_select_genesis_slot_inputs(slot_input_source,req,frames,asset,snapshot_id=snapshot_id,cutoff=cutoff,
                rules_hash=rules_hash,genesis_request=genesis_request,freshness_evidence=freshness_evidence,catalog_clocks=catalog_clocks)
        review=_audit_recomputed_actual_requirements(req,frames,asset,cutoff,catalog_clocks,slot_inputs)
        _need(review.get('status')=='ACTUAL_TECHNICAL_SLOT_COVERAGE_ONLY' and review.get('technical_slot_coverage_complete')is True,
              'V2_GENESIS_EARLIER_OR_CURRENT_SLOT_LIFECYCLE_UNRESOLVED')
        local=_assemble_local_candidate_scope(review,frames,asset,cutoff,synthetic=False)
        # No rolling initial seed assumption: complete inception proof plus
        # actual slot coverage extends from before first possible birth to
        # this exact decision. All current typed candidates and every
        # canonical earlier event must have been accounted for above.
        c=_utc(cutoff);scope=req['scope'];prefix=historical_prefix_digests(frames,_utc(genesis_request.market_as_of))
        proof=_digest({'scope':scope,'historical_requirements_sha256':req['requirements_sha256'],
                       'event_state_sha256':local.event_state_sha256,'freshness_sha256':freshness_evidence.independently_registered_sha256,
                       'prefix_digests':prefix,'active':local.active_event_ids,'terminal':local.terminal_event_ids,
                       'pa_candidates':[q.candidate_id for q in local.pa_candidates],'g_candidates':[q.candidate_id for q in local.g_candidates]})
        # Do not insert a fictitious V1 replay envelope to silence the old
        # runner. Separate typed V2 proof is consumed by a V2 evaluator.
        contexts=_original_contexts(local,asset,frames,c,proof,synthetic=False)
        by_slot={s.slot_id:s for s in req['slots']}
        pending=tuple(sorted({by_slot[r['slot_id']].method for r in review['rows'] if r['kind']=='PENDING'}))
        full=V2VerifiedGenesisCurrentContexts('ACTUAL_REVIEW_ONLY',asset['instrument_id'],snapshot_id,
            _iso(c),_iso(genesis_request.market_as_of),genesis_request.snapshot_id,rules_hash,genesis_evidence.independently_registered_sha256,
            req['requirements_sha256'],local.event_state_sha256,freshness_evidence.independently_registered_sha256,
            proof,contexts,local.active_event_ids,local.terminal_event_ids,pending,_canonical_states(req,review,local),scope,prefix)
        return {'status':'ACTUAL_V2_COMPLETE_GENESIS_CURRENT_CONTEXTS','verified_contexts':full,
            'initial_active_seed_verified':True,'actual_current_inventory_complete':True,'formal_exhaustive':True,
            'live_inventory_ready':True,'formal_A_board_complete':False, # ranking separate
            'M5':'LOCKED'}
    except (ValueError,TypeError,KeyError,AttributeError,IndexError,ArithmeticError,sqlite3.Error,OSError) as ex:
        return _blocked(str(ex) if type(ex)is ValueError and str(ex).isascii() and str(ex).replace('_','').isalnum() else 'V2_GENESIS_CURRENT_CONTEXT_CONTRACT_REJECTED')

def rehearse_v2_genesis_context_scope(frames,asset,*,snapshot_id,cutoff,rules_hash,official_inception_at,market_as_of,synthetic_snapshots,synthetic_gr_requests=None,synthetic_pa_inputs=None,synthetic_gb_requests=None,synthetic_native_schedule=None):
    """Same original full-genesis demand/slot assembly, explicitly synthetic."""
    req=rehearse_v2_genesis_requirements(frames,asset,snapshot_id=snapshot_id,cutoff=cutoff,rules_hash=rules_hash,
            official_inception_at=official_inception_at,market_as_of=market_as_of,synthetic_snapshots=synthetic_snapshots,synthetic_native_schedule=synthetic_native_schedule)
    if req.get('synthetic_requirements_rehearsed')is not True:return _blocked('V2_GENESIS_SYNTHETIC_REQUIREMENTS_UNVERIFIED')
    review=_rehearse_recomputed_requirements(req,frames,asset,cutoff,synthetic_snapshots,synthetic_gr_requests,synthetic_pa_inputs,synthetic_gb_requests)
    if review.get('technical_slot_coverage_complete')is not True:return _blocked('V2_GENESIS_SYNTHETIC_SLOT_SCOPE_INCOMPLETE')
    local=review['local_candidates']
    # The same original context constructor is exercised without granting
    # any actual CandidateInventory completeness flag to synthetic input.
    synthetic_contexts=_original_contexts(local,asset,frames,cutoff,local.event_state_sha256,synthetic=True)
    return {'status':'SYNTHETIC_FULL_GENESIS_CONTEXT_SCOPE_REHEARSED_ONLY','local_candidates':local,
            'synthetic_contexts':synthetic_contexts,
            'synthetic_pending_methods':tuple(sorted({s.method for s in _canonical_states(req,review,local) if s.kind=='PENDING'})),
            'synthetic_canonical_slot_states':_canonical_states(req,review,local),
            'required_cutoffs':len(req['cutoffs']),'required_slots':review['required_slots'],'known_slots':review['known_slots'],
            'verified_contexts':None,'initial_active_seed_verified':False,'actual_current_inventory_complete':False,
            'formal_exhaustive':False,'live_inventory_ready':False,'formal_A_board_complete':False,'M5':'LOCKED'}

def _original_pa_plans(response):
    """Bind each original adapter result to its separately indexed RR receipt."""
    receipts=response.get('formal_path_rr_evidence') or {}
    plans=[]
    for p in response['plans']:
        rr=receipts.get(p['path_id'])
        _need(rr is not None and (p.get('formal_path_rr_evidence') is None or p['formal_path_rr_evidence']==rr),
              'V2_GENESIS_ORIGINAL_PA_PATH_RECEIPT_MISMATCH')
        plans.append({**p,'formal_path_rr_evidence':rr})
    return plans

def _evaluate_original_complete_contexts(frames,asset,snapshot_id,cutoff,contexts,pending_methods,*,synthetic):
    """Shared original PA/G adapter, gate and combine, explicit source lane."""
    from .runner import VerifiedAssetContexts
    _need(type(contexts)is VerifiedAssetContexts,'V2_GENESIS_ORIGINAL_CONTEXT_REQUIRED')
    for inv in (contexts.pa_inventory,contexts.g_inventory):
        _need(inv.exhaustive_verified is (not synthetic) and inv.all_candidates_enumerated is (not synthetic)
              and inv.point_in_time_revisions_verified is (not synthetic),'V2_GENESIS_ORIGINAL_CONTEXT_LANE_MISMATCH')
    from .runner import PACandidate,GCandidate
    from .pa_adapter import evaluate_pa_adapter
    from .g_adapter import run_g_adapter,decision_plan_from_g_event
    from src.production.decisions import assess_plan,combine_asset
    c=_utc(cutoff);plans=[];a={**asset,'snapshot_id':snapshot_id}
    for candidate in contexts.pa_candidates:
        _need(type(candidate)is PACandidate,'V2_GENESIS_ORIGINAL_PA_TYPED_CONTEXT_REQUIRED')
        r=evaluate_pa_adapter(frames,asset,snapshot_id,candidate.signal_idx,candidate.direction,candidate.context,
              candidate.historical,as_of=c,pattern_name=candidate.pattern_name,synthetic_fixture=synthetic,
              market_as_of=candidate.market_as_of,quote_archive=candidate.quote_archive,timed_cost=candidate.timed_cost)
        _need(r.get('status')=='RUN','V2_GENESIS_ORIGINAL_PA_CURRENT_RECOMPUTATION_FAILED')
        plans.extend(_original_pa_plans(r))
    for candidate in contexts.g_candidates:
        _need(type(candidate)is GCandidate and candidate.request.synthetic_fixture is synthetic,'V2_GENESIS_ORIGINAL_G_TYPED_CONTEXT_REQUIRED')
        r=run_g_adapter(candidate.request)
        _need(r.status=='COMPLETE' and r.eligible in (True,False),'V2_GENESIS_ORIGINAL_G_CURRENT_RECOMPUTATION_FAILED')
        plans.extend(decision_plan_from_g_event(e,evidence=r.evidence) for e in r.events.values())
    ids=[]
    for p in plans:
        _need(p.get('instrument_id')==asset['instrument_id'] and p.get('snapshot_id')==snapshot_id
              and p.get('timeframe') in asset['required_execution'] and p.get('symbol')==asset['symbol']
              and p.get('synthetic_fixture') is synthetic and _utc(p.get('analysis_cutoff'))==c,
              'V2_GENESIS_CURRENT_FORMAL_PLAN_SCOPE_MISMATCH')
        ids.append((p['method'],p['event_id'],p['timeframe'],p['path_id']))
    _need(len(ids)==len(set(ids)),'V2_GENESIS_DUPLICATE_CURRENT_FORMAL_PLAN')
    assessed=[assess_plan(a,p,allow_synthetic=synthetic) for p in plans]
    _need(all(p.get('eligible') in (True,False) for p in assessed),'V2_GENESIS_ORIGINAL_COMPLETE_ASSESSMENT_UNKNOWN')
    _need(all(p.get('eligible') is not True or (p.get('formal_path_rr_receipt_verified') is True
              and (synthetic or _utc((p.get('formal_path_rr_evidence') or {}).get('actual_known_at'))==c)) for p in assessed),
          'V2_GENESIS_ORIGINAL_QUALIFIED_PATH_RECEIPT_NOT_CURRENT')
    method_states={}
    for method in ('PA','G'):
        rr=[p for p in assessed if p['method']==method]
        method_states[method.lower()+'_status']='ELIGIBLE' if any(p['eligible']is True for p in rr) else (
              'INSUFFICIENT' if rr or method in pending_methods else 'NO_SIGNAL')
    result=combine_asset({**a,**method_states,'pa_analysis_completed':True,'g_analysis_completed':True},plans,allow_synthetic=synthetic)
    _need(result.get('eligible') in (True,False),'V2_GENESIS_ORIGINAL_COMBINED_ASSESSMENT_UNKNOWN')
    return a,method_states,plans,result

def evaluate_actual_v2_genesis_asset(frames,asset,*,snapshot_id,cutoff,rules_hash,genesis_request,genesis_evidence,
                                      freshness_evidence,catalog_clocks,slot_inputs=(),slot_input_source=None,native_calendar=None,prior_v2_seed_reference=None):
    """Executable separate V2 actual asset evaluation through original rules.

    Always reconstruct complete typed contexts from actual evidence in this
    process. No accepting caller-passed context or result. An asset-level
    result is not a complete global/ETF A board or a V1 replay receipt.
    """
    try:
        # Single unified production entry: rebuild from independently
        # registered source and check past canonical membership *before*
        # evaluating original adapter/rank plans. No V1 replay fabrication.
        from .current_inventory_contexts import build_verified_current_contexts
        from types import SimpleNamespace
        source=V2GenesisAssetInputs(frames,asset,snapshot_id,genesis_request,genesis_evidence,
             freshness_evidence,catalog_clocks,slot_inputs,slot_input_source,native_calendar)
        full=build_verified_current_contexts(SimpleNamespace(snapshot_id=snapshot_id,rules_hash=rules_hash),None,
            asset=asset,frames=frames,analysis_at=cutoff,complete_source=source,
            prior_v2_seed_reference=prior_v2_seed_reference)
        a,method_states,plans,result=_evaluate_original_complete_contexts(frames,asset,snapshot_id,cutoff,full.contexts,full.pending_methods,synthetic=False)
        typed=V2VerifiedGenesisAssetEvaluation(full,a,method_states,tuple(plans),result)
        return {'actual_evaluation':typed,'status':'ACTUAL_V2_GENESIS_ASSET_EVALUATED','instrument_id':asset['instrument_id'],'snapshot_id':snapshot_id,
                'method_states':method_states,'formal_plans':plans,'asset_decision':result,'v2_complete_proof_sha256':full.proof_sha256,
                'actual_current_inventory_complete':True,'initial_active_seed_verified':True,'formal_exhaustive':True,
                'live_inventory_ready':True,'formal_A_board_complete':False,'M5':'LOCKED'}
    except (ValueError,TypeError,KeyError,AttributeError,IndexError,ArithmeticError,sqlite3.Error,OSError) as ex:
        return _blocked(str(ex) if type(ex)is ValueError and str(ex).isascii() and str(ex).replace('_','').isalnum() else 'V2_GENESIS_ORIGINAL_EVALUATION_REJECTED')

def evaluate_actual_v2_genesis_current_pool(entries,*,authorized_assets,cutoff,rules_hash):
    """Recompute actual current V2 input batch, then apply original pool rank.

    The independently controlled daily authorized asset scope is mandatory,
    not inferred from submitted evidence. Missing/duplicate/unapproved rows
    block that pool; a complete subset remains explicitly partial relative
    to the full target pool. No caller-promoted V1 envelope, detached result,
    or synthetic input can enter this actual route.
    """
    from src.research_simplified.hybrid_personal_formal_a_board import roster_rows,_scope_allowed
    from src.production.__main__ import rule_hash
    from src.production.decisions import rank_boards
    c=_utc(cutoff);bases={a['instrument_id']:a for a in roster_rows()}
    scope=tuple(authorized_assets);wanted=set(scope);rows={};bad={}
    try:
        _need(c is not None and rules_hash==rule_hash() and len(scope)==len(wanted)
              and _scope_allowed(wanted,bases),'V2_GENESIS_POOL_AUTHORIZED_SCOPE_INVALID')
        _need(type(entries)is tuple and all(type(e)is V2GenesisAssetInputs for e in entries),
              'V2_GENESIS_POOL_RAW_TYPED_INPUTS_REQUIRED')
        for e in entries:
            a=e.asset;aid=a['instrument_id']
            _need(aid in wanted and aid not in rows and aid not in bad and
                  all(a.get(k)==v for k,v in bases[aid].items()),'V2_GENESIS_POOL_ASSET_DUPLICATE_OR_SCOPE_MISMATCH')
            r=evaluate_actual_v2_genesis_asset(e.frames,a,snapshot_id=e.snapshot_id,cutoff=c,rules_hash=rules_hash,
                genesis_request=e.genesis_request,genesis_evidence=e.genesis_evidence,freshness_evidence=e.freshness_evidence,
                catalog_clocks=e.catalog_clocks,slot_inputs=e.slot_inputs,slot_input_source=e.slot_input_source,native_calendar=e.native_calendar)
            ev=r.get('actual_evaluation')
            if (r.get('status')!='ACTUAL_V2_GENESIS_ASSET_EVALUATED' or type(ev)is not V2VerifiedGenesisAssetEvaluation):
                bad[aid]=r.get('reason','V2_GENESIS_ASSET_EVALUATION_UNVERIFIED');continue
            # This proof is created by the fixed actual evaluator immediately
            # above, not merely accepted because it has a dataclass type.
            _need(type(ev.proof)is V2VerifiedGenesisCurrentContexts and ev.proof.source_lane=='ACTUAL_REVIEW_ONLY'
                and ev.proof.instrument_id==aid and _utc(ev.proof.decision_at)==c and ev.asset_decision.get('eligible') in (True,False),
                'V2_GENESIS_POOL_ACTUAL_CURRENT_PROOF_MISMATCH')
            assess_verified_v2_genesis_evaluation(ev,bases[aid],c)
            rows[aid]=ev
        pools={}
        for pool in ('global','etf'):
            target={a['instrument_id'] for a in bases.values() if a['pool']==pool or (pool=='global' and a['pool']=='reserve')}
            expected=target&wanted
            coverage={'verified_assets':len(expected&rows.keys()),'required_assets':len(expected),'target_assets':len(target),
                      'uncovered_target_assets':len(target-rows.keys())}
            if not expected or not expected<=rows.keys():
                pools[pool]={'status':'NOT_RUN_EVIDENCE_INCOMPLETE','entries':None,**coverage,
                             'missing_or_unresolved_assets':len(expected-rows.keys())}
                continue
            r=rank_boards([rows[aid].asset_decision for aid in sorted(expected)])
            pools[pool]={'status':'CURRENT_FORMAL_A_COMPLETE' if expected==target else 'PARTIAL_VERIFIED_SCOPE',
                         'entries':r['boards'][pool+'_opportunities'],'excluded':r['excluded'],
                         'reserve_used':r['reserve_used'],'authorized_scope_complete':True,
                         'target_scope_complete':expected==target,**coverage}
        return {'status':'ACTUAL_V2_GENESIS_POOL_EVALUATED','actual_evaluations':tuple(rows[a] for a in sorted(rows)),
            'pools':pools,'blockers':tuple(sorted(bad.items())),
            'formal_A_board_complete':all(p['status']=='CURRENT_FORMAL_A_COMPLETE' for p in pools.values()),'M5':'LOCKED'}
    except (ValueError,TypeError,KeyError,AttributeError,IndexError,ArithmeticError,sqlite3.Error,OSError) as ex:
        out=_blocked(str(ex) if type(ex)is ValueError and str(ex).isascii() and str(ex).replace('_','').isalnum() else 'V2_GENESIS_POOL_CONTRACT_REJECTED')
        return {**out,'actual_evaluations':(), 'pools':{p:{'status':'NOT_RUN_EVIDENCE_INCOMPLETE','entries':None} for p in ('global','etf')}}

def assess_verified_v2_genesis_evaluation(item,canonical_base,cutoff):
    """Same-process producer -> A board consumer, original decision only.

    This is not a serialized input verifier. The only actual callers are the
    fixed current producer/evaluator and its board consumer. Recheck all
    exact immutable proof bindings and original plan decisions, just as the
    existing V1 board recomputes assessments from its typed runner result.
    The independent actual source and slot computations remain in the raw
    evaluator; this function neither invokes them again nor marks V1 replay.
    """
    from .runner import CandidateInventory,VerifiedAssetContexts
    from src.production.__main__ import rule_hash
    from src.production.decisions import combine_asset
    import re
    _need(type(item)is V2VerifiedGenesisAssetEvaluation and type(item.proof)is V2VerifiedGenesisCurrentContexts,
          'V2_GENESIS_CONSUMER_EXACT_TYPED_ACTUAL_EVALUATION_REQUIRED')
    p=item.proof;a=item.asset;c=_utc(cutoff);scope=p.requirement_scope
    sha=lambda v:isinstance(v,str) and re.fullmatch(r'[a-f0-9]{64}',v) is not None
    _need(isinstance(a,dict) and all(a.get(k)==v for k,v in canonical_base.items())
          and p.instrument_id==a['instrument_id'] and p.snapshot_id==a.get('snapshot_id')
          and p.source_lane=='ACTUAL_REVIEW_ONLY' and p.rules_hash==rule_hash()
          and _utc(p.decision_at)==c and _utc(p.market_as_of)<=c
          and isinstance(p.source_snapshot_id,str) and bool(p.source_snapshot_id)
          and scope.get('instrument_id')==p.instrument_id and scope.get('snapshot_id')==p.snapshot_id
          and scope.get('rules_hash')==p.rules_hash and _utc(scope.get('cutoff'))==c and
          scope.get('official_genesis_review_sha256')==p.official_genesis_review_sha256
          and all(sha(v) for v in (p.official_genesis_review_sha256,p.complete_slot_requirements_sha256,
                p.event_state_sha256,p.current_freshness_review_sha256,p.proof_sha256)),
          'V2_GENESIS_CONSUMER_ACTUAL_CURRENT_SCOPE_MISMATCH')
    ctx=p.contexts
    _need(type(ctx)is VerifiedAssetContexts and ctx.first_run_replay is None and ctx.runtime_inventory_proof is None,
          'V2_GENESIS_CONSUMER_V2_ORIGINAL_CONTEXT_REQUIRED')
    states=p.canonical_slot_states
    _need(type(states)is tuple and all(type(s)is V2CanonicalSlotState and s.kind in ('NO_BIRTH','TERMINAL','PENDING','CURRENT')
              and s.method in ('PA','G') and s.direction in ('long','short')
              and s.timeframe in a['required_execution'] and _utc(s.prior_as_of)<_utc(s.signal_at)<=_utc(s.last_closed_at)<=c
              and (s.kind=='NO_BIRTH')==(s.canonical_event_id is None) for s in states)
          and len({s.slot_id for s in states})==len(states),'V2_GENESIS_CONSUMER_CANONICAL_SLOT_SCOPE_INVALID')
    event_ids=[s.canonical_event_id for s in states if s.canonical_event_id is not None]
    active=tuple(sorted(s.canonical_event_id for s in states if s.kind in ('PENDING','CURRENT')))
    terminal=tuple(sorted(s.canonical_event_id for s in states if s.kind=='TERMINAL'))
    _need(len(event_ids)==len(set(event_ids)) and active==p.active_event_ids and terminal==p.terminal_event_ids
          and _digest(sorted([[s.slot_id,s.kind,s.canonical_event_id,s.last_closed_at] for s in states]))==p.event_state_sha256
          and tuple(sorted({s.method for s in states if s.kind=='PENDING'}))==p.pending_methods,
          'V2_GENESIS_CONSUMER_CANONICAL_EVENT_PROOF_MISMATCH')
    for method,inv,candidates in (('PA',ctx.pa_inventory,ctx.pa_candidates),('G',ctx.g_inventory,ctx.g_candidates)):
        _need(type(inv)is CandidateInventory and inv.method==method and inv.instrument_id==p.instrument_id
              and inv.snapshot_id==p.snapshot_id and _utc(inv.cutoff)==c and inv.rules_hash==p.rules_hash
              and inv.evidence_id==p.proof_sha256 and inv.exhaustive_verified is True
              and inv.all_candidates_enumerated is True and inv.point_in_time_revisions_verified is True
              and tuple(inv.candidate_ids)==tuple(x.candidate_id for x in candidates)
              and set(inv.candidate_ids)=={s.canonical_event_id for s in states if s.kind=='CURRENT' and s.method==method}
              and set(inv.covered_timeframes)==set(a['required_execution']) and inv.prefix_digests==p.source_prefix_digests,
              'V2_GENESIS_CONSUMER_CURRENT_ORIGINAL_INVENTORY_MISMATCH')
    proof_check=_digest({'scope':scope,'historical_requirements_sha256':p.complete_slot_requirements_sha256,
        'event_state_sha256':p.event_state_sha256,'freshness_sha256':p.current_freshness_review_sha256,
        'prefix_digests':p.source_prefix_digests,'active':active,'terminal':terminal,
        'pa_candidates':[q.candidate_id for q in ctx.pa_candidates],'g_candidates':[q.candidate_id for q in ctx.g_candidates]})
    _need(proof_check==p.proof_sha256,'V2_GENESIS_CONSUMER_COMPLETE_PROOF_DIGEST_MISMATCH')
    plans=item.formal_plans
    _need(type(plans)is tuple and all(type(q)is dict and q.get('instrument_id')==p.instrument_id and
          q.get('snapshot_id')==p.snapshot_id and q.get('symbol')==a['symbol'] and q.get('method') in ('PA','G')
          and q.get('timeframe') in a['required_execution'] and q.get('synthetic_fixture') is False
          and _utc(q.get('analysis_cutoff'))==c and q.get('event_id') and q.get('path_id') for q in plans),
          'V2_GENESIS_CONSUMER_ORIGINAL_PLAN_SCOPE_MISMATCH')
    ids=[(q['method'],q['event_id'],q['timeframe'],q['path_id']) for q in plans]
    _need(len(ids)==len(set(ids)) and type(item.method_states)is dict and set(item.method_states)=={'pa_status','g_status'}
          and all(v in ('ELIGIBLE','INSUFFICIENT','NO_SIGNAL') for v in item.method_states.values())
          and all(item.method_states[m+'_status']!='NO_SIGNAL' or not any(q['method']==m.upper() for q in plans) for m in ('pa','g')),
          'V2_GENESIS_CONSUMER_ORIGINAL_METHOD_OR_PLAN_INVENTORY_MISMATCH')
    combined=combine_asset({**a,**item.method_states,'pa_analysis_completed':True,'g_analysis_completed':True},plans)
    _need(combined.get('eligible') in (True,False) and all(q.get('eligible') in (True,False) and
          (q.get('eligible') is not True or q.get('formal_path_rr_receipt_verified') is True and
            _utc((q.get('formal_path_rr_evidence')or{}).get('actual_known_at'))==c) for q in combined['plans'])
          and combined==item.asset_decision,'V2_GENESIS_CONSUMER_ORIGINAL_FROZEN_ASSESSMENT_MISMATCH')
    return combined

def rehearse_v2_genesis_rank(frames,asset,*,snapshot_id,cutoff,rules_hash,official_inception_at,market_as_of,synthetic_snapshots,synthetic_gr_requests=None,synthetic_pa_inputs=None,synthetic_gb_requests=None,prior_synthetic_reference=None,synthetic_native_schedule=None):
    """Original end-to-end genesis requirements -> original adapters -> rank.

    All market authority, actual A status and entries remain absent. The
    separately named synthetic outputs are purely program rehearsal.
    """
    base=rehearse_v2_genesis_context_scope(frames,asset,snapshot_id=snapshot_id,cutoff=cutoff,rules_hash=rules_hash,
         official_inception_at=official_inception_at,market_as_of=market_as_of,synthetic_snapshots=synthetic_snapshots,
         synthetic_gr_requests=synthetic_gr_requests,synthetic_pa_inputs=synthetic_pa_inputs,synthetic_gb_requests=synthetic_gb_requests,
         synthetic_native_schedule=synthetic_native_schedule)
    if base.get('status')!='SYNTHETIC_FULL_GENESIS_CONTEXT_SCOPE_REHEARSED_ONLY':return base
    try:
        from src.production.decisions import rank_boards
        from src.production.lifecycle.formal_v2_inventory_state import verify_recomputed_slot_continuity
        l=base['local_candidates']
        verify_recomputed_slot_continuity(base['synthetic_canonical_slot_states'],prior_synthetic_reference,
            lane=l.source_lane,asset=asset['instrument_id'],rules=rules_hash,decision=cutoff,market=market_as_of,
            event_digest=l.event_state_sha256,active=l.active_event_ids,terminal=l.terminal_event_ids)
        a,m,plans,result=_evaluate_original_complete_contexts(frames,asset,snapshot_id,cutoff,
            base['synthetic_contexts'],base['synthetic_pending_methods'],synthetic=True)
        _need(a.get('pool') in ('global','etf','reserve'),'V2_GENESIS_SYNTHETIC_POOL_SCOPE_REQUIRED')
        ranking=rank_boards([result])
        return {**base,'status':'SYNTHETIC_GENESIS_ORIGINAL_ADAPTER_COMBINE_RANK_REHEARSED_ONLY',
                'synthetic_method_states':m,'synthetic_plans':plans,'synthetic_asset_decision':result,
                'synthetic_ranking':ranking,'actual_evaluation':None,'actual_ranking':None,
                'actual_current_inventory_complete':False,'formal_A_board_complete':False,'M5':'LOCKED'}
    except (ValueError,TypeError,KeyError,AttributeError,IndexError,ArithmeticError,sqlite3.Error,OSError) as ex:
        return {**_blocked(str(ex) if type(ex)is ValueError and str(ex).isascii() and str(ex).replace('_','').isalnum() else 'V2_GENESIS_SYNTHETIC_ORIGINAL_RANK_REJECTED'),
                'synthetic_ranking':None,'actual_ranking':None}
