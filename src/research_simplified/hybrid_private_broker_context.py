"""Optional owner supplied broker context; never a formal source authenticator.

The personal daily product has MID OHLC, not an independently admitted,
first-trigger executable quote or a complete signal-time obstacle archive.
This file checks user-provided scenario parameters and clocks only. No order,
network request, formal eligibility, score or actual cost authority.
"""
from collections import Counter
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
import json,re
from src.collectors import hybrid_twelve_owner as owner
from src.production.costs import (CostBasis,CostComponent,COST_NAMES,DIRECTIONS,
    review_cost_basis,quote_cost_endpoint_verified,rr_metrics)
from .hybrid_conditional_cost_capacity import evaluate

FILENAME='broker-cost-reference.json'
DRIVE_NAME='GDT-production-v1-broker-cost-reference.json'
SCHEMA='GDT_PRIVATE_OWNER_BROKER_REFERENCE_V1'

def _need(v):
    if not v:raise ValueError('OWNER_BROKER_CONTEXT_INVALID')

def _clock(v):
    t=datetime.fromisoformat(v)
    _need(t.tzinfo is not None)
    return t.astimezone(timezone.utc)

def _text(v):
    return isinstance(v,str) and bool(v.strip()) and len(v)<=256

def _unique(pairs):
    result={}
    for key,value in pairs:
        _need(key not in result);result[key]=value
    return result

def load(root,*,now=None):
    """Read solely in an existing private data directory; no network or write."""
    path=Path(root)/FILENAME
    if not path.exists() and not path.is_symlink():return 'OWNER_BROKER_CONTEXT_MISSING',{}
    try:
        owner._private_file(path)
        _need(path.stat().st_size<=1024*1024)
        return parse_reference(path.read_bytes(),now=now)
    except (ValueError,TypeError,KeyError,AttributeError,OverflowError,OSError):
        return 'OWNER_BROKER_CONTEXT_INVALID',{}


def load_store(store,*,now=None):
    """Read the optional owner-maintained scenario packet only from the
    existing dedicated private store. No keys, new vendor calls, publication,
    creation, modification, or inference of formal price/cost authority.
    """
    try:
        names=store.names(DRIVE_NAME)
        if not names:return 'OWNER_BROKER_CONTEXT_MISSING',{}
        _need(names==[DRIVE_NAME])
        return parse_reference(store.get(DRIVE_NAME),now=now)
    except (ValueError,TypeError,KeyError,AttributeError,OverflowError,OSError):
        return 'OWNER_BROKER_CONTEXT_UNAVAILABLE_OR_INVALID',{}


def parse_reference(raw,*,now=None):
    now=now or datetime.now(timezone.utc)
    try:
        _need(type(raw) is bytes and 0<len(raw)<=1024*1024 and now.tzinfo is not None)
        obj=json.loads(raw,object_pairs_hook=_unique)
        _need(set(obj)=={'schema','entries'} and obj['schema']==SCHEMA
              and isinstance(obj['entries'],list) and len(obj['entries'])<=220)
        entries={}
        for e in obj['entries']:
            _need(set(e)=={'instrument_id','direction','broker','evidence_sha256','quote_at',
                           'quote_valid_through','received_at','cost_effective_at','cost_valid_through',
                           'bid','ask','components'})
            inst=e['instrument_id'];direction=e['direction'];broker=e['broker']
            _need(_text(inst) and direction in DIRECTIONS and _text(broker)
                  and re.fullmatch('[0-9a-f]{64}',e['evidence_sha256']) is not None)
            key=(inst,direction)
            _need(key not in entries)
            times=[_clock(e[k]) for k in ('quote_at','quote_valid_through','received_at',
                                        'cost_effective_at','cost_valid_through')]
            q,until,received,effective,valid=times
            _need(q<=received and q<=until and effective<=valid and received<=now)
            if not (q<=now<=until and effective<=now<=valid):
                entries[key]=('OWNER_BROKER_CONTEXT_STALE',None,None,None)
                continue
            bid=e['bid'];ask=e['ask'];side,exit_side=DIRECTIONS[direction]
            price=ask if side=='ask' else bid
            observed=ask-bid
            _need(quote_cost_endpoint_verified(bid,ask,price,side=side,observed_spread=observed))
            components=e['components']
            _need(isinstance(components,dict) and set(components)==COST_NAMES)
            costs={}
            for name,value in components.items():
                _need(isinstance(value,dict) and set(value)=={'win','loss','applicability','evidence'})
                costs[name]=CostComponent(**value)
            # Reference geometry is not executable-side verified. Require
            # a complete non-embedded spread allowance; never infer zero.
            basis=CostBasis(inst,direction,broker,'RESEARCH_ESTIMATE',side,exit_side,False,observed,costs)
            _need(review_cost_basis(basis,instrument_id=inst,direction=direction).status=='ESTIMATED')
            entries[key]=('OWNER_BROKER_CONTEXT_SCENARIO_ONLY',basis,price,sha256(raw).hexdigest())
        return 'OWNER_BROKER_CONTEXT_PARSED',entries
    except (ValueError,TypeError,KeyError,AttributeError,OverflowError,OSError):
        return 'OWNER_BROKER_CONTEXT_INVALID',{}

def apply(detail,context):
    """Only apply costs to the same conservative, already bound scenario."""
    state,entries=context
    instrument=detail.get('instrument_id');direction=detail.get('direction')
    status,basis,current,pin=entries.get((instrument,direction),(
        'OWNER_BROKER_CONTEXT_NO_SCOPE' if state=='OWNER_BROKER_CONTEXT_PARSED' else state,None,None,None))
    row={'status':status,'formal_net_RR':None,'formal_trade_eligible':None,'actual_quote_verified':False,
         'actual_cost_verified':False,'formal_blockers':['FIRST_EXECUTABLE_QUOTE_NOT_AUTHENTICATED',
         'TYPED_COST_SOURCE_AND_CLOCK_NOT_AUTHENTICATED','COMPLETE_FORMAL_OBSTACLE_ARCHIVE_NOT_ADMITTED'],
         'scenario_paths':[],'score_authority':False}
    if basis is not None:
        row['owner_input_sha256']=pin
        for p in evaluate(detail,include_reference_geometry=True):
            geom=p.get('scenario_geometry');rr=None
            if geom and not p['dynamic_recheck_required']:
                m=rr_metrics(direction=direction,plan_entry=geom['entry'],reference_price=geom['entry'],
                             current_price=current,stop=geom['stop'],target=geom['target'],cost_basis=basis)
                rr=m['RR_net'] if m['net_status']=='ESTIMATED' else None
            row['scenario_paths'].append({'path':p['path'],'conditional_net_RR_cost_scenario':rr,
                'conditional_threshold_comparison':None if rr is None else rr>=1.5,
                'formal_net_RR':None,'formal_trade_eligible':None})
    detail['owner_broker_context']=row
    return row
