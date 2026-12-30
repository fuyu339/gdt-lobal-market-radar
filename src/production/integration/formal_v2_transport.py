"""Private JSON ABI. No JSON OHLC, pickle, imports named by data, or self-pinned actual reviews."""
from contextlib import contextmanager,closing
from dataclasses import dataclass,fields,replace
from hashlib import sha256
import json,math,os,re,sqlite3,stat
from pathlib import Path
import pandas as pd
from src.production.structure import formal_obstacle_v2 as v
from src.production.structure.formal_obstacle_v2_source import ActualAttentionRequest,_approved_current_source,_utc_nested_prefix_receipt
from src.production.structure.registry import ZoneRegistry
from src.production.integration import pa_adapter as pa,g_adapter as g
from src.production.integration.automatic_strategy import QuoteArchiveInput,TimedCostInput
from src.production.costs import CostBasis,CostComponent
from src.production.pa import PAContext,QuoteEvidence as PAQuote,ZoneEvidence,ObstacleEvidence,EntryEvidence,PATargetScope
from src.production.g import FrozenZone,Obstacle,CommonEvidence,QuoteEvidence as GQuote
from src.production.lifecycle.live_quote_path import VerifiedLiveQuotePath

MAX_PACKET=16*1024*1024
MAX_REVIEW=8*1024*1024
PERIODS=set(v.PERIODS)
PACKET_SCHEMA='GDT_PRIVATE_FORMAL_V2_REQUEST_V1'
TRUST_SCHEMA='GDT_PRIVATE_FORMAL_V2_TRUST_V1'
SHA=re.compile(r'[0-9a-f]{64}\Z')
NAME=re.compile(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,100}\.json\Z')
def need(ok,code):
    if not ok:raise ValueError(code)
def _unique(pairs):
    out={}
    for k,x in pairs:
        need(k not in out,'FORMAL_JSON_DUPLICATE_KEY');out[k]=x
    return out
def _valid(x,depth=0):
    need(depth<=40,'FORMAL_JSON_DEPTH')
    if type(x)is dict:
        need(len(x)<=200000,'FORMAL_JSON_SIZE')
        for k,y in x.items():need(type(k)is str,'FORMAL_JSON_KEY');_valid(y,depth+1)
    elif type(x)is list:
        need(len(x)<=500000,'FORMAL_JSON_SIZE')
        for y in x:_valid(y,depth+1)
    else:need(x is None or type(x) in (str,int,bool) or type(x)is float and math.isfinite(x),'FORMAL_JSON_SCALAR')
def _json(raw,limit=MAX_PACKET):
    need(type(raw)is bytes and 0<len(raw)<=limit,'FORMAL_JSON_SIZE')
    x=json.loads(raw,object_pairs_hook=_unique,parse_constant=lambda x:(_ for _ in ()).throw(ValueError('FORMAL_JSON_NONFINITE')));_valid(x);return x
def shape(x,keys):
    need(type(x)is dict and set(x)==set(keys),'FORMAL_JSON_SHAPE');return x
def _tuple(x):
    need(type(x)is list,'FORMAL_JSON_ARRAY')
    return tuple(_tuple(y) if type(y)is list else y for y in x)
def typed(cls,obj,*,nested=None,tuples=(),skip=(),injected=None):
    need(type(obj)is dict,'FORMAL_TYPED_SHAPE')
    f={x.name for x in fields(cls)};injected=injected or {};nested=nested or {}
    need(set(obj)<=f-set(skip)-set(injected),'FORMAL_TYPED_UNKNOWN_FIELD')
    out=dict(obj)
    for k,fn in nested.items():
        if k in out and out[k] is not None:out[k]=fn(out[k])
    for k in tuples:
        if k in out and out[k] is not None:out[k]=_tuple(out[k])
    return cls(**out,**injected)
def seq(fn):
    def parse(a):need(type(a)is list,'FORMAL_TYPED_ARRAY');return tuple(fn(x) for x in a)
    return parse
def mapping(fn):
    def parse(a):need(type(a)is dict,'FORMAL_TYPED_MAP');return {k:fn(x) for k,x in a.items()}
    return parse

def universe(x):
    u=typed(v.Universe,x,nested={
        'root':lambda y:typed(v.Root,y,tuples=('prefix_digests','availability_digests')),
        'methods':seq(lambda y:typed(v.MethodEvidence,y,tuples=('raw_ids','member_ids','exclusion_ids'))),
        'members':seq(lambda y:typed(v.Member,y,tuples=('bounds','reaction_ids'),nested={
            'dynamic':lambda z:typed(v.DynamicProjection,z,tuples=('anchors','projected_bounds')),
            'conversion':lambda z:typed(v.RoleConversionEvidence,z),
            'impulse_origin':lambda z:typed(v.ImpulseOriginEvidence,z,tuples=('two_test_ids',))})),
        'exclusions':seq(lambda y:typed(v.Exclusion,y)),
        'fusions':seq(lambda y:typed(v.Fusion,y,tuples=('member_ids','bounds','ledger')))})
    ok,reason=v.verify(u);need(ok,reason);return u

def _basis(x):return typed(CostBasis,x,nested={'components':mapping(lambda y:typed(CostComponent,y))})
def _tape(x):return typed(VerifiedLiveQuotePath,x,tuples=('rows',))
def _quote_archive(x):
    need(type(x)is dict and 'quotes'in x,'FORMAL_QUOTE_ARCHIVE_REQUIRED');x=dict(x);rows=x.pop('quotes')
    need(type(rows)is list and 0<len(rows)<=500000,'FORMAL_QUOTE_ROWS')
    for r in rows:
        shape(r,('at','bid','ask'));need(type(r['at'])is str and all(type(r[k])in (float,int) and math.isfinite(r[k]) for k in ('bid','ask')) and 0<r['bid']<=r['ask'],'FORMAL_QUOTE_ROW_INVALID')
    index=pd.DatetimeIndex([v._time(r['at']).tz_convert('UTC') for r in rows]);need(index.is_unique and index.is_monotonic_increasing,'FORMAL_QUOTE_ROW_CLOCK')
    frame=pd.DataFrame([{k:r[k] for k in ('bid','ask')}for r in rows],index=index)
    return typed(QuoteArchiveInput,x,injected={'quotes':frame})
def _timed(x):return typed(TimedCostInput,x,nested={'basis':_basis})
def _zone(x):return typed(ZoneEvidence,x,tuples=('evidence_types',))
def _pa_obs(x):return typed(ObstacleEvidence,x)
def _pa_context(x):
    return typed(PAContext,x,tuples=('data_checks',),nested={'quote':lambda y:typed(PAQuote,y),'path_references':mapping(lambda y:typed(EntryEvidence,y)),
             'cost_basis':_basis,'live_quote_path':_tape,'typed_full_quote_path':_tape,
             'scoped_targets':mapping(lambda y:typed(PATargetScope,y,nested={'obstacle':_pa_obs}))})
def _historical(x,prior=None,signal=None):
    return typed(pa.HistoricalPAEvidence,x,nested={'zone':_zone,'parent_zone':_zone,'obstacles':seq(_pa_obs)},injected={'prior_clock':prior,'signal_clock':signal})
def _g_request(x,frames,*,zone_clock=None,obstacle_clock=None,confirmation_clock=None,synthetic=False):
    need(type(x)is dict and type(x.get('frame'))is dict,'FORMAL_G_FRAME_REQUIRED')
    tf=x['frame'].get('timeframe');need(tf in frames,'FORMAL_G_PERIOD_REQUIRED')
    return typed(g.GAdapterInput,x,nested={
        'frame':lambda y:typed(g.ApprovedGFrame,y,injected={'bars':frames[tf]}),
        'zone':lambda y:typed(g.GZoneArchive,y,nested={'zone':lambda z:typed(FrozenZone,z)},injected={'clock':zone_clock}),
        'obstacles':lambda y:typed(g.GObstacleArchive,y,nested={'obstacles':seq(lambda z:typed(Obstacle,z))},injected={'clock':obstacle_clock}),
        'quote':lambda y:typed(g.GQuoteArchive,y,nested={
            'quote':lambda z:typed(GQuote,z,nested={'cost_basis':_basis,'live_quote_path':_tape,'typed_full_quote_path':_tape}),
            'live_quote_path':_tape,'quote_archive':_quote_archive,'timed_cost':_timed},injected={'confirmation_clock':confirmation_clock}),
        'common':lambda y:typed(CommonEvidence,y,tuples=('necessary_checks',))},
        injected={'approved_structure_frames':None if synthetic else frames,'synthetic_fixture':synthetic,'synthetic_scoped_receipt':None})

@dataclass
class PreparedRequest:
    universe:object
    frames:dict
    asset:dict
    strategy:str
    signal_idx:int|None=None
    direction:str|None=None
    context:object=None
    historical:object=None
    request:object=None
    quote_archive:object=None
    timed_cost:object=None
    as_of:object=None
    db_path:Path|None=None
    registry_scope:str|None=None
    current_source_snapshot_id:str|None=None
    synthetic:bool=False
    native_calendar:object|None=None
    def dispatch(self):
        from . import formal_v2_kernels as k
        if self.strategy=='PA':
            fn=k.run_synthetic_pa_v2 if self.synthetic else k.run_pa_v2
            args={} if self.synthetic else {'synthetic':False,'db_path':self.db_path,'registry_scope':self.registry_scope,'current_source_snapshot_id':self.current_source_snapshot_id,'native_calendar':self.native_calendar}
            return fn(self.universe,self.frames,self.asset,self.signal_idx,self.direction,self.context,self.historical,as_of=self.as_of,quote_archive=self.quote_archive,timed_cost=self.timed_cost,**args)
        fn=k.run_synthetic_g_v2 if self.synthetic else k.run_g_v2
        return fn(self.universe,self.frames,self.request,**({} if self.synthetic else {'synthetic':False,'db_path':self.db_path,'registry_scope':self.registry_scope,'current_source_snapshot_id':self.current_source_snapshot_id,'native_calendar':self.native_calendar}))

def _prepare(x,u,frames,asset,clock_objects,*,db=None,scope=None,synthetic=False,native_calendar=None):
    need(x.get('schema')==PACKET_SCHEMA and x.get('lane')==('SYNTHETIC_ONLY' if synthetic else 'ACTUAL_REVIEW_ONLY') and u.root.lane==x['lane'],'FORMAL_REQUEST_LANE')
    need(set(frames)==PERIODS and asset.get('instrument_id')==u.root.instrument_id,'FORMAL_REQUEST_SOURCE_SCOPE')
    common={'schema','lane','strategy','universe','clocks'}
    if not synthetic:common|={'current_source_snapshot_id','market_as_of','analysis_at','registry_scope'}
    if native_calendar is not None and not synthetic:common.add('current_calendar_file')
    if x.get('strategy')=='PA':
        shape(x,common|{'signal_idx','direction','context','historical','as_of','quote_archive','timed_cost'})
        need(type(x['signal_idx'])is int and 0<=x['signal_idx']<len(frames[u.root.execution_timeframe]) and x['direction'] in {'long','short'},'FORMAL_PA_SCOPE')
        q,c=_quote_archive(x['quote_archive']),_timed(x['timed_cost'])
        need(q.evidence_kind==c.basis.evidence_kind==('SYNTHETIC' if synthetic else 'ACTUAL'),'FORMAL_QUOTE_COST_LANE')
        ctx=_pa_context(x['context']);need(ctx.cost_basis is None or ctx.cost_basis.evidence_kind==q.evidence_kind,'FORMAL_QUOTE_COST_LANE')
        h=_historical(x['historical'],clock_objects.get('prior'),clock_objects.get('signal'))
        if not synthetic:need(v._time(x['as_of'])==v._time(x['analysis_at']),'FORMAL_REQUEST_DECISION_CLOCK')
        return PreparedRequest(u,frames,asset,'PA',x['signal_idx'],x['direction'],ctx,h,quote_archive=q,timed_cost=c,as_of=x['as_of'],db_path=db,registry_scope=scope,current_source_snapshot_id=x.get('current_source_snapshot_id'),synthetic=synthetic,native_calendar=native_calendar)
    shape(x,common|{'g_request'});need(x.get('strategy')=='G','FORMAL_STRATEGY_UNKNOWN')
    req=_g_request(x['g_request'],frames,zone_clock=clock_objects.get('zone'),obstacle_clock=clock_objects.get('obstacle'),confirmation_clock=clock_objects.get('confirmation'),synthetic=synthetic)
    if not synthetic:need(v._time(req.cutoff)==v._time(x['analysis_at']) and v._time(req.market_as_of)==v._time(x['market_as_of']),'FORMAL_REQUEST_DECISION_CLOCK')
    q=req.quote;need(q is not None and q.quote_archive is not None and q.timed_cost is not None and q.quote_archive.evidence_kind==q.timed_cost.basis.evidence_kind==('SYNTHETIC' if synthetic else 'ACTUAL'),'FORMAL_QUOTE_COST_LANE')
    need(q.quote.cost_basis is None or q.quote.cost_basis.evidence_kind==q.quote_archive.evidence_kind,'FORMAL_QUOTE_COST_LANE')
    return PreparedRequest(u,frames,asset,'G',request=req,db_path=db,registry_scope=scope,current_source_snapshot_id=x.get('current_source_snapshot_id'),synthetic=synthetic,native_calendar=native_calendar)

def materialize_synthetic(packet,frames,asset):
    x=_json(packet) if type(packet)is bytes else packet
    need(x.get('lane')=='SYNTHETIC_ONLY' and x.get('clocks')=={},'FORMAL_SYNTHETIC_SCOPE')
    return _prepare(x,universe(x['universe']),frames,asset,{},synthetic=True)

def private_dir(root):
    p=Path(root);need(p.is_absolute() and p==p.resolve() and all(not x.is_symlink() for x in (p,*p.parents)),'FORMAL_PRIVATE_PATH')
    st=p.stat();need(stat.S_ISDIR(st.st_mode) and st.st_uid==os.getuid() and stat.S_IMODE(st.st_mode)==0o700,'FORMAL_PRIVATE_DIRECTORY_MODE')
    need(not any((x/'.git').is_file() or ((x/'.git').is_dir() and any((x/'.git').iterdir())) for x in (p,*p.parents)),'FORMAL_PRIVATE_OUTSIDE_REPO');return p

def private_file(root,name):
    need(type(name)is str and Path(name).name==name and name not in ('','.','..'),'FORMAL_PRIVATE_FILENAME')
    p=root/name;st=p.lstat();need(stat.S_ISREG(st.st_mode) and st.st_uid==os.getuid() and st.st_nlink==1 and stat.S_IMODE(st.st_mode)==0o600,'FORMAL_PRIVATE_FILE_MODE');return p

def _read(root,name,limit):
    p=private_file(root,name);need(p.stat().st_size<=limit,'FORMAL_PRIVATE_FILE_SIZE');fd=os.open(p,os.O_RDONLY|os.O_NOFOLLOW)
    with os.fdopen(fd,'rb') as f:
        s=os.fstat(f.fileno());need(stat.S_ISREG(s.st_mode) and s.st_uid==os.getuid() and s.st_nlink==1 and stat.S_IMODE(s.st_mode)==0o600,'FORMAL_PRIVATE_FILE_MODE');raw=f.read(limit+1)
    need(len(raw)<=limit,'FORMAL_PRIVATE_FILE_SIZE');return raw

@contextmanager
def load_actual_evidence(root,packet_name='request.json',*,trust_bytes=None,analysis_at=None,assets=None,raw_state_db=None):
    """Owner-provisioned trust document is separate from the immutable request bundle."""
    root=private_dir(root);need(NAME.fullmatch(packet_name) and packet_name!='trust.json','FORMAL_PRIVATE_PACKET_NAME')
    trust=_json(_read(root,'trust.json',MAX_REVIEW) if trust_bytes is None else trust_bytes,MAX_REVIEW)
    shape(trust,('schema','requests'));need(trust['schema']==TRUST_SCHEMA and type(trust['requests'])is dict,'FORMAL_TRUST_SCHEMA')
    pin=trust['requests'].get(packet_name)
    need(type(pin)is dict and set(pin) in ({'packet_sha256','reviews'},{'packet_sha256','reviews','calendars'}),'FORMAL_TRUST_PIN')
    need(type(pin['reviews'])is dict and SHA.fullmatch(pin['packet_sha256']),'FORMAL_TRUST_PIN')
    raw=_read(root,packet_name,MAX_PACKET);need(sha256(raw).hexdigest()==pin['packet_sha256'],'FORMAL_ACTUAL_PACKET_UNREGISTERED')
    x=_json(raw);need(x.get('schema')==PACKET_SCHEMA and x.get('lane')=='ACTUAL_REVIEW_ONLY','FORMAL_REQUEST_LANE')
    from src.production.structure.formal_obstacle_v2_materialization import parse_completion_reference,resolve_actual_completion
    top_ref=parse_completion_reference(x['universe'])
    u=universe(x['universe']) if top_ref is None else None
    r=u.root if top_ref is None else top_ref
    need(top_ref is not None or r.lane=='ACTUAL_REVIEW_ONLY','FORMAL_REQUEST_LANE')
    market,decision=v._time(x['market_as_of']),v._time(x['analysis_at']);now=pd.Timestamp.now(tz='UTC') if analysis_at is None else v._time(analysis_at)
    need(v._time(r.market_as_of)<=market<=decision<=now,'FORMAL_CURRENT_CLOCK')
    iid=r.instrument_id;need(assets is None or iid in assets,'FORMAL_ASSET_OUTSIDE_RUNTIME_SCOPE')
    db=private_file(root,'source.sqlite');regpath=private_file(root,'registry.sqlite');scope=x['registry_scope'];need(type(scope)is str and scope.strip(),'FORMAL_REGISTRY_SCOPE')
    for p in (db,regpath):
        need(not any(Path(str(p)+s).exists() or Path(str(p)+s).is_symlink() for s in ('-wal','-shm','-journal')),'FORMAL_SOURCE_IMMUTABLE_SIDECAR')
    clocks=x['clocks'];roles={'prior','signal'} if x['strategy']=='PA' else {'zone','obstacle','confirmation'}
    need(type(clocks)is dict and set(clocks)==roles and set(pin['reviews'])==roles,'FORMAL_CLOCK_ROLE_SET')
    # Calendar pins come only from the separate operator trust document. A
    # filename in the request, or hash inside that file, grants no authority.
    native_calendar=None;calendars=pin.get('calendars')
    if calendars is not None:
        from src.production.structure.formal_native_fx_calendar import NativeFXCalendarEvidence
        need(type(calendars)is dict and set(calendars)==roles|{'current'},'FORMAL_NATIVE_CALENDAR_TRUST_SET')
        def calendar(role,name):
            need(type(name)is str and NAME.fullmatch(name) and name not in ('trust.json',packet_name),'FORMAL_NATIVE_CALENDAR_FILENAME')
            cp=calendars[role];need(type(cp)is str and SHA.fullmatch(cp),'FORMAL_NATIVE_CALENDAR_UNREGISTERED')
            cr=_read(root,name,MAX_REVIEW);need(sha256(cr).hexdigest()==cp,'FORMAL_NATIVE_CALENDAR_UNREGISTERED')
            return NativeFXCalendarEvidence(cr,cp)
        native_calendar=calendar('current',x.get('current_calendar_file'))
    else:
        need('current_calendar_file' not in x and all('calendar_file' not in o for o in clocks.values()),'FORMAL_NATIVE_CALENDAR_UNREGISTERED')
    # Existing registry reader's constructor initializes tables. Open exact
    # immutable copy read-only instead, retaining its typed read methods.
    reg=ZoneRegistry.__new__(ZoneRegistry);reg.path=regpath
    with closing(sqlite3.connect(regpath.as_uri()+'?mode=ro',uri=True)) as conn:
        conn.row_factory=sqlite3.Row;conn.execute('PRAGMA query_only=ON');reg.db=conn
        from .formal_v2_clock import V2SnapshotClockEvidence
        clock_objects={}
        for role,o in clocks.items():
            clock_keys={'universe','review_file','decision_at','source_snapshot_id'}
            if native_calendar is not None:clock_keys.add('calendar_file')
            shape(o,clock_keys)
            ref=parse_completion_reference(o['universe']);cu=universe(o['universe']) if ref is None else None
            cr=cu.root if ref is None else ref
            need((ref is not None or cr.lane=='ACTUAL_REVIEW_ONLY') and cr.instrument_id==iid and cr.execution_timeframe==r.execution_timeframe,'FORMAL_CLOCK_SCOPE')
            name=o['review_file'];need(NAME.fullmatch(name) and name not in ('trust.json',packet_name),'FORMAL_REVIEW_FILENAME')
            review=_read(root,name,MAX_REVIEW);rp=pin['reviews'][role];need(type(rp)is str and SHA.fullmatch(rp) and sha256(review).hexdigest()==rp,'FORMAL_CLOCK_REVIEW_UNREGISTERED')
            role_cal=calendar(role,o['calendar_file']) if native_calendar is not None else None
            if ref is not None:
                need(v._time(ref.registry_known_at)<=v._time(o['decision_at'])<=decision,'FORMAL_COMPLETION_CLOCK_SCOPE')
                completed=resolve_actual_completion(root,ref,db_path=db,registry=reg,native_calendar=role_cal,
                    latest_decision_at=o['decision_at'],expected_asset=iid,expected_timeframe=r.execution_timeframe,
                    expected_source_snapshot=o['source_snapshot_id'],expected_registry_scope=scope,
                    expected_review_bytes=review,expected_review_sha256=rp,raw_state_db=raw_state_db)
                cu=completed.universe
            clock_objects[role]=V2SnapshotClockEvidence(cu,db,reg,scope,o['decision_at'],review,rp,o['source_snapshot_id'],role_cal)
        if top_ref is not None:
            # The top-level original strategy signal Universe is exactly the
            # same independently reviewed historical signal/obstacle clock.
            # No second self-declared logical event or source is allowed.
            signal_role='signal' if x['strategy']=='PA' else 'obstacle'
            need(top_ref==parse_completion_reference(clocks[signal_role]['universe']),'FORMAL_COMPLETION_TOP_SIGNAL_REFERENCE_MISMATCH')
            u=clock_objects[signal_role].universe
        query=ActualAttentionRequest(db,x['current_source_snapshot_id'],iid,u.root.execution_timeframe,market,decision)
        frames,source,_=_approved_current_source(query,market,decision,lambda *a,**k:None,**({} if native_calendar is None else {'native_calendar':native_calendar}))
        # Native exact nesting was checked against the independent calendar inside
        # the approved source read. No calendar means original UTC path unchanged.
        need(market==frames[u.root.execution_timeframe].index[-1] and (native_calendar is not None or _utc_nested_prefix_receipt(frames,market,decision,iid,source)['verified'] is True),'FORMAL_SOURCE_NESTING_UNVERIFIED')
        with closing(sqlite3.connect(db.as_uri()+'?mode=ro',uri=True)) as conn:
            row=conn.execute('SELECT metadata_json FROM instruments WHERE snapshot_id=? AND instrument_id=?',(query.snapshot_id,iid)).fetchone();need(row is not None,'FORMAL_CURRENT_ASSET_MISSING');asset=json.loads(row[0])
        yield _prepare(x,u,frames,asset,clock_objects,db=db,scope=scope,native_calendar=native_calendar)
