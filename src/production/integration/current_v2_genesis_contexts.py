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
    official_genesis_review_sha256:str
    complete_slot_requirements_sha256:str
    event_state_sha256:str
    current_freshness_review_sha256:str
    proof_sha256:str
    contexts:object
    active_event_ids:tuple
    terminal_event_ids:tuple
    pending_methods:tuple

def _need(ok,reason):
    if not ok:raise ValueError(reason)
def _blocked(reason):
    return {'status':'BLOCKED','reason':reason,'verified_contexts':None,'initial_active_seed_verified':False,
            'actual_current_inventory_complete':False,'formal_exhaustive':False,'live_inventory_ready':False,
            'formal_A_board_complete':False,'M5':'LOCKED'}

def _current_freshness(frames,request,evidence,cutoff):
    _need(type(evidence)is CurrentFreshnessEvidence and _utc(request.decision_at)==_utc(cutoff),
          'V2_GENESIS_CURRENT_INDEPENDENT_FRESHNESS_REQUIRED')
    fresh=verify_actual_current_freshness(request,evidence)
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

def build_verified_v2_genesis_contexts(frames,asset,*,snapshot_id,cutoff,rules_hash,genesis_request,genesis_evidence,
                                       freshness_evidence,catalog_clocks,slot_inputs=()):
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
            genesis_request=genesis_request,genesis_evidence=genesis_evidence,catalog_clocks=catalog_clocks)
        _need(req.get('status')=='ACTUAL_V2_GENESIS_REQUIREMENTS_VERIFIED' and req.get('requirements_verified')is True
              and req.get('source_authority_verified')is True and req.get('initial_pre_warmup_seed_verified')is True,
              'V2_GENESIS_ACTUAL_COMPLETE_HISTORICAL_REQUIREMENTS_UNVERIFIED')
        _current_freshness(frames,genesis_request,freshness_evidence,cutoff)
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
            _iso(c),_iso(genesis_request.market_as_of),genesis_evidence.independently_registered_sha256,
            req['requirements_sha256'],local.event_state_sha256,freshness_evidence.independently_registered_sha256,
            proof,contexts,local.active_event_ids,local.terminal_event_ids,pending)
        return {'status':'ACTUAL_V2_COMPLETE_GENESIS_CURRENT_CONTEXTS','verified_contexts':full,
            'initial_active_seed_verified':True,'actual_current_inventory_complete':True,'formal_exhaustive':True,
            'live_inventory_ready':True,'formal_A_board_complete':False, # ranking separate
            'M5':'LOCKED'}
    except (ValueError,TypeError,KeyError,AttributeError,IndexError,ArithmeticError,sqlite3.Error,OSError) as ex:
        return _blocked(str(ex) if type(ex)is ValueError and str(ex).isascii() and str(ex).replace('_','').isalnum() else 'V2_GENESIS_CURRENT_CONTEXT_CONTRACT_REJECTED')

def rehearse_v2_genesis_context_scope(frames,asset,*,snapshot_id,cutoff,rules_hash,official_inception_at,market_as_of,synthetic_snapshots,synthetic_gr_requests=None):
    """Same original full-genesis demand/slot assembly, explicitly synthetic."""
    req=rehearse_v2_genesis_requirements(frames,asset,snapshot_id=snapshot_id,cutoff=cutoff,rules_hash=rules_hash,
            official_inception_at=official_inception_at,market_as_of=market_as_of,synthetic_snapshots=synthetic_snapshots)
    if req.get('synthetic_requirements_rehearsed')is not True:return _blocked('V2_GENESIS_SYNTHETIC_REQUIREMENTS_UNVERIFIED')
    review=_rehearse_recomputed_requirements(req,frames,asset,cutoff,synthetic_snapshots,synthetic_gr_requests)
    if review.get('technical_slot_coverage_complete')is not True:return _blocked('V2_GENESIS_SYNTHETIC_SLOT_SCOPE_INCOMPLETE')
    local=review['local_candidates']
    # The same original context constructor is exercised without granting
    # any actual CandidateInventory completeness flag to synthetic input.
    synthetic_contexts=_original_contexts(local,asset,frames,cutoff,local.event_state_sha256,synthetic=True)
    return {'status':'SYNTHETIC_FULL_GENESIS_CONTEXT_SCOPE_REHEARSED_ONLY','local_candidates':local,
            'synthetic_contexts':synthetic_contexts,
            'required_cutoffs':len(req['cutoffs']),'required_slots':review['required_slots'],'known_slots':review['known_slots'],
            'verified_contexts':None,'initial_active_seed_verified':False,'actual_current_inventory_complete':False,
            'formal_exhaustive':False,'live_inventory_ready':False,'formal_A_board_complete':False,'M5':'LOCKED'}

def evaluate_actual_v2_genesis_asset(frames,asset,*,snapshot_id,cutoff,rules_hash,genesis_request,genesis_evidence,
                                      freshness_evidence,catalog_clocks,slot_inputs=()):
    """Executable separate V2 actual asset evaluation through original rules.

    Always reconstruct complete typed contexts from actual evidence in this
    process. No accepting caller-passed context or result. An asset-level
    result is not a complete global/ETF A board or a V1 replay receipt.
    """
    built=build_verified_v2_genesis_contexts(frames,asset,snapshot_id=snapshot_id,cutoff=cutoff,rules_hash=rules_hash,
        genesis_request=genesis_request,genesis_evidence=genesis_evidence,freshness_evidence=freshness_evidence,
        catalog_clocks=catalog_clocks,slot_inputs=slot_inputs)
    if built.get('status')!='ACTUAL_V2_COMPLETE_GENESIS_CURRENT_CONTEXTS':return built
    full=built['verified_contexts']
    try:
        from .runner import PACandidate,GCandidate
        from .pa_adapter import evaluate_pa_adapter
        from .g_adapter import run_g_adapter,decision_plan_from_g_event
        from src.production.decisions import assess_plan,combine_asset
        c=_utc(cutoff);plans=[];a={**asset,'snapshot_id':snapshot_id}
        for candidate in full.contexts.pa_candidates:
            _need(type(candidate)is PACandidate,'V2_GENESIS_ORIGINAL_PA_TYPED_CONTEXT_REQUIRED')
            r=evaluate_pa_adapter(frames,asset,snapshot_id,candidate.signal_idx,candidate.direction,candidate.context,
                  candidate.historical,as_of=c,pattern_name=candidate.pattern_name,synthetic_fixture=False,
                  market_as_of=candidate.market_as_of,quote_archive=candidate.quote_archive,timed_cost=candidate.timed_cost)
            _need(r.get('status')=='RUN','V2_GENESIS_ORIGINAL_PA_CURRENT_RECOMPUTATION_FAILED')
            plans.extend(r['plans'])
        for candidate in full.contexts.g_candidates:
            _need(type(candidate)is GCandidate and candidate.request.synthetic_fixture is False,'V2_GENESIS_ORIGINAL_G_TYPED_CONTEXT_REQUIRED')
            r=run_g_adapter(candidate.request)
            _need(r.status=='COMPLETE' and r.eligible in (True,False),'V2_GENESIS_ORIGINAL_G_CURRENT_RECOMPUTATION_FAILED')
            plans.extend(decision_plan_from_g_event(e,evidence=r.evidence) for e in r.events.values())
        ids=[]
        for p in plans:
            _need(p.get('instrument_id')==asset['instrument_id'] and p.get('snapshot_id')==snapshot_id
                  and p.get('timeframe') in asset['required_execution'] and p.get('symbol')==asset['symbol']
                  and p.get('synthetic_fixture') is False and _utc(p.get('analysis_cutoff'))==c,
                  'V2_GENESIS_CURRENT_FORMAL_PLAN_SCOPE_MISMATCH')
            ids.append((p['method'],p['event_id'],p['timeframe'],p['path_id']))
        _need(len(ids)==len(set(ids)),'V2_GENESIS_DUPLICATE_CURRENT_FORMAL_PLAN')
        assessed=[assess_plan(a,p) for p in plans]
        _need(all(p.get('eligible') in (True,False) for p in assessed),'V2_GENESIS_ORIGINAL_COMPLETE_ASSESSMENT_UNKNOWN')
        _need(all(p.get('eligible') is not True or (p.get('formal_path_rr_receipt_verified') is True
                  and _utc((p.get('formal_path_rr_evidence') or {}).get('actual_known_at'))==c) for p in assessed),
              'V2_GENESIS_ORIGINAL_QUALIFIED_PATH_RECEIPT_NOT_CURRENT')
        method_states={}
        for method in ('PA','G'):
            rr=[p for p in assessed if p['method']==method]
            method_states[method.lower()+'_status']='ELIGIBLE' if any(p['eligible']is True for p in rr) else (
                  'INSUFFICIENT' if rr or method in full.pending_methods else 'NO_SIGNAL')
        result=combine_asset({**a,**method_states,'pa_analysis_completed':True,'g_analysis_completed':True},plans)
        _need(result.get('eligible') in (True,False),'V2_GENESIS_ORIGINAL_COMBINED_ASSESSMENT_UNKNOWN')
        return {'status':'ACTUAL_V2_GENESIS_ASSET_EVALUATED','instrument_id':asset['instrument_id'],'snapshot_id':snapshot_id,
                'method_states':method_states,'formal_plans':plans,'asset_decision':result,'v2_complete_proof_sha256':full.proof_sha256,
                'actual_current_inventory_complete':True,'initial_active_seed_verified':True,'formal_exhaustive':True,
                'live_inventory_ready':True,'formal_A_board_complete':False,'M5':'LOCKED'}
    except (ValueError,TypeError,KeyError,AttributeError,IndexError,ArithmeticError,sqlite3.Error,OSError) as ex:
        return _blocked(str(ex) if type(ex)is ValueError and str(ex).isascii() and str(ex).replace('_','').isalnum() else 'V2_GENESIS_ORIGINAL_EVALUATION_REJECTED')
