"""Private V2 complete-genesis checkpoints, strictly replay hints, not source.

The only actual writer calls the fixed raw-evidence evaluator in this process.
Unlike V1 this stores canonical slot membership and current geometry, not an
invented historical state-transition log. Every future actual evaluation must
rederive original complete source, slots and clocks before advancing the head.
"""
from contextlib import closing
from dataclasses import asdict
from datetime import date,datetime
import json,sqlite3
from hashlib import sha256
from .formal_current_inventory_state import (_db,_connection,need,iso,canonical,digest,reason,SHA,MAX_BYTES)

SCHEMA='GDT_FORMAL_V2_GENESIS_CHECKPOINT_V1'
ACTUAL='ACTUAL_REVIEW_ONLY'
SYNTHETIC='SYNTHETIC_ONLY'
DDL="""CREATE TABLE IF NOT EXISTS formal_v2_inventory_checkpoint_v1(
 lane TEXT NOT NULL,instrument_id TEXT NOT NULL,decision_at TEXT NOT NULL,
 payload TEXT NOT NULL,payload_sha256 TEXT NOT NULL,PRIMARY KEY(lane,instrument_id,decision_at));
CREATE TABLE IF NOT EXISTS formal_v2_inventory_observation_v1(
 lane TEXT NOT NULL,instrument_id TEXT NOT NULL,decision_at TEXT NOT NULL,
 status TEXT NOT NULL,reason TEXT NOT NULL,retained_head_sha256 TEXT,
 observation_sha256 TEXT PRIMARY KEY);"""

def _json_value(x):
    # Only explicit typed geometry values, never whole request/registry/clock.
    if x is None or type(x) in (str,int,float,bool):return x
    if isinstance(x,(datetime,date)):return x.isoformat()
    if type(x) in (list,tuple):return [_json_value(y) for y in x]
    if type(x)is dict and all(type(k)is str for k in x):return {k:_json_value(v) for k,v in x.items()}
    raise ValueError('V2_STATE_GEOMETRY_VALUE_UNSUPPORTED')

def _semantic(s):
    # Original slot ID includes logical snapshot ID. The reviewed semantic
    # identity below remains comparable across independently rederived days.
    return digest([s['method'],s['timeframe'],s['signal_at'],s['prior_as_of'],s['rule'],s['direction'],s['zone_id'],s['zone_version']])

def _slots(states,*,market,event_digest,active,terminal):
    from src.production.integration.current_v2_genesis_contexts import V2CanonicalSlotState
    from src.production.integration.historical_inventory import _digest
    need(type(states)is tuple and all(type(s)is V2CanonicalSlotState for s in states),'V2_STATE_TYPED_SLOT_REQUIRED')
    need(_digest(sorted([[s.slot_id,s.kind,s.canonical_event_id,s.last_closed_at]for s in states]))==event_digest,'V2_STATE_SLOT_DIGEST_MISMATCH')
    rows={};events=set()
    for s in states:
        d=asdict(s)
        need(s.method in ('PA','G') and s.timeframe in ('D1','H4') and s.kind in ('NO_BIRTH','TERMINAL','PENDING','CURRENT') and
            type(s.rule)is str and bool(s.rule) and type(s.direction)is str and bool(s.direction) and
            all(type(getattr(s,k))is str and bool(getattr(s,k)) for k in ('slot_id','prior_evidence_id','signal_evidence_id')),'V2_STATE_SLOT_SCOPE_UNVERIFIED')
        need(iso(s.prior_as_of)<iso(s.signal_at)<=iso(s.last_closed_at)<=market,'V2_STATE_SLOT_CLOCK_SCOPE')
        need((s.kind=='NO_BIRTH')==(s.canonical_event_id is None),'V2_STATE_SLOT_EVENT_ID_INVALID')
        if s.canonical_event_id is not None:
            need(type(s.canonical_event_id)is str and bool(s.canonical_event_id)and s.canonical_event_id not in events,'V2_STATE_DUPLICATE_CANONICAL_EVENT')
            events.add(s.canonical_event_id)
        for k in ('signal_at','prior_as_of','last_closed_at'):d[k]=iso(d[k])
        d=_json_value(d);key=_semantic(d);need(key not in rows,'V2_STATE_DUPLICATE_SEMANTIC_SLOT')
        rows[key]=d
    need(tuple(sorted(r['canonical_event_id']for r in rows.values()if r['kind']in ('PENDING','CURRENT')))==active and tuple(sorted(r['canonical_event_id']for r in rows.values()if r['kind']=='TERMINAL'))==terminal,'V2_STATE_EVENT_MEMBERSHIP_MISMATCH')
    return rows

def _clock(c):
    from src.production.integration.formal_v2_clock import V2SnapshotClockEvidence
    need(type(c)is V2SnapshotClockEvidence and SHA.fullmatch(c.independently_registered_review_sha256 or ''),'V2_STATE_CURRENT_ORIGINAL_CLOCK_REQUIRED')
    return {'review_sha256':c.independently_registered_review_sha256,'source_snapshot_id':c.source_snapshot_id,'scope':c.registry_scope,'decision_at':iso(c.decision_at)}

def _geometry(ctx,*,synthetic):
    from src.production.integration.runner import VerifiedAssetContexts,PACandidate,GCandidate
    need(type(ctx)is VerifiedAssetContexts,'V2_STATE_TYPED_CONTEXT_REQUIRED')
    out={}
    for c in ctx.pa_candidates:
        need(type(c)is PACandidate and c.candidate_id not in out,'V2_STATE_PA_CONTEXT_INVALID')
        h=c.historical
        d={'method':'PA','direction':c.direction,'pattern':c.pattern_name,'signal_idx':c.signal_idx,'prior_as_of':iso(h.prior_as_of),'signal_as_of':iso(h.signal_as_of),'evidence_reference':h.evidence_reference,
           'zone':asdict(h.zone)if h.zone else None,'parent_zone':asdict(h.parent_zone)if h.parent_zone else None,'obstacles':[asdict(x)for x in h.obstacles]}
        if not synthetic:d['prior_clock']=_clock(h.prior_clock);d['signal_clock']=_clock(h.signal_clock)
        out[c.candidate_id]=_json_value(d)
    for c in ctx.g_candidates:
        need(type(c)is GCandidate and c.candidate_id not in out,'V2_STATE_G_CONTEXT_INVALID')
        r=c.request;z=r.zone;o=r.obstacles
        d={'method':'G','path':r.path,'zone':asdict(z.zone),'zone_proof_id':z.proof_id,'zone_as_of':iso(z.as_of),'zone_prefix_sha256':z.prefix_sha256,'obstacles':[asdict(x)for x in o.obstacles],'obstacle_as_of':iso(o.as_of),'obstacle_proof_id':o.proof_id,'obstacle_prefix_sha256':o.prefix_sha256}
        if not synthetic:d['zone_clock']=_clock(z.clock);d['obstacle_clock']=_clock(o.clock)
        out[c.candidate_id]=_json_value(d)
    return out

def _head(db,lane,asset):
    r=db.execute('SELECT decision_at,payload,payload_sha256 FROM formal_v2_inventory_checkpoint_v1 WHERE lane=? AND instrument_id=? ORDER BY decision_at DESC LIMIT 1',(lane,asset)).fetchone()
    if r is None:return None,None
    p=json.loads(r[1])
    need(canonical(p)==r[1].encode()and sha256(r[1].encode()).hexdigest()==r[2] and p['schema']==SCHEMA and p['lane']==lane and p['instrument_id']==asset and p['decision_at']==r[0],'V2_STATE_HEAD_CORRUPT')
    return p,r[2]

def _observation(db,lane,asset,at,status,why,pin):
    o={'lane':lane,'instrument_id':asset,'decision_at':at,'status':status,'reason':why,'retained_head_sha256':pin}
    db.execute('INSERT OR IGNORE INTO formal_v2_inventory_observation_v1 VALUES(?,?,?,?,?,?,?)',(lane,asset,at,status,why,pin,digest(o)));return o

def _merge(head,new):
    if head is None:return
    need(head['rules_hash']==new['rules_hash'],'V2_STATE_PRIOR_RULES_REVIEW_REQUIRED')
    # Full official-genesis recomputation must still account for *every* old
    # semantic slot, including negative ones. Never auto-retire unknown old
    # events, or advance a terminal event without exact original continuity.
    for key,old in head['slots'].items():
        cur=new['slots'].get(key)
        need(cur is not None,'V2_STATE_PRIOR_SLOT_RECOMPUTATION_REQUIRED')
        need(all(cur[k]==old[k]for k in ('prior_evidence_id','signal_evidence_id','zone_freeze_proof_id','canonical_event_id')),'V2_STATE_ORIGINAL_SLOT_EVIDENCE_CHANGED')
        need(cur['last_closed_at']>=old['last_closed_at'],'V2_STATE_SLOT_CLOCK_REGRESSED')
        allowed={'NO_BIRTH':{'NO_BIRTH'},'TERMINAL':{'TERMINAL'},'CURRENT':{'CURRENT','TERMINAL'},'PENDING':{'PENDING','CURRENT','TERMINAL'}}
        need(cur['kind'] in allowed[old['kind']],'V2_STATE_OLDER_EVENT_REOPENED_OR_REGRESSED')
        if old['kind'] in ('TERMINAL','NO_BIRTH'):
            need(cur['last_closed_at']==old['last_closed_at'],'V2_STATE_TERMINAL_OR_NEGATIVE_CLOCK_REWRITTEN')

def _check_recomputed_reference(reference,*,lane,asset,rules,decision,slots):
    """Compare independently replayed membership, not the prior hash as truth."""
    if reference is None:return
    need(type(reference)is dict and reference.get('current_verified')is False,
         'V2_STATE_PRIOR_REFERENCE_INVALID')
    if reference.get('status')=='V2_STATE_SEED_MISSING':
        need(reference.get('payload')is None,'V2_STATE_PRIOR_REFERENCE_INVALID')
        return
    old=reference.get('payload')
    need(reference.get('status')=='V2_STATE_PRIOR_CHECKPOINT_NEEDS_COMPLETE_INDEPENDENT_RECOMPUTATION'
         and type(old)is dict and digest(old)==reference.get('payload_sha256')
         and old.get('schema')==SCHEMA and old.get('lane')==lane and old.get('instrument_id')==asset
         and old.get('rules_hash')==rules and iso(old['decision_at'])<=iso(decision)
         and type(old.get('slots'))is dict,'V2_STATE_PRIOR_REFERENCE_SCOPE_OR_HASH_INVALID')
    _merge(old,{'rules_hash':rules,'slots':slots})


def verify_recomputed_slot_continuity(states,reference,*,lane,asset,rules,decision,market,event_digest,active,terminal):
    """Shared actual/synthetic post-replay gate; never an authority producer.

    The calling actual path must first reconstruct a complete independently
    verified source context. The explicitly synthetic rehearsal must first
    run all original slot evaluators. This gate validates the same typed
    canonical membership and prior continuity in both paths, returning no
    qualification flag or result that a caller could promote to actual.
    """
    need(lane in (ACTUAL,SYNTHETIC) and type(asset)is str and bool(asset)
         and SHA.fullmatch(rules or '') and iso(market)<=iso(decision),
         'V2_STATE_RECOMPUTED_MEMBERSHIP_SCOPE_INVALID')
    slots=_slots(states,market=iso(market),event_digest=event_digest,active=active,terminal=terminal)
    _check_recomputed_reference(reference,lane=lane,asset=asset,rules=rules,decision=decision,slots=slots)


def verify_recomputed_prior_v2(proof,reference):
    """Actual complete typed recomputation only; prior reference cannot grant it."""
    from src.production.integration.current_v2_genesis_contexts import V2VerifiedGenesisCurrentContexts
    need(type(proof)is V2VerifiedGenesisCurrentContexts and proof.source_lane==ACTUAL,
         'V2_STATE_COMPLETE_ACTUAL_REPLAY_REQUIRED')
    verify_recomputed_slot_continuity(proof.canonical_slot_states,reference,lane=ACTUAL,
        asset=proof.instrument_id,rules=proof.rules_hash,decision=proof.decision_at,market=proof.market_as_of,
        event_digest=proof.event_state_sha256,active=proof.active_event_ids,terminal=proof.terminal_event_ids)


def _save(db,p):
    lane,a,at=p['lane'],p['instrument_id'],p['decision_at'];head,pin=_head(db,lane,a)
    if head:
        if at==head['decision_at']:
            p['prior_checkpoint_sha256']=head['prior_checkpoint_sha256']
            need(digest(p)==pin,'V2_STATE_SAME_DECISION_DIFFERENT_PROOF')
            return _observation(db,lane,a,at,'ALREADY_V2_CHECKPOINTED','EXACT_SAME_RECOMPUTATION',pin)
        need(at>head['decision_at'],'V2_STATE_PRIOR_DECISION_REPLAY_FORBIDDEN')
        _merge(head,p)
    p['prior_checkpoint_sha256']=pin;raw=canonical(p);need(len(raw)<=MAX_BYTES,'V2_STATE_CHECKPOINT_SIZE_LIMIT')
    pin=sha256(raw).hexdigest();db.execute('INSERT INTO formal_v2_inventory_checkpoint_v1 VALUES(?,?,?,?,?)',(lane,a,at,raw.decode(),pin))
    return _observation(db,lane,a,at,'V2_INVENTORY_CHECKPOINTED'if lane==ACTUAL else 'SYNTHETIC_V2_INVENTORY_CHECKPOINTED','INDEPENDENT_RECOMPUTATION_REPLAY_HINTS_ONLY',pin)

def _actual_payload(ev,asset,decision):
    from src.production.integration.current_v2_genesis_contexts import (V2VerifiedGenesisAssetEvaluation,V2VerifiedGenesisCurrentContexts,assess_verified_v2_genesis_evaluation)
    from src.research_simplified.hybrid_personal_formal_a_board import roster_rows
    need(type(ev)is V2VerifiedGenesisAssetEvaluation and type(ev.proof)is V2VerifiedGenesisCurrentContexts,'V2_STATE_TYPED_ACTUAL_EVALUATION_REQUIRED')
    f=ev.proof
    base=next((a for a in roster_rows() if a['instrument_id']==asset['instrument_id']),None)
    need(base is not None,'V2_STATE_ACTUAL_CANONICAL_ASSET_SCOPE')
    assess_verified_v2_genesis_evaluation(ev,base,decision)
    need(f.source_lane==ACTUAL and f.instrument_id==asset['instrument_id']==ev.asset['instrument_id'] and iso(f.decision_at)==decision and iso(f.market_as_of)<=decision and ev.asset_decision.get('eligible') in (True,False),'V2_STATE_ACTUAL_SCOPE_OR_ASSESSMENT')
    pins={k:getattr(f,k)for k in ('rules_hash','official_genesis_review_sha256','complete_slot_requirements_sha256','event_state_sha256','current_freshness_review_sha256','proof_sha256')}
    need(all(SHA.fullmatch(v or '')for v in pins.values()),'V2_STATE_ACTUAL_REVIEW_PINS_INVALID')
    return {'schema':SCHEMA,'lane':ACTUAL,'instrument_id':f.instrument_id,'snapshot_id':f.snapshot_id,'source_snapshot_id':f.source_snapshot_id,'decision_at':decision,'market_as_of':iso(f.market_as_of),**pins,
            'slots':_slots(f.canonical_slot_states,market=iso(f.market_as_of),event_digest=f.event_state_sha256,active=f.active_event_ids,terminal=f.terminal_event_ids),
            'requirement_scope':_json_value(f.requirement_scope),'source_prefix_digests':_json_value(f.source_prefix_digests),'active_event_ids':f.active_event_ids,'terminal_event_ids':f.terminal_event_ids,'current_geometry':_geometry(f.contexts,synthetic=False),'prior_checkpoint_sha256':None,'historical_transition_log_verified':False}

def evaluate_and_checkpoint_v2(path,frames,asset,**actual_evaluator_args):
    """Complete fixed raw evaluator plus single SQLite state checkpoint.

    Returned evaluation is removed on unresolved or state continuity failure.
    No detached result/persisted hash may be supplied in place of raw inputs.
    """
    from src.production.integration.current_v2_genesis_contexts import evaluate_actual_v2_genesis_asset
    a=asset['instrument_id'];at=iso(actual_evaluator_args['cutoff'])
    r=evaluate_actual_v2_genesis_asset(frames,asset,**actual_evaluator_args)
    with _connection(path)as db:
        # _connection starts a transaction; execute DDL individually, avoiding
        # executescript's implicit transaction commit.
        for stmt in DDL.split(';'):
            if stmt.strip():db.execute(stmt)
        try:
            need(r.get('status')=='ACTUAL_V2_GENESIS_ASSET_EVALUATED',r.get('reason','V2_STATE_ACTUAL_RECOMPUTATION_UNKNOWN'))
            o=_save(db,_actual_payload(r.get('actual_evaluation'),asset,at))
        except (ValueError,TypeError,KeyError,AttributeError,OverflowError)as ex:
            _,pin=_head(db,ACTUAL,a);o=_observation(db,ACTUAL,a,at,'V2_STATE_UNKNOWN_PRIOR_PRESERVED',reason(ex),pin)
            return {**r,'status':'BLOCKED','reason':o['reason'],'actual_evaluation':None,'actual_current_inventory_complete':False,'live_inventory_ready':False,'formal_A_board_complete':False,'state_checkpoint':o,'M5':'LOCKED'}
    return {**r,'state_checkpoint':o}

def load_v2_seed_reference(path,asset):
    """Read previous independently evaluated canonical membership, REPLAY ONLY."""
    p=_db(path)
    with closing(sqlite3.connect(p.as_uri()+'?mode=ro',uri=True,timeout=5))as db:
        db.execute('PRAGMA query_only=ON')
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='formal_v2_inventory_checkpoint_v1'").fetchone():return {'status':'V2_STATE_SEED_MISSING','current_verified':False,'payload':None}
        try:head,pin=_head(db,ACTUAL,asset)
        except (ValueError,TypeError,KeyError,sqlite3.Error):return {'status':'V2_STATE_SEED_CORRUPT_OR_UNKNOWN','current_verified':False,'payload':None}
    return {'status':'V2_STATE_PRIOR_CHECKPOINT_NEEDS_COMPLETE_INDEPENDENT_RECOMPUTATION'if head else 'V2_STATE_SEED_MISSING','current_verified':False,'historical_transition_log_verified':False,'payload':head,'payload_sha256':pin}

def rehearse_v2_checkpoint(path,frames,asset,**synthetic_args):
    """Execute exact synthetic genesis replay to same storage, separate lane."""
    from src.production.integration.current_v2_genesis_contexts import rehearse_v2_genesis_context_scope
    a=asset['instrument_id'];at=iso(synthetic_args['cutoff']);market=iso(synthetic_args['market_as_of'])
    r=rehearse_v2_genesis_context_scope(frames,asset,**synthetic_args)
    with _connection(path)as db:
        for stmt in DDL.split(';'):
            if stmt.strip():db.execute(stmt)
        try:
            need(r.get('status')=='SYNTHETIC_FULL_GENESIS_CONTEXT_SCOPE_REHEARSED_ONLY','V2_STATE_SYNTHETIC_RECOMPUTATION_UNKNOWN')
            l=r['local_candidates'];p={'schema':SCHEMA,'lane':SYNTHETIC,'instrument_id':a,'snapshot_id':synthetic_args['snapshot_id'],'decision_at':at,'market_as_of':market,'rules_hash':synthetic_args['rules_hash'],'event_state_sha256':l.event_state_sha256,
                'slots':_slots(r['synthetic_canonical_slot_states'],market=market,event_digest=l.event_state_sha256,active=l.active_event_ids,terminal=l.terminal_event_ids),
                'active_event_ids':l.active_event_ids,'terminal_event_ids':l.terminal_event_ids,'current_geometry':_geometry(r['synthetic_contexts'],synthetic=True),'prior_checkpoint_sha256':None,'historical_transition_log_verified':False}
            return _save(db,p)
        except (ValueError,TypeError,KeyError,AttributeError,OverflowError)as ex:
            _,pin=_head(db,SYNTHETIC,a);return _observation(db,SYNTHETIC,a,at,'SYNTHETIC_V2_STATE_UNKNOWN_PRIOR_PRESERVED',reason(ex),pin)
