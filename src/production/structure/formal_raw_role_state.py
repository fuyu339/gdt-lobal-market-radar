"""Private local raw-role observation history, explicitly not formal authority.

Record when this program actually observed an independently computed current
review. Never copy a market or source-availability timestamp into observed_at.
A prior market cutoff reconstructed today is only known at today's observation.
"""
from dataclasses import asdict
from contextlib import closing
import json
import sqlite3
import pandas as pd
from .formal_obstacle_v2 import digest, _sha
from .formal_obstacle_v2_producer import (V2CandidateInputs, produce_actual_v2_role_inputs)
from .registry import ZoneRegistry, _stamp
from src.production.data.storage import _safe_db_path

_SCHEMA="""
PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS raw_observations (
  scope TEXT NOT NULL, observation_id TEXT PRIMARY KEY, observed_at TEXT NOT NULL,
  market_at TEXT NOT NULL, decision_at TEXT NOT NULL,
  payload TEXT NOT NULL, payload_sha TEXT NOT NULL,
  UNIQUE(scope,observed_at));
CREATE TABLE IF NOT EXISTS raw_role_versions (
  scope TEXT NOT NULL, raw_id TEXT NOT NULL, version INTEGER NOT NULL,
  observation_id TEXT NOT NULL REFERENCES raw_observations(observation_id),
  payload TEXT NOT NULL, payload_sha TEXT NOT NULL,
  PRIMARY KEY(scope,raw_id,version));
CREATE TABLE IF NOT EXISTS raw_observation_roles (
  observation_id TEXT NOT NULL REFERENCES raw_observations(observation_id),
  raw_id TEXT NOT NULL, version INTEGER, status TEXT NOT NULL,
  PRIMARY KEY(observation_id,raw_id));
"""
for _table in ('raw_observations','raw_role_versions','raw_observation_roles'):
    for _op in ('UPDATE','DELETE'):
        _SCHEMA+=f"CREATE TRIGGER IF NOT EXISTS {_table}_no_{_op.lower()} BEFORE {_op} ON {_table} BEGIN SELECT RAISE(ABORT,'APPEND_ONLY'); END;\n"

def _json(v):
    return json.dumps(v,sort_keys=True,separators=(',',':'),allow_nan=False)

def _decode(value,sha):
    result=json.loads(value)
    if digest(result)!=sha:raise ValueError('RAW_STATE_HASH_MISMATCH')
    return result

def _scope(inputs,registry_scope):
    r=inputs.root_fields
    return digest([inputs.lane,registry_scope,r['instrument_id'],r['source_id'],r['execution_timeframe'],r['rules_hash']])

def _version_fields(d):
    # Dynamic observation proves the immutable original model separately
    # from changing native projections. No converted or adjunct role grant.
    from .formal_raw_role_auxiliary import dynamic_model_for_draft
    model=dynamic_model_for_draft(d)
    if model is not None:
        return {'raw_id':d.stable_id,'period':d.period,'method':d.method,'role':d.current_role,
                'bounds':None,'created':_stamp(d.raw_created_at),'confirmed':_stamp(d.raw_confirmed_at),
                'reaction_ids':list(d.reaction_ids),'stars_observed':d.stars,'dynamic_model':model,
                'parent_raw_identity':None,'formal_role_ready':False}
    # Stable original horizontal identity only. Ambiguous geometry and
    # unverified dynamic/converted/adjunct candidates stay UNKNOWN.
    if (d.disposition!='VERIFIED_HORIZONTAL' or d.method!='horizontal' or d.current_role not in {'support','resistance'}
            or d.bounds is None or not d.raw_digest or not _sha(d.proof_digest)
            or not d.reaction_ids or len(set(d.reaction_ids))!=len(d.reaction_ids)
            or any((d.dynamic_review_digest,d.conversion_review_digest,d.impulse_review_digest))):
        return None
    return {'raw_id':d.stable_id,'period':d.period,'method':d.method,'role':d.current_role,
            'bounds':list(d.bounds),'created':_stamp(d.raw_created_at),'confirmed':_stamp(d.raw_confirmed_at),
            'reaction_ids':list(d.reaction_ids),'stars_observed':d.stars,
            # Current parent and rating are not established original raw role version.
            'parent_raw_identity':None,'formal_role_ready':False}

def _verified_version(row,scope,raw_id):
    payload=_decode(row['payload'],row['payload_sha'])
    if (row['scope']!=scope or row['raw_id']!=raw_id or payload['role']['raw_id']!=raw_id
            or payload['version']!=row['version'] or payload['observation_id']!=row['observation_id']
            or payload['formal_role_ready'] is not False):raise ValueError('RAW_ROLE_VERSION_BINDING_INVALID')
    return payload

def _origin(db,version,scope,raw_id):
    row=db.execute('SELECT * FROM raw_observations WHERE observation_id=?',(version['observation_id'],)).fetchone()
    if not row or row['scope']!=scope:raise ValueError('RAW_ROLE_ORIGIN_MISSING')
    obs=_decode(row['payload'],row['payload_sha'])
    matches=[x for x in obs['roles'] if x['stable_id']==raw_id]
    link=db.execute('SELECT version,status FROM raw_observation_roles WHERE observation_id=? AND raw_id=?',(row['observation_id'],raw_id)).fetchone()
    if (len(matches)!=1 or not link or link['version']!=version['version'] or link['status']!='OBSERVED_VERSION'
            or digest(matches[0])!=version['role_draft_sha'] or row['observed_at']!=version['observed_at']):
        raise ValueError('RAW_ROLE_ORIGIN_BINDING_INVALID')
    return row['observed_at']

def _history(db,scope,raw_id):
    rows=db.execute('SELECT * FROM raw_role_versions WHERE scope=? AND raw_id=? ORDER BY version',(scope,raw_id)).fetchall()
    out=[];prev=None
    for row in rows:
        v=_verified_version(row,scope,raw_id)
        origin=_origin(db,v,scope,raw_id)
        if v['version']!=len(out)+1 or v['prior_version_sha']!=(None if prev is None else digest(prev)) or (prev and origin<=prev['observed_at']):
            raise ValueError('RAW_ROLE_VERSION_CHAIN_INVALID')
        out.append(v);prev=v
    return out

def _persist(path,inputs,registry_scope,*,observed_at,lane):
    # This private helper is called solely by actual recomputation or
    # deterministic synthetic tests. External JSON is never an entrypoint.
    if type(inputs)is not V2CandidateInputs or inputs.lane!=lane or inputs.status!='PARTIAL_REVIEWED_INPUTS' or inputs.universe is not None or inputs.formal_obstacle_set_verified:
        raise ValueError('INDEPENDENT_PARTIAL_INPUT_REQUIRED')
    if lane not in {'ACTUAL_REVIEW_ONLY','SYNTHETIC_ONLY'}:raise ValueError('INVALID_LANE')
    r=inputs.root_fields
    now=_stamp(pd.Timestamp.now(tz='UTC').floor('us'))
    stamp=_stamp(observed_at);market=_stamp(r['market_as_of']);decision=_stamp(r['decision_at'])
    known=_stamp(r['registry_known_at'])
    if not market<=decision<=known<=stamp<=now:raise ValueError('OBSERVATION_CLOCK_INVALID')
    if lane=='ACTUAL_REVIEW_ONLY' and not r.get('source_id'):raise ValueError('ACTUAL_SOURCE_REQUIRED')
    scope=_scope(inputs,registry_scope)
    roles=[asdict(x) for x in inputs.raw_roles]
    if len({x['stable_id']for x in roles})!=len(roles):raise ValueError('RAW_OBSERVATION_DUPLICATE_ID')
    payload={'schema':'GDT_RAW_ROLE_OBSERVATION_V1','lane':lane,'scope':scope,
             'input_sha':inputs.proof_digest,'root':r,'roles':roles,
             'excluded_ids':sorted(x.raw_id for x in inputs.exclusions),
             'formal_role_ready':False}
    obs_id=digest(payload)
    p=_safe_db_path(path,create=True)
    with closing(sqlite3.connect(p.as_uri()+'?mode=rw',uri=True)) as db:
        db.row_factory=sqlite3.Row;db.executescript(_SCHEMA)
        with db:
            db.execute('BEGIN IMMEDIATE')
            prior=db.execute('SELECT * FROM raw_observations WHERE observation_id=?',(obs_id,)).fetchone()
            if prior:
                if prior['scope']!=scope or _decode(prior['payload'],prior['payload_sha'])!=json.loads(_json(payload)):
                    raise ValueError('RAW_OBSERVATION_ID_CONFLICT')
                return {'status':'ALREADY_OBSERVED','observation_id':obs_id,'observed_at':prior['observed_at'],'formal_role_ready':False}
            last=db.execute('SELECT * FROM raw_observations WHERE scope=? ORDER BY observed_at DESC LIMIT 1',(scope,)).fetchone()
            if last and (stamp<=last['observed_at'] or market<last['market_at'] or decision<last['decision_at']):
                raise ValueError('OBSERVATION_HISTORICAL_REPLAY_REFUSED')
            db.execute('INSERT INTO raw_observations VALUES (?,?,?,?,?,?,?)',(scope,obs_id,stamp,market,decision,_json(payload),digest(payload)))
            count=0;unknown=0
            for d in inputs.raw_roles:
                rf=_version_fields(d)
                if rf is None:
                    version=None;status='UNKNOWN_UNPROVED_RAW_ROLE'
                    w=getattr(d,'auxiliary_witness',None)
                    if (type(w)is dict and w.get('kind') in {'DENSITY_NEUTRAL_SNAPSHOT_ONLY','IMPULSE_COMPLETION_ONLY','FIBONACCI_CONFLUENCE_ONLY','GAP_REVIEW_DIAGNOSTIC_ONLY','INDEPENDENT_CONVERSION_RETEST_ONLY'}
                            and w.get('proof_sha256')==digest({k:v for k,v in w.items() if k!='proof_sha256'})):
                        status='AUXILIARY_EVIDENCE_ONLY'
                else:
                    history=_history(db,scope,d.stable_id)
                    prev=history[-1] if history else None
                    old=prev['role'] if prev else None
                    last_link=(db.execute('SELECT version FROM raw_observation_roles WHERE observation_id=? AND raw_id=?',
                                       (last['observation_id'],d.stable_id)).fetchone() if last else None)
                    # Only identical original raw geometry/identity AND a
                    # set of independently established reactions extending
                    # that prior observation can preserve/increment version.
                    stable_fields=('raw_id','period','method','role','bounds','created','confirmed')
                    if prev and (not last_link or last_link['version']!=prev['version'] or rf.get('dynamic_model')!=old.get('dynamic_model') or any(rf[k]!=old[k] for k in stable_fields) or not set(old['reaction_ids'])<=set(rf['reaction_ids'])):
                        version=None;status='UNKNOWN_RAW_IDENTITY_OR_REACTION_LINEAGE_CHANGED'
                    elif prev and rf==old:
                        version=prev['version'];status='REOBSERVED_EXISTING_VERSION'
                    else:
                        version=len(history)+1;status='OBSERVED_VERSION'
                        v={'version':version,'observation_id':obs_id,'observed_at':stamp,'role':rf,
                           'role_draft_sha':digest(asdict(d)),'prior_version_sha':digest(prev) if prev else None,
                           'formal_role_ready':False}
                        db.execute('INSERT INTO raw_role_versions VALUES (?,?,?,?,?,?)',
                                   (scope,d.stable_id,version,obs_id,_json(v),digest(v)))
                    if version is not None:count+=1
                if version is None:unknown+=1
                db.execute('INSERT INTO raw_observation_roles VALUES (?,?,?,?)',(obs_id,d.stable_id,version,status))
            return {'status':'OBSERVED_PARTIAL_RAW_ROLES','observation_id':obs_id,'observed_at':stamp,
                    'versioned_roles':count,'unknown_roles':unknown,'formal_role_ready':False}

def observe_actual_raw_roles(path,request,*,registry,registry_scope,logical_snapshot_id,registry_known_at,native_calendar=None):
    """Production entry. Reads source itself, takes actual local observation clock."""
    result=produce_actual_v2_role_inputs(request,registry=registry,registry_scope=registry_scope,
              logical_snapshot_id=logical_snapshot_id,registry_known_at=registry_known_at,native_calendar=native_calendar)
    if result.status!='PARTIAL_REVIEWED_INPUTS':
        return {'status':'NOT_RUN','reason':result.reason,'formal_role_ready':False}
    try:
        return _persist(path,result,registry_scope,observed_at=pd.Timestamp.now(tz='UTC').floor('us'),lane='ACTUAL_REVIEW_ONLY')
    except (ValueError,KeyError,TypeError,OSError,sqlite3.Error) as ex:
        return {'status':'UNKNOWN','reason':str(ex).split(':',1)[0],'formal_role_ready':False}

def read_raw_role_observation(path,observation_id,raw_id,*,known_by):
    """Read exact observation and full local version chain. No self-authority."""
    p=_safe_db_path(path,create=False)
    if p is None:return {'status':'NOT_RUN','formal_role_ready':False}
    with closing(sqlite3.connect(p.as_uri()+'?mode=ro',uri=True)) as db:
        db.row_factory=sqlite3.Row
        row=db.execute('SELECT * FROM raw_observations WHERE observation_id=?',(observation_id,)).fetchone()
        if row is None or row['observed_at']>_stamp(known_by):
            return {'status':'UNKNOWN_AT_REQUESTED_CLOCK','formal_role_ready':False}
        payload=_decode(row['payload'],row['payload_sha'])
        if digest(payload)!=observation_id or payload['scope']!=row['scope'] or payload['formal_role_ready'] is not False:
            raise ValueError('RAW_OBSERVATION_BINDING_INVALID')
        roles=[x for x in payload['roles'] if x['stable_id']==raw_id]
        link=db.execute('SELECT * FROM raw_observation_roles WHERE observation_id=? AND raw_id=?',(observation_id,raw_id)).fetchone()
        if not link or len(roles)!=1:return {'status':'UNKNOWN_AT_OBSERVATION','formal_role_ready':False}
        if link['version'] is None:
            w=roles[0].get('auxiliary_witness')
            if link['status']=='AUXILIARY_EVIDENCE_ONLY' and type(w)is dict and w.get('proof_sha256')==digest({k:v for k,v in w.items() if k!='proof_sha256'}):
                return {'status':'LOCAL_AUXILIARY_OBSERVATION_ONLY','lane':payload['lane'],'observed_at':row['observed_at'],
                        'reviewed_raw':roles[0],'version':None,'formal_role_ready':False}
            return {'status':'UNKNOWN_AT_OBSERVATION','formal_role_ready':False}
        versions=_history(db,row['scope'],raw_id)
        if not 1<=link['version']<=len(versions):raise ValueError('RAW_ROLE_VERSION_MISSING')
        v=versions[link['version']-1]
        if v['observed_at']>row['observed_at'] or v['role_draft_sha']!=digest(roles[0]) and link['status']=='OBSERVED_VERSION':
            raise ValueError('RAW_ROLE_OBSERVATION_VERSION_MISMATCH')
        # An exact replay of the current known role may bind different review proof
        # bytes (new cutoff), but cannot change the observed version's role.
        if _version_fields(type('Draft',(),roles[0])())!=v['role']:
            raise ValueError('RAW_ROLE_REOBSERVATION_MISMATCH')
        return {'status':'LOCAL_RAW_ROLE_OBSERVATION_RECONCILED','lane':payload['lane'],
                'observed_at':row['observed_at'],'first_version_observed_at':v['observed_at'],
                'version':v['version'],'version_origin_sha':digest(v),'role':v['role'],
                'reviewed_raw':roles[0],'formal_role_ready':False}
