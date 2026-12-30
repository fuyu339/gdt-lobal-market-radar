"""Private production execution of independently admitted formal V2 evidence.

The ordinary MID-candidate stream remains separate. This module never turns
scenario quotes, an uploaded result, or a synthetic fixture into actual proof.
Actual path RR is computed by the frozen typed V2 adapter, not supplied by a
packet. Partial formal path evidence is not full strategy/market/A-board proof.
"""
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from collections import Counter
from math import isfinite
import json, re, sqlite3, tempfile
from . import hybrid_simple_backup as backup

MANIFEST_NAME=backup.PREFIX+'formal-v2-input-manifest.json'
TRUST_NAME=backup.PREFIX+'formal-v2-review-pins.json'
CURRENT_TRUST_NAME=backup.PREFIX+'formal-v2-current-inventory-review-pins.json'
ATTENTION_TRUST_NAME=backup.PREFIX+'formal-v2-attention-review-pins.json'
SCHEMA='GDT_PRIVATE_FORMAL_V2_INPUT_MANIFEST_V1'
FOLDER='formal-v2'
PACKET='request.json'
REQUIRED={'source.sqlite','registry.sqlite'}
REQUEST_NAME=re.compile(r'request(?:-[A-Za-z0-9_-]{1,72})?\.json\Z')
ATTENTION_NAME=re.compile(r'attention-[AGR][0-9]{2}\.json\Z')
FRESHNESS_NAME=re.compile(r'freshness-[AGR][0-9]{2}\.json\Z')
NAME=re.compile(r'(?:source\.sqlite|registry\.sqlite|request(?:-[A-Za-z0-9_-]{1,72})?\.json|review-[A-Za-z0-9_-]{1,72}\.json|calendar-[A-Za-z0-9_-]{1,72}\.json|freshness-[AGR][0-9]{2}\.json|attention-[AGR][0-9]{2}\.json)\Z')
REASON=re.compile(r'[A-Z0-9_:,]{1,160}\Z')
UTC=timezone.utc

def _need(ok,reason):
    if not ok:raise ValueError(reason)

def _unique(pairs):
    d={}
    for k,v in pairs:
        _need(k not in d,'FORMAL_V2_DUPLICATE_JSON_KEY');d[k]=v
    return d

def _load(raw):
    _need(type(raw)is bytes and 0<len(raw)<=1024*1024,'FORMAL_V2_MANIFEST_SIZE')
    return json.loads(raw,object_pairs_hook=_unique,parse_constant=lambda _:(_ for _ in ()).throw(ValueError('FORMAL_V2_JSON_CONSTANT')))

def _reason(e):
    msg=str(e)
    return msg if REASON.fullmatch(msg) else 'FORMAL_V2_EVIDENCE_REJECTED:'+type(e).__name__.upper()

def _validate_manifest(raw):
    m=_load(raw)
    _need(type(m)is dict and set(m)=={'schema','files'} and m['schema']==SCHEMA and type(m['files'])is dict,'FORMAL_V2_MANIFEST_SHAPE')
    files=m['files']
    lanes=any(REQUEST_NAME.fullmatch(n) or ATTENTION_NAME.fullmatch(n) for n in files)
    # Pure independently registered formal-source freshness needs no
    # trade packet or role registry. Genesis/Attention/path callers still
    # require their respective existing typed readback/registry proof.
    has_current=any(FRESHNESS_NAME.fullmatch(n) for n in files)
    _need('source.sqlite' in files and (not lanes or REQUIRED<=set(files)) and
          (lanes or has_current) and all(NAME.fullmatch(n) for n in files),'FORMAL_V2_MANIFEST_FILE_SCOPE')
    for info in files.values():
        _need(type(info)is dict and set(info)=={'bytes','sha256','segments'} and type(info['bytes'])is int and info['bytes']>0
              and type(info['sha256'])is str and backup.HEX.fullmatch(info['sha256']) and type(info['segments'])is list and info['segments'],'FORMAL_V2_MANIFEST_FILE')
        total=0
        for part in info['segments']:
            _need(type(part)is list and len(part)==2 and type(part[0])is str and backup.HEX.fullmatch(part[0])
                  and type(part[1])is int and 0<part[1]<=backup.CHUNK,'FORMAL_V2_MANIFEST_SEGMENT')
            total+=part[1]
        _need(total==info['bytes'],'FORMAL_V2_MANIFEST_SIZE')
    return m

@contextmanager
def stage_store(state,store):
    """Read optional evidence from the existing dedicated private store.
    The separately registered trust object is never inferred from the manifest.
    It authorizes nothing by itself; the formal source/registry readback and
    typed actual clock/quote/cost gates must still succeed. No store writes.
    """
    tmp=None
    try:
        names=store.names(MANIFEST_NAME)
        if not names:status='FORMAL_V2_EVIDENCE_NOT_REGISTERED';directory=None
        else:
            _need(names==[MANIFEST_NAME],'FORMAL_V2_MANIFEST_AMBIGUOUS')
            m=_validate_manifest(store.get(MANIFEST_NAME))
            has_paths=any(REQUEST_NAME.fullmatch(n) for n in m['files'])
            has_attention=any(ATTENTION_NAME.fullmatch(n) for n in m['files'])
            has_current=any(FRESHNESS_NAME.fullmatch(n) for n in m['files'])
            # Independent Attention data does not need a trade quote packet.
            # One missing/unavailable registration cannot invalidate the
            # other separately registered lane or authorize it by default.
            def registered(name,present):
                try:
                    if present and store.names(name)==[name]:
                        raw=store.get(name);_load(raw);return raw
                except (ValueError,OSError,TypeError,KeyError,AttributeError,sqlite3.Error):pass
                return None
            trust=registered(TRUST_NAME,has_paths)
            attention_trust=registered(ATTENTION_TRUST_NAME,has_attention)
            current=registered(CURRENT_TRUST_NAME,has_current)
            _need(trust is not None or attention_trust is not None or current is not None,'FORMAL_V2_SEPARATE_REVIEW_PINS_MISSING')
            tmp=tempfile.TemporaryDirectory(prefix='formal-v2-input-',dir=backup.private(Path(state)))
            directory=backup.private(Path(tmp.name))
            for name in sorted(m['files']):backup.reconstruct(store,m,name,directory/name)
            if trust is not None:backup.write(directory/'trust.json',trust)
            if attention_trust is not None:backup.write(directory/'attention-trust.json',attention_trust)
            # Independently registered freshness may be the only lane.
            # Staging bytes is not admission and does not manufacture a path.
            if current is not None:backup.write(directory/'current-inventory-trust.json',current)
            status='FORMAL_V2_INPUT_MATERIALIZED_NOT_ADMITTED'
    except (ValueError,OSError,TypeError,KeyError,AttributeError,sqlite3.Error):
        if tmp is not None:tmp.cleanup();tmp=None
        status='FORMAL_V2_INPUT_UNAVAILABLE_OR_INVALID';directory=None
    try:yield status,directory
    finally:
        if tmp is not None:tmp.cleanup()

def _unknown(status,reason=None):
    return {'schema':'GDT_PRIVATE_FORMAL_V2_DAILY_EXECUTION_V1','status':status,
      'reason':reason or status,'lane':'PRIVATE_CURRENT_PRODUCT','M5':'LOCKED',
      'publication':'BLOCKED_PRIVATE_ONLY','formal_net_RR':'UNKNOWN',
      'formal_path_count':0,'actual_verified_path_count':0,'actual_fully_eligible_path_count':0,'classified_path_counts':{},
      'formal_path_results':[],'formal_market_inventory_complete':False,
      'formal_A_board_complete':False,'actual_latest_market_verified':False}

def _iso(x):
    t=datetime.fromisoformat(str(x).replace('Z','+00:00'))
    _need(t.tzinfo is not None,'FORMAL_V2_DECISION_CLOCK')
    return t.astimezone(UTC)

def _original_decision(ev,result,key,path,*,synthetic):
    """Run the original full decision gate on the same in-process adapter plan.

    The RR receipt is a gate-only proof. This separate result can never turn
    RR>=1.5 alone into eligibility, join unrelated candidates, or rank an
    incomplete market inventory. Keep the underlying RR receipt untouched.
    """
    from src.production.decisions import assess_plan
    from src.production.integration.formal_rr_join import verify_join_for_plan
    kr=result.get('kernel_result')
    default={'status':'FULL_DECISION_UNAVAILABLE','formal_trade_eligible':None,
             'formal_score':None,'synthetic_strategy_eligible':None,'synthetic_strategy_score':None}
    try:
        if ev.strategy=='PA':
            plans=kr.get('observed_plans',()) if isinstance(kr,dict) else ()
        else:
            from src.production.integration.g_adapter import decision_plan_from_g_event
            plans=[decision_plan_from_g_event(e,evidence=kr.evidence) for e in kr.events.values()] if kr is not None else ()
        match=[p for p in plans if p.get('path_id')==key]
        if len(match)!=1:return default
        plan=match[0];r=ev.universe.root
        _need(plan.get('snapshot_id')==r.snapshot_id and plan.get('instrument_id')==r.instrument_id
              and plan.get('timeframe')==r.execution_timeframe,'FORMAL_V2_FULL_DECISION_SCOPE_MISMATCH')
        join=verify_join_for_plan(plan,allow_synthetic=synthetic)
        if join.get('receipt_verified') is not True:return default
        if synthetic:
            _need(plan.get('synthetic_fixture') is True and path.get('formal_net_RR') is None
                  and join.get('synthetic_classification')==path.get('synthetic_classification'),'FORMAL_V2_FULL_DECISION_LANE_MISMATCH')
        else:
            _need(result.get('source_authority_verified') is True and plan.get('synthetic_fixture') is not True
                  and join.get('classification')==path.get('classification')
                  and plan.get('formal_path_rr_evidence',{}).get('receipt_sha256')==path.get('receipt_sha256')
                  and plan.get('event_id')==path.get('event_id'),'FORMAL_V2_FULL_DECISION_LANE_MISMATCH')
        # Actual input asset was independently loaded from approved source by
        # the typed transport. Logical event scope is distinct from the actual
        # current database snapshot; the adapter verified that binding above.
        a={**ev.asset,'snapshot_id':r.snapshot_id}
        decision=assess_plan(a,plan,require_scope=True,allow_synthetic=synthetic)
        if synthetic:
            return {**default,'status':'SYNTHETIC_FULL_DECISION_ONLY',
                    'synthetic_strategy_eligible':decision.get('eligible'),'synthetic_strategy_score':decision.get('score')}
        # Fail closed if the original consumer somehow ceased to agree that
        # this exact path had the verified formal RR receipt.
        if decision.get('formal_path_rr_receipt_verified') is not True:return default
        eligible=decision.get('eligible')
        _need(eligible is None or type(eligible)is bool,'FORMAL_V2_FULL_DECISION_INVALID')
        return {**default,'status':'ACTUAL_FULL_DECISION_AS_OF_ONLY',
                'formal_trade_eligible':eligible,'formal_score':decision.get('score'),'formal_grade':decision.get('grade'),
                'reason_codes':list(decision.get('reasons',()))}
    except (ValueError,TypeError,KeyError,AttributeError,IndexError,ArithmeticError):return default

def execute_materialized(ev,*,assets,analysis_at,synthetic=False):
    """Same production dispatcher for real input and explicit isolated fixture.
    Synthetic results never confer actual formal RR, even if fully computable.
    """
    u=ev.universe;r=u.root
    _need(ev.synthetic is synthetic,'FORMAL_V2_PREPARED_LANE_MISMATCH')
    _need(analysis_at.tzinfo is not None and r.instrument_id in set(assets),'FORMAL_V2_ASSET_OUTSIDE_DAILY_SCOPE')
    decision=ev.as_of if ev.as_of is not None else ev.request.cutoff
    _need(_iso(decision)<=analysis_at,'FORMAL_V2_DECISION_AFTER_DAILY_CUTOFF')
    _need(r.lane==('SYNTHETIC_ONLY' if synthetic else 'ACTUAL_REVIEW_ONLY'),'FORMAL_V2_LANE_MISMATCH')
    strategy=ev.strategy if ev.strategy=='PA' else ev.request.path
    _need(strategy in ('PA','G1','G2','G3','G4'),'FORMAL_V2_UNSUPPORTED_EXECUTION_STRATEGY')
    # PreparedRequest owns exact current source snapshot binding and typed
    # registry lifetime. Both the actual loader and isolated test fixtures use
    # the same dispatcher. No result bytes are accepted from an input packet.
    result=ev.dispatch()
    out=_unknown('FORMAL_V2_EXECUTION_ATTEMPTED','FORMAL_V2_PATH_EVIDENCE_UNAVAILABLE')
    out['source_authority_verified']=result.get('source_authority_verified') is True
    out['kernel_status']=result.get('status','UNKNOWN')
    reason=result.get('reason')
    if type(reason)is str and REASON.fullmatch(reason):out['reason']=reason
    paths=result.get('formal_paths',{})
    _need(isinstance(paths,dict),'FORMAL_V2_KERNEL_RESULT_INVALID')
    from src.collectors.hybrid_personal_catalog import rows as roster_rows
    pool=next((x['pool'] for x in roster_rows() if x['instrument_id']==r.instrument_id),None) if not synthetic else None
    rows=[]
    for key,p in sorted(paths.items()):
        _need(type(p)is dict and isinstance(key,str) and p.get('M5','LOCKED')=='LOCKED','FORMAL_V2_PATH_RESULT_INVALID')
        _need(p.get('instrument_id',r.instrument_id)==r.instrument_id and p.get('snapshot_id',r.snapshot_id)==r.snapshot_id,'FORMAL_V2_PATH_IDENTITY_MISMATCH')
        classification=p.get('classification')
        _need(classification in ('UNKNOWN','QUALIFIED','PROVED_NEGATIVE'),'FORMAL_V2_PATH_CLASSIFICATION')
        q=dict(p)
        if synthetic:
            _need(q.get('formal_net_RR') is None and q.get('formal_rr_pass') is None and classification=='UNKNOWN','FORMAL_V2_SYNTHETIC_AUTHORITY')
        else:
            _need(q.get('synthetic_classification') is None and q.get('synthetic_net_RR') is None,'FORMAL_V2_SYNTHETIC_AUTHORITY')
            if q.get('formal_net_RR') is not None:
                _need(out['source_authority_verified'] and type(q['formal_net_RR']) in (float,int)
                      and isfinite(q['formal_net_RR']),'FORMAL_V2_ACTUAL_AUTHORITY_UNPROVED')
            if classification!='UNKNOWN':
                _need(out['source_authority_verified'] and q.get('formal_net_RR') is not None and
                      q.get('formal_rr_pass') is (classification=='QUALIFIED'),'FORMAL_V2_ACTUAL_AUTHORITY_UNPROVED')
        # Exact decision/run identity is disclosed, not inferred to be the B candidate
        # event ID. No promotion of a path's RR gate into other qualification gates.
        rows.append({'path_id':key,'instrument_id':r.instrument_id,'timeframe':r.execution_timeframe,
          'snapshot_id':r.snapshot_id,'strategy':strategy,'pool':pool,'decision_at':_iso(decision).isoformat(),
          'historical_or_current_as_of_only':True,'evidence':q,'original_decision':_original_decision(ev,result,key,q,synthetic=synthetic)})
    out['formal_path_results']=rows;out['formal_path_count']=len(rows)
    out['classified_path_counts']=dict(Counter(x['evidence']['classification'] for x in rows))
    out['actual_verified_path_count']=sum(x['evidence'].get('formal_net_RR') is not None for x in rows) if not synthetic else 0
    out['actual_fully_eligible_path_count']=sum(x['original_decision'].get('formal_trade_eligible') is True for x in rows) if not synthetic else 0
    if synthetic:
        out['status']='FORMAL_V2_SYNTHETIC_REHEARSAL_ONLY'
        out['lane']='SYNTHETIC_ONLY';out['source_authority_verified']=False
    elif out['actual_verified_path_count']:
        out['status']='FORMAL_V2_VERIFIED_PATHS_PARTIAL'
        out['formal_net_RR']='VERIFIED_PATH_RESULTS_PARTIAL'
    else:out['status']='FORMAL_V2_EVIDENCE_INCOMPLETE_UNKNOWN'
    return out

def evaluate(directory,*,assets,analysis_at,input_status=None):
    """Actual private daily entry. Not having valid full evidence is normal."""
    if directory is None:return _unknown(input_status or 'FORMAL_V2_EVIDENCE_NOT_REGISTERED')
    result=_unknown('FORMAL_V2_EVIDENCE_INCOMPLETE_UNKNOWN')
    try:
        from src.production.integration.formal_v2_transport import load_actual_evidence,private_dir,_read,TRUST_SCHEMA
        root=private_dir(Path(directory))
        trust=_read(root,'trust.json',1024*1024)
        parsed=_load(trust)
        _need(type(parsed)is dict and set(parsed)=={'schema','requests'} and parsed['schema']==TRUST_SCHEMA
              and type(parsed['requests'])is dict and parsed['requests'] and
              all(REQUEST_NAME.fullmatch(n) for n in parsed['requests']),'FORMAL_V2_TRUSTED_REQUESTS_INVALID')
        results=[];reasons=Counter();distinct={};conflicts=set()
        # Independently pinned completion support files are inputs to a
        # typed clock, not additional trade requests or negative candidates.
        support={n for n,v in parsed['requests'].items() if isinstance(v,dict) and isinstance(v.get('reviews'),dict) and set(v['reviews'])=={'completion'}}
        for name in sorted(set(parsed['requests'])-support):
            try:
                with load_actual_evidence(root,name,trust_bytes=trust,analysis_at=analysis_at,assets=set(assets)) as ev:
                    one=execute_materialized(ev,assets=assets,analysis_at=analysis_at,synthetic=False)
            except (ValueError,OSError,TypeError,KeyError,AttributeError,IndexError,ArithmeticError,sqlite3.Error) as e:
                one=_unknown('FORMAL_V2_EVIDENCE_INCOMPLETE_UNKNOWN',_reason(e))
            reasons[one['reason']]+=1
            results.append({'status':one['status'],'reason':one['reason'],'formal_path_count':one['formal_path_count']})
            for row in one['formal_path_results']:
                p=row['evidence']
                # Only independent, same actual path identity may deduplicate.
                # Conflicting receipts are UNKNOWN; no order-dependent winner.
                k=(row['instrument_id'],row['snapshot_id'],row['timeframe'],p.get('event_id'),row['path_id'])
                if k in distinct and distinct[k]!=row:conflicts.add(k)
                else:distinct[k]=row
        paths=[row for k,row in distinct.items() if k not in conflicts]
        result.update(formal_path_results=paths,formal_path_count=len(paths),
            actual_verified_path_count=sum(row['evidence'].get('formal_net_RR') is not None for row in paths),
            actual_fully_eligible_path_count=sum(row['original_decision'].get('formal_trade_eligible') is True for row in paths),
            classified_path_counts=dict(Counter(row['evidence']['classification'] for row in paths)),
            request_count=len(results),completion_support_files=len(support),request_results=results,request_reason_counts=dict(reasons),
            conflicting_path_identity_count=len(conflicts))
        if result['actual_verified_path_count']:
            result.update(status='FORMAL_V2_VERIFIED_PATHS_PARTIAL',reason='FORMAL_V2_VERIFIED_RR_PATHS_NOT_COMPLETE_MARKET_INVENTORY',
                          formal_net_RR='VERIFIED_PATH_RESULTS_PARTIAL')
        return result
    except (ValueError,OSError,TypeError,KeyError,AttributeError,IndexError,ArithmeticError,sqlite3.Error) as e:
        return _unknown('FORMAL_V2_EVIDENCE_INCOMPLETE_UNKNOWN',_reason(e))

def safe_summary(result):
    """Status/count only; no quote, cost, candidate identity, private data hash."""
    return {k:result[k] for k in ('status','formal_net_RR','formal_path_count','actual_verified_path_count',
            'classified_path_counts','actual_fully_eligible_path_count','formal_market_inventory_complete','formal_A_board_complete')}

def main(argv=None):
    """Standalone owner-held actual formal V2 calculation, no cloud or API."""
    import argparse
    from src.collectors import hybrid_personal_collector as collector,hybrid_personal_expansion_rights as rights,hybrid_personal_crypto as crypto
    from src.production.integration.formal_v2_transport import private_dir
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--evidence-dir',required=True,type=Path)
    p.add_argument('--asset',action='append',required=True,choices=tuple(collector.ALLOWED)+tuple(rights.ASSETS)+tuple(crypto.ASSETS))
    p.add_argument('--output',required=True,type=Path,help='New private JSON result; never overwrites.')
    a=p.parse_args(argv)
    try:
        _need(len(set(a.asset))==len(a.asset),'FORMAL_V2_DUPLICATE_ASSET_SCOPE')
        # Do not create directories or files in a public repository or
        # overwrite a prior result. Use a caller-owned existing private folder.
        parent=private_dir(a.output.parent)
        _need(a.output==parent/a.output.name and a.output.suffix=='.json','FORMAL_V2_PRIVATE_OUTPUT')
        result=evaluate(a.evidence_dir,assets=a.asset,analysis_at=datetime.now(UTC))
        backup.write(a.output,backup.canonical(result))
        print(json.dumps({'status':result['status'],'M5':'LOCKED','publication':'BLOCKED_PRIVATE_ONLY'},sort_keys=True))
        return 0 if result['actual_verified_path_count'] else 3
    except (ValueError,OSError,TypeError,KeyError,AttributeError,IndexError,ArithmeticError,sqlite3.Error):
        print(json.dumps({'status':'FORMAL_V2_BLOCKED','M5':'LOCKED','publication':'BLOCKED_PRIVATE_ONLY'},sort_keys=True));return 3

if __name__=='__main__':raise SystemExit(main())
