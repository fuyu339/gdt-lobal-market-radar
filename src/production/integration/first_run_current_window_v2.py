"""§30.7 first-run bounded CURRENT A scientific review candidate, disabled.

The original rules distinguish historical lifecycle recovery from CURRENT
formal qualification. This optional offline verifier proposes a bounded
current-window interpretation when independently verified previous archives
are absent. It neither clears any older historical state nor creates a full
formal CandidateInventory. User and independent scientific approval of this
interpretation are still required; no ordinary runtime activation path.
"""
from dataclasses import dataclass
from hashlib import sha256
from contextlib import closing
import json,re,sqlite3
from .historical_inventory import _digest,_iso,_utc
from .historical_inventory_v2 import enumerate_actual_v2_requirements
from .current_inventory_contexts import _audit_recomputed_actual_requirements,_assemble_local_candidate_scope
from .formal_v2_clock import V2SnapshotClockEvidence
from .pa_adapter import historical_prefix_digests
from src.production.structure.formal_replay import _availability_digests
from src.production.structure.formal_current_freshness import CurrentFreshnessEvidence,verify_actual_current_freshness,parse_registered
from src.production.structure.formal_obstacle_v2_source import ActualAttentionRequest
from src.production.lifecycle import DEFAULT_TTL
from src.production.lifecycle.formal_current_inventory_state import _db

SCHEMA='GDT_V2_BOUNDED_FIRST_RUN_CURRENT_REVIEW_CANDIDATE_V1'
INTERPRETATION='SECTION_30_7_BOUNDED_CURRENT_ELIGIBILITY_NOT_HISTORICAL_COMPLETENESS'
PERIODS={'MN','W1','D1','H4'}
SHA=re.compile(r'[a-f0-9]{64}\Z')
MAX_BYTES=1024*1024
ARCHIVE_SCHEMA="GDT_V2_FIRST_RUN_INDEPENDENT_ARCHIVE_SEARCH_REVIEW_V1"
ARCHIVE_SCOPES={"OWNER_LOCAL_FORMAL_STATE","OWNER_PRIVATE_DAILY_BACKUPS","OWNER_PRIOR_FORMAL_ARCHIVE_EXPORTS"}

@dataclass(frozen=True)
class FirstRunWindowReviewEvidence:
    raw:bytes
    independently_registered_sha256:str

@dataclass(frozen=True)
class FirstRunArchiveSearchEvidence:
    raw:bytes
    independently_registered_sha256:str

def _need(ok,reason):
    if not ok:raise ValueError(reason)
def _blocked(reason):
    return {'status':'BLOCKED','reason':reason,'actual_current_window_review_verified':False,'source_authority_verified':False,
            'current_window_implementation_candidate':False,'historical_state':'OLDER_UNKNOWN_OR_ORIGINAL_PRESERVED',
            'historical_exhaustive':False,'initial_active_seed_verified':False,'actual_current_inventory_complete':False,
            'formal_A_board_complete':False,'live_inventory_ready':False,'production_activation_allowed':False,
            'actual_ranking':None,'M5':'LOCKED'}

def frozen_current_horizons():
    """Closed execution-bar upper bounds for a currently qualifying original origin.

    PA+ is an enhancement, not a new signal origin: PA formal score still
    requires <6 from original signal. G5/G6 are B/Attention, not independent
    original formal A paths. G-R first touch has a separate 12-bar frozen
    role wait; G-B can be frozen before this window indefinitely, but its
    *breakout* is the original eligibility origin. An old role/geometry
    therefore requires exact independently rederived first-touch/breakout
    history, even if the original signal itself lies in the 30-bar window.
    """
    a=DEFAULT_TTL
    _need(tuple(a[k]for k in ('G_WATCH','PA_WAIT_ENTRY','PA_PLUS_WAIT_CONFIRM','GR_WAIT_CONFIRM','GB_WAIT_RETEST','CONFIRMED'))==(12,3,3,3,6,6),
          'FIRST_RUN_FROZEN_HORIZON_RULES_CHANGED')
    return {'PA':a['CONFIRMED'],'G1':a['GR_WAIT_CONFIRM']+a['CONFIRMED'],'G2':a['GR_WAIT_CONFIRM']+a['CONFIRMED'],
            'G3':a['GB_WAIT_RETEST']+a['CONFIRMED'],'G4':a['GB_WAIT_RETEST']+a['CONFIRMED'],
            'GR_ROLE_FREEZE_TO_LAST_POSSIBLE_TRACKING_BOUND':a['G_WATCH']+a['GR_WAIT_CONFIRM']+a['CONFIRMED'],
            'GB_ROLE_FREEZE_TO_BREAKOUT':'UNBOUNDED_ROLE_AGE_REQUIRES_ORIGINAL_FIRST_BREAKOUT_PROOF',
            'PA_PLUS_NEW_ELIGIBILITY_ORIGIN':False,'G5_G6_FORMAL_A_INDEPENDENT_ORIGIN':False}

def _horizon_receipt(frames,asset,req):
    """Verify exact 30 signal roots and preceding two clocks; no historical emptiness."""
    horizons=frozen_current_horizons();out={}
    _need(set(frames)==PERIODS and bool(asset.get('required_execution')),'FIRST_RUN_FOUR_PERIOD_SCOPE_REQUIRED')
    scopes=req['cutoffs']
    for tf in sorted(asset['required_execution']):
        f=frames[tf];idx=f.index
        _need(len(idx)>=32 and idx.is_unique and idx.is_monotonic_increasing and f.is_closed.eq(True).all(),
              'FIRST_RUN_EXACT_CLOSED_EXECUTION_WINDOW_REQUIRED')
        scope=[x['as_of'] for x in scopes if x['timeframe']==tf]
        _need(scope==[_iso(t)for t in idx[-30:]],'FIRST_RUN_EXACT_30_ORIGINAL_SIGNAL_ROOTS_REQUIRED')
        # Old origin age>=30 cannot qualify now (but may have unknown historic
        # state). Prior catalog roots at -32 and -31 support two-bar PA.
        minimum_older_age=30
        bounds={p:{'first_noncurrent_closed_age':horizons[p],
            'earliest_possible_current_origin':_iso(idx[-horizons[p]]),
            'older_than_replayed_window_current_excluded_only':minimum_older_age>=horizons[p]}
            for p in ('PA','G1','G2','G3','G4')}
        _need(all(x['older_than_replayed_window_current_excluded_only'] for x in bounds.values()),'FIRST_RUN_CURRENT_HORIZON_EXCEEDS_REPLAY')
        out[tf]={'minimum_older_origin_age':minimum_older_age,'first_signal_at':scope[0],'last_signal_at':scope[-1],
                 'two_prior_catalogs':[_iso(t)for t in idx[-32:-30]],'current_path_bounds':bounds}
    _need(len(scopes)==30*len(out),'FIRST_RUN_EXTRA_OR_MISSING_EXECUTION_ROOTS')
    return {'interpretation':INTERPRETATION,'native_bounds':horizons,'execution_windows':out,
            'older_historical_status':'NOT_RESOLVED_BY_CURRENT_HORIZON','earlier_zone_versions_require_independent_original_replay':True}

def inspect_private_archive_state(path,instrument_id):
    """Read only exact private current store, do not create/delete/reinitialize.

    Missing heads alone never prove actual global archive absence. The
    independent review must also cover all owner-retained prior archives and
    backups; a known successful observation without a head is a blocker.
    """
    p=_db(path);out={}
    specs=(('formal_inventory_checkpoint_v1','formal_inventory_observation_v1','PRIVATE_CURRENT_PRODUCT',
            ('FORMAL_EVENT_INVENTORY_CHECKPOINTED','ALREADY_CHECKPOINTED')),
           ('formal_v2_inventory_checkpoint_v1','formal_v2_inventory_observation_v1','ACTUAL_REVIEW_ONLY',
            ('V2_INVENTORY_CHECKPOINTED','ALREADY_V2_CHECKPOINTED')))
    with closing(sqlite3.connect(p.as_uri()+'?mode=ro',uri=True,timeout=5)) as db:
        db.execute('PRAGMA query_only=ON');db.execute('BEGIN')
        for cp,ob,lane,success in specs:
            present=lambda t:db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",(t,)).fetchone() is not None
            count=db.execute(f'SELECT count(*) FROM {cp} WHERE lane=? AND instrument_id=?',(lane,instrument_id)).fetchone()[0] if present(cp) else 0
            statuses=dict(db.execute(f'SELECT status,count(*) FROM {ob} WHERE lane=? AND instrument_id=? GROUP BY status',
                     (lane,instrument_id)).fetchall()) if present(ob) else {}
            out[cp]={'checkpoint_table_present':present(cp),'observation_table_present':present(ob),
                     'actual_checkpoint_count':count,'actual_observation_status_counts':statuses}
            _need(count==0 and not any(statuses.get(k,0) for k in success),'FIRST_RUN_PRECEDING_ACTUAL_ARCHIVE_OR_SUCCESS_OBSERVATION_PRESENT')
    return {'instrument_id':instrument_id,'private_store':'daily-runs.sqlite','receipt':out,
            'receipt_sha256':_digest({'instrument_id':instrument_id,'receipt':out}),
            'global_archive_absence_verified':False}

def _unique(pairs):
    out={}
    for k,v in pairs:_need(k not in out,'FIRST_RUN_DUPLICATE_REVIEW_KEY');out[k]=v
    return out
def _parse(e):
    _need(type(e)is FirstRunWindowReviewEvidence and type(e.raw)is bytes and 0<len(e.raw)<=MAX_BYTES
          and isinstance(e.independently_registered_sha256,str) and SHA.fullmatch(e.independently_registered_sha256)
          and sha256(e.raw).hexdigest()==e.independently_registered_sha256,'FIRST_RUN_INDEPENDENT_REVIEW_REGISTRATION_REQUIRED')
    d=json.loads(e.raw,object_pairs_hook=_unique)
    keys={'schema','interpretation','instrument_id','snapshot_id','source_snapshot_id','source_id','decision_at','market_as_of','rules_hash',
          'source_freshness_review_sha256','source_prefix_digests','source_availability_digests','native_calendar_sha256',
          'local_archive_observation_sha256','independent_archive_search_evidence_sha256','independent_archive_search_reference',
          'independent_scientific_review_reference','complete_requirements_sha256','horizon_review_sha256'}
    _need(type(d)is dict and set(d)==keys and d['schema']==SCHEMA and d['interpretation']==INTERPRETATION,
          'FIRST_RUN_EXACT_REVIEW_CANDIDATE_SCOPE_REQUIRED')
    for k in ('rules_hash','source_freshness_review_sha256','local_archive_observation_sha256',
              'independent_archive_search_evidence_sha256','complete_requirements_sha256','horizon_review_sha256'):
        _need(type(d[k])is str and SHA.fullmatch(d[k]),'FIRST_RUN_REVIEW_DIGEST_INVALID')
    for k in ('independent_archive_search_reference','independent_scientific_review_reference'):
        v=d[k];_need(type(v)is str and 0<len(v.strip())<=512 and not v.upper().startswith(('SYNTHETIC','MOCK','FIXTURE')),
                     'FIRST_RUN_INDEPENDENT_REVIEW_REFERENCE_REQUIRED')
    return d

def _archive_review(e,review,archive,cutoff):
    """Exact separately registered independent archive search receipt.

    The local program can validate the receipt and actual local absence,
    not personally observe every owner backup. This is review material only,
    never a new authority or a complete historical active seed proof.
    """
    _need(type(e)is FirstRunArchiveSearchEvidence and type(e.raw)is bytes and 0<len(e.raw)<=MAX_BYTES
          and isinstance(e.independently_registered_sha256,str) and SHA.fullmatch(e.independently_registered_sha256)
          and sha256(e.raw).hexdigest()==e.independently_registered_sha256==review['independent_archive_search_evidence_sha256'],
          'FIRST_RUN_INDEPENDENT_ARCHIVE_SEARCH_REGISTRATION_REQUIRED')
    d=json.loads(e.raw,object_pairs_hook=_unique)
    keys={'schema','instrument_id','rules_hash','reviewed_at','local_archive_observation_sha256',
          'independent_review_reference','searched_sources','prior_archive_found','unresolved_searches'}
    _need(type(d)is dict and set(d)==keys and d['schema']==ARCHIVE_SCHEMA
          and d['instrument_id']==review['instrument_id']==archive['instrument_id']
          and d['rules_hash']==review['rules_hash'] and _utc(d['reviewed_at'])==_utc(cutoff)
          and d['local_archive_observation_sha256']==archive['receipt_sha256']
          and d['independent_review_reference']==review['independent_archive_search_reference']
          and d['prior_archive_found']is False and d['unresolved_searches']==[],
          'FIRST_RUN_INDEPENDENT_ARCHIVE_SEARCH_SCOPE_OR_PRIOR_STATE_UNRESOLVED')
    sources=d['searched_sources']
    _need(type(sources)is dict and set(sources)==ARCHIVE_SCOPES and all(
        type(v)is str and 0<len(v.strip())<=512 and not v.upper().startswith(('SYNTHETIC','MOCK','FIXTURE')) for v in sources.values()),
        'FIRST_RUN_INDEPENDENT_ARCHIVE_SEARCH_SOURCE_REFERENCES_REQUIRED')
    return {'archive_search_review_sha256':e.independently_registered_sha256,
            'registered_review_reports_no_prior_archive':True,'global_archive_absence_verified':False}

def inspect_actual_bounded_first_run_window(frames,asset,*,snapshot_id,cutoff,rules_hash,source_request,
                    freshness_evidence,review_evidence,catalog_clocks,private_state_db,slot_inputs=(),native_calendar=None,archive_search_evidence=None):
    """Recompute the *review candidate* only, NOT production A authority.

    Input review must be independently registered out of band by the operator;
    this function never writes pins or creates source permissions. No runtime
    caller admits it: even a successful exact review-side calculation is
    deliberately returned as REVIEW_REQUIRED with all formal-completion flags
    false. Any future activation requires separate scientific decision and
    production acceptance, not a switch/bool in this API.
    """
    try:
        from src.production.__main__ import rule_hash
        d=_parse(review_evidence);c=_utc(cutoff)
        _need(type(source_request)is ActualAttentionRequest and type(freshness_evidence)is CurrentFreshnessEvidence
              and rules_hash==rule_hash() and c is not None and _utc(source_request.decision_at)==c
              and source_request.instrument_id==asset['instrument_id']==d['instrument_id']
              and source_request.snapshot_id==d['source_snapshot_id'] and snapshot_id==d['snapshot_id']
              and d['rules_hash']==rules_hash and _utc(d['decision_at'])==c
              and _utc(d['market_as_of'])==_utc(source_request.market_as_of),'FIRST_RUN_ACTUAL_SOURCE_OR_CURRENT_SCOPE_MISMATCH')
        fresh=verify_actual_current_freshness(source_request,freshness_evidence,native_calendar=native_calendar)
        _need(fresh.get('source_authority_verified')is True and fresh.get('actual_latest_market_verified')is True,
              'FIRST_RUN_ACTUAL_LEGAL_LATEST_SOURCE_UNVERIFIED')
        r=parse_registered(freshness_evidence);market=_utc(source_request.market_as_of)
        _need(d['source_freshness_review_sha256']==freshness_evidence.independently_registered_sha256
              and d['source_id']==r['source_id'] and d['native_calendar_sha256']==r['historical_calendar_sha256']
              and d['source_prefix_digests']==r['source_prefix_digests']==historical_prefix_digests(frames,market)
              and d['source_availability_digests']==r['source_availability_digests']==_availability_digests(frames,market,c),
              'FIRST_RUN_ACTUAL_REVIEW_SOURCE_BYTES_OR_CALENDAR_MISMATCH')
        archive=inspect_private_archive_state(private_state_db,asset['instrument_id'])
        _need(archive['receipt_sha256']==d['local_archive_observation_sha256'],'FIRST_RUN_LOCAL_ARCHIVE_STATE_REVIEW_CHANGED')
        archive_review=_archive_review(archive_search_evidence,d,archive,c)
        req=enumerate_actual_v2_requirements(frames,asset,snapshot_id=snapshot_id,cutoff=c,rules_hash=rules_hash,catalog_clocks=catalog_clocks)
        _need(req.get('requirements_verified')is True and req.get('actual_source_verified')is True
              and req.get('requirements_sha256')==d['complete_requirements_sha256'],'FIRST_RUN_COMPLETE_ACTUAL_32_CLOCKS_UNVERIFIED')
        horizon=_horizon_receipt(frames,asset,req)
        _need(_digest(horizon)==d['horizon_review_sha256'],'FIRST_RUN_HORIZON_INDEPENDENT_REVIEW_MISMATCH')
        coverage=_audit_recomputed_actual_requirements(req,frames,asset,c,catalog_clocks,slot_inputs)
        _need(coverage.get('technical_slot_coverage_complete')is True and coverage.get('actual_source_verified')is True,
              'FIRST_RUN_COMPLETE_ORIGINAL_SLOT_LIFECYCLE_UNVERIFIED')
        local=_assemble_local_candidate_scope(coverage,frames,asset,c,synthetic=False)
        return {**_blocked('FORMAL_SCIENTIFIC_INTERPRETATION_AND_FIRST_RUN_AUTHORIZATION_REQUIRED'),
            'status':'BOUNDED_ACTUAL_CURRENT_WINDOW_REVIEW_CANDIDATE_ONLY','source_authority_verified':True,
            'actual_current_window_review_verified':True,'current_window_implementation_candidate':True,
            'actual_current_original_slot_coverage_verified':True,'current_typed_candidates_for_review_only':local,
            'required_slots':coverage['required_slots'],'known_slots':coverage['known_slots'],
            'horizon_receipt':horizon,'local_archive_receipt':archive,
            'independent_archive_search_review':archive_review,
            'independent_archive_reference_registered_not_global_absence_proof':True,'review_sha256':review_evidence.independently_registered_sha256}
    except (ValueError,TypeError,KeyError,AttributeError,IndexError,ArithmeticError,sqlite3.Error,OSError) as ex:
        msg=str(ex);return _blocked(msg if type(ex)is ValueError and re.fullmatch(r'[A-Z0-9_]+',msg) else 'FIRST_RUN_REVIEW_CANDIDATE_UNVERIFIED')

def rehearse_bounded_current_window(frames,asset,*,snapshot_id,cutoff,rules_hash,synthetic_snapshots,synthetic_gr_requests=None):
    """Same original 30-bar slot/typed math + horizon, explicit synthetic only."""
    try:
        from .historical_inventory_v2 import rehearse_v2_requirements
        from .current_inventory_contexts import _rehearse_recomputed_requirements
        from .current_v2_genesis_contexts import _original_contexts,_evaluate_original_complete_contexts
        from src.production.decisions import rank_boards
        req=rehearse_v2_requirements(frames,asset,snapshot_id=snapshot_id,cutoff=cutoff,rules_hash=rules_hash,synthetic_snapshots=synthetic_snapshots)
        _need(req.get('synthetic_requirements_rehearsed')is True,'FIRST_RUN_SYNTHETIC_EXACT_32_CLOCKS_UNVERIFIED')
        horizon=_horizon_receipt(frames,asset,req)
        coverage=_rehearse_recomputed_requirements(req,frames,asset,cutoff,synthetic_snapshots,synthetic_gr_requests)
        _need(coverage.get('technical_slot_coverage_complete')is True,'FIRST_RUN_SYNTHETIC_COMPLETE_SLOT_SCOPE_UNVERIFIED')
        local=coverage['local_candidates']
        ctx=_original_contexts(local,asset,frames,cutoff,local.event_state_sha256,synthetic=True)
        by={s.slot_id:s for s in req['slots']}
        pending=tuple(sorted({by[r['slot_id']].method for r in coverage['rows'] if r['kind']=='PENDING'}))
        _,methods,plans,combined=_evaluate_original_complete_contexts(frames,asset,snapshot_id,cutoff,ctx,pending,synthetic=True)
        return {**_blocked('FORMAL_SCIENTIFIC_INTERPRETATION_AND_FIRST_RUN_AUTHORIZATION_REQUIRED'),
            'status':'SYNTHETIC_BOUNDED_CURRENT_WINDOW_REVIEW_REHEARSED_ONLY','horizon_receipt':horizon,
            'required_slots':coverage['required_slots'],'known_slots':coverage['known_slots'],'synthetic_method_states':methods,
            'synthetic_plans':plans,'synthetic_ranking':rank_boards([combined]),'synthetic_window_review_rehearsed':True}
    except (ValueError,TypeError,KeyError,AttributeError,IndexError,ArithmeticError,sqlite3.Error,OSError) as ex:
        msg=str(ex);return _blocked(msg if type(ex)is ValueError and re.fullmatch(r'[A-Z0-9_]+',msg) else 'FIRST_RUN_SYNTHETIC_REVIEW_UNVERIFIED')
