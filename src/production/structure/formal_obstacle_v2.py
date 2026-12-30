"""Separate V2 seven-method obstacle transport; never upgrades a V1 receipt.

This verifier establishes internal evidence completeness, not provenance. Real
registry/source authentication and the existing strict formal strategy adapter
remain mandatory. Synthetic output cannot become a formal trade decision.
"""
from dataclasses import asdict, dataclass
from hashlib import sha256
import json
from math import isfinite,isclose
import pandas as pd
from src.production.pa import ObstacleEvidence, _target, _rr
from src.production.g import Obstacle, _first_obstacle

METHODS=("horizontal","density","impulse_origin","trendline","channel","gap","fibonacci")
PERIODS=("MN","W1","D1","H4")
ADJUNCTS={"impulse_origin","fibonacci"}

def digest(value):
    return sha256(json.dumps(value,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()

def _sha(v):
    return isinstance(v,str) and len(v)==64 and all(c in "0123456789abcdef" for c in v)

def _time(v):
    t=pd.Timestamp(v)
    if pd.isna(t) or t.tzinfo is None:raise ValueError("CLOCK_NOT_AWARE")
    return t

def _bounds(v):
    return len(v)==2 and all(type(x) in (float,int) and isfinite(x) for x in v) and 0<v[0]<=v[1]

@dataclass(frozen=True)
class Root:
    snapshot_id:str
    instrument_id:str
    execution_timeframe:str
    market_as_of:str
    decision_at:str
    actual_verified_at:str
    registry_known_at:str
    registry_batch_id:str
    rules_hash:str
    prefix_digests:tuple
    availability_digests:tuple
    audit_digest:str
    lane:str="SYNTHETIC_ONLY"

@dataclass(frozen=True)
class DynamicProjection:
    # Axis is original bar-close index, not elapsed wall time or resampled index.
    anchors:tuple # (index, UTC close, value)
    slope:float
    intercept_lower:float
    intercept_upper:float
    projected_idx:int
    projected_at:str
    projected_bounds:tuple
    raw_model_digest:str
    model_version:int
    expiry_at:str
    recognition:dict|None=None # original independent role-audit anchor contract, no signer

    def valid(self,root,bounds,method=None):
        if len(self.anchors)<2 or type(self.projected_idx) is not int or self.model_version<1:return False
        idxs=tuple(a[0] for a in self.anchors)
        times=tuple(_time(a[1]) for a in self.anchors)
        vals=tuple(a[2] for a in self.anchors)
        if any(type(i) is not int or i<0 or i>self.projected_idx for i in idxs):return False
        if list(idxs)!=sorted(set(idxs)) or list(times)!=sorted(set(times)):return False
        if any(t>_time(root.market_as_of) for t in times):return False
        if _time(self.projected_at)!=_time(root.market_as_of) or _time(self.expiry_at)<_time(root.market_as_of):return False
        if any(not isfinite(x) for x in (*vals,self.slope,self.intercept_lower,self.intercept_upper)):return False
        if self.recognition is None:
            if method=="channel" and root.lane=="ACTUAL_REVIEW_ONLY":return False
            if any(not (min(self.intercept_lower,self.intercept_upper)-1e-9<=v-self.slope*i<=max(self.intercept_lower,self.intercept_upper)+1e-9) for i,v in zip(idxs,vals)):return False
            model_inputs=[self.anchors,self.slope,self.intercept_lower,self.intercept_upper,self.model_version]
        else:
            # The independently reconstructed recognition distinguishes base
            # pivots from the opposite channel edge and the third tested pivot.
            # Do not require them all to lie exactly on the projected edge.
            raw=dict(self.recognition);pin=raw.pop("recognition_sha256",None)
            if not _sha(pin) or digest(raw)!=pin or raw["method"]!=method:return False
            ar=tuple(raw["anchor_time_price_confirmations"])
            if len(ar)!=(3 if method=="trendline" else 5) or tuple((x[1],x[2],x[3])for x in ar)!=self.anchors:return False
            if any(_time(x[4])>_time(root.market_as_of) for x in ar):return False
            if raw.get("actual_publication_verified")is not False or raw.get("formal_role_or_version_verified")is not False:return False
            slope=(vals[1]-vals[0])/(idxs[1]-idxs[0]);base=vals[0]-slope*idxs[0]
            shift=0. if method=="trendline" else sum(vals[j]-(base+slope*idxs[j])for j in (3,4))/2
            close=lambda a,b:isclose(a,b,rel_tol=1e-12,abs_tol=1e-12)
            if not all((close(self.slope,slope),close(raw["slope_per_period"],slope),close(raw["parallel_offset"],shift),
                        close(self.intercept_lower,base+shift),close(self.intercept_upper,base+shift))):return False
            model_inputs=[self.anchors,self.slope,self.intercept_lower,self.intercept_upper,self.model_version,pin]
        predicted=(self.intercept_lower+self.slope*self.projected_idx,self.intercept_upper+self.slope*self.projected_idx)
        return (_bounds(predicted) and self.projected_bounds==bounds
            and all(isclose(a,b,rel_tol=1e-12,abs_tol=1e-12)for a,b in zip(bounds,predicted))
            and self.raw_model_digest==digest(model_inputs))

@dataclass(frozen=True)
class RoleConversionEvidence:
    original_role:str
    retest_event_id:str
    retest_at:str
    independent_role_audit_digest:str

@dataclass(frozen=True)
class ImpulseOriginEvidence:
    # Strict §13.2 evidence transport, never formal signer itself.
    definition_sha256:str
    completion_digest:str
    independent_position_digest:str
    two_test_ids:tuple

@dataclass(frozen=True)
class Member:
    stable_id:str
    version:int
    method:str
    period:str
    role:str
    active:bool
    created_at:str
    confirmed_at:str
    known_at:str
    bounds:tuple
    role_proof_digest:str
    reaction_ids:tuple
    stars:float|None
    parent_id:str|None=None
    causal_linkage_digest:str|None=None
    dynamic:DynamicProjection|None=None
    conversion:RoleConversionEvidence|None=None
    impulse_origin:ImpulseOriginEvidence|None=None

@dataclass(frozen=True)
class Exclusion:
    raw_id:str
    period:str
    method:str
    reason:str
    proof_digest:str

@dataclass(frozen=True)
class MethodEvidence:
    period:str
    method:str
    raw_set_digest:str
    review_set_digest:str
    review_reference:str
    disposition:str
    raw_ids:tuple
    member_ids:tuple
    exclusion_ids:tuple

@dataclass(frozen=True)
class Fusion:
    fused_id:str
    member_ids:tuple
    bounds:tuple
    role:str
    fused_members_digest:str
    boundary_proof_digest:str
    ledger:tuple # exact non-duplicated union of independent reaction IDs
    stars:float|None=None

@dataclass(frozen=True)
class Universe:
    root:Root
    methods:tuple[MethodEvidence,...]
    members:tuple[Member,...]
    exclusions:tuple[Exclusion,...]
    fusions:tuple[Fusion,...]

    @property
    def proof_digest(self):
        return digest(asdict(self))

def verify(universe):
    """Fail closed on missing inventory, unknown role or any incomplete mapping."""
    try:
        u=universe;r=u.root
        if r.execution_timeframe not in PERIODS or r.lane not in {"SYNTHETIC_ONLY","ACTUAL_REVIEW_ONLY"} or not all((r.snapshot_id,r.instrument_id,r.registry_batch_id)):return False,"ROOT_INVALID"
        if not _time(r.market_as_of)<=_time(r.decision_at)<=_time(r.actual_verified_at)<=_time(r.registry_known_at):return False,"ROOT_CLOCK_INVALID"
        for values in (r.prefix_digests,r.availability_digests):
            if len(values)!=4 or set(dict(values))!=set(PERIODS) or not all(_sha(v) for _,v in values):return False,"PREFIX_BINDING_INVALID"
        if not all(_sha(v) for v in (r.rules_hash,r.audit_digest)):return False,"ROOT_DIGEST_INVALID"
        members={x.stable_id:x for x in u.members};exclusions={x.raw_id:x for x in u.exclusions}
        if len(members)!=len(u.members) or len(exclusions)!=len(u.exclusions) or set(members)&set(exclusions):return False,"RAW_IDENTITY_DUPLICATE"
        if len(u.methods)!=28 or {(x.period,x.method)for x in u.methods}!={(p,m)for p in PERIODS for m in METHODS}:return False,"METHOD_INVENTORY_INCOMPLETE"
        used=set()
        for row in u.methods:
            raw=set(row.raw_ids);mi=set(row.member_ids);ei=set(row.exclusion_ids)
            if row.disposition not in {"AUDITED_EMPTY","COMPLETE_VERIFIED_SET"}:return False,"METHOD_UNRESOLVED"
            if len(raw)!=len(row.raw_ids) or len(mi)!=len(row.member_ids) or len(ei)!=len(row.exclusion_ids) or mi&ei or raw!=mi|ei or raw&used:return False,"RAW_PARTITION_INVALID"
            if (row.disposition=="AUDITED_EMPTY")!= (not raw):return False,"EMPTY_DISPOSITION_INVALID"
            if not _sha(row.review_reference) or row.raw_set_digest!=digest(sorted(raw)):return False,"RAW_DIGEST_INVALID"
            if not mi<=set(members) or not ei<=set(exclusions):return False,"MEMBER_OR_EXCLUSION_MISSING"
            objs=[asdict(members[i])for i in sorted(mi)]+[asdict(exclusions[i])for i in sorted(ei)]
            if row.review_set_digest!=digest(objs) or any((x["period"],x["method"])!=(row.period,row.method) for x in objs):return False,"METHOD_REVIEW_BINDING_INVALID"
            used|=raw
        if used!=set(members)|set(exclusions):return False,"UNACCOUNTED_RAW_MEMBER"
        for x in u.exclusions:
            if not x.reason or not _sha(x.proof_digest):return False,"EXCLUSION_UNPROVED"
        for x in u.members:
            if (not x.stable_id or type(x.version)is not int or x.version<1 or x.active is not True or x.role not in {"support","resistance","both"}
                or not _bounds(x.bounds) or not _sha(x.role_proof_digest) or not x.reaction_ids or len(set(x.reaction_ids))!=len(x.reaction_ids)
                or not _time(x.created_at)<=_time(x.confirmed_at)<=_time(r.market_as_of)
                or not _time(x.confirmed_at)<=_time(x.known_at)<=_time(r.decision_at)):return False,"MEMBER_ROLE_OR_CLOCK_UNPROVED"
            if x.method=="horizontal" and x.conversion is None and (type(x.stars) not in (float,int) or not isfinite(x.stars) or not 0<=x.stars<=5):return False,"HORIZONTAL_STAR_UNPROVED"
            if x.conversion is not None:
                c=x.conversion
                if (type(c)is not RoleConversionEvidence or x.method!="horizontal" or c.original_role not in {"support","resistance"} or x.role not in {"support","resistance"} or x.role==c.original_role or not c.retest_event_id or c.retest_event_id in x.reaction_ids or not _sha(c.independent_role_audit_digest)
                    or not _time(x.created_at)<=_time(x.confirmed_at)<=_time(c.retest_at)<=min(_time(r.market_as_of),_time(x.known_at))):
                    return False,"ROLE_CONVERSION_RETEST_UNPROVED"
                if x.stars is not None and (type(x.stars) not in (float,int) or not isfinite(x.stars) or not 0<=x.stars<=5):return False,"CONVERTED_ROLE_STAR_INVALID"
            if x.impulse_origin is not None:
                j=x.impulse_origin
                if (type(j)is not ImpulseOriginEvidence or x.method!="impulse_origin" or x.role not in {"support","resistance"} or j.definition_sha256!="5c1b000f7b3da422a1ab0ea4d5e075153ff8f932e970ce34ee9ccb2cdf78d983" or not _sha(j.completion_digest) or not _sha(j.independent_position_digest) or len(j.two_test_ids)!=2 or len(set(j.two_test_ids))!=2 or not set(j.two_test_ids)<=set(x.reaction_ids)):
                    return False,"IMPULSE_ORIGIN_TWO_TESTS_UNPROVED"
            if x.parent_id is not None and (x.parent_id==x.stable_id or x.parent_id not in members or not _sha(x.causal_linkage_digest)):return False,"PARENT_UNPROVED"
            if x.method in {"trendline","channel"}:
                if x.dynamic is None or not x.dynamic.valid(r,x.bounds,x.method):return False,"DYNAMIC_PROJECTION_UNPROVED"
            elif x.dynamic is not None:return False,"UNEXPECTED_DYNAMIC_MODEL"
        fused=set();fused_ids=set()
        for f in u.fusions:
            ids=set(f.member_ids)
            if len(ids)<2 or len(ids)!=len(f.member_ids) or ids&fused or not ids<=set(members) or not f.fused_id or f.fused_id in fused_ids|set(members):return False,"FUSION_IDENTITY_INVALID"
            mm=[members[i] for i in sorted(ids)]
            reactions=tuple(j for x in mm for j in x.reaction_ids)
            if len(reactions)!=len(set(reactions)) or set(reactions)!=set(f.ledger) or len(set(f.ledger))!=len(f.ledger):return False,"FUSION_REACTION_OVERLAP_OR_MISSING"
            if any(x.role!=f.role for x in mm) or len({x.period for x in mm})!=1 or not any(x.method not in ADJUNCTS for x in mm):return False,"FUSION_ROLE_UNPROVED"
            if not _bounds(f.bounds) or f.bounds!=(min(x.bounds[0]for x in mm),max(x.bounds[1]for x in mm)) or f.fused_members_digest!=digest([asdict(x)for x in mm]) or not _sha(f.boundary_proof_digest):return False,"FUSION_BOUNDARY_UNPROVED"
            if f.stars is not None and (type(f.stars)not in (int,float) or not isfinite(f.stars) or not 0<=f.stars<=5):return False,"FUSION_STAR_UNPROVED"
            fused|=ids;fused_ids.add(f.fused_id)
        if any(x.method in ADJUNCTS and x.stable_id not in fused and not (x.method=="impulse_origin" and x.impulse_origin is not None) for x in u.members):return False,"ADJUNCT_WITHOUT_PRIMARY"
        # Reactions may not form independent scores twice across surviving roles.
        ledger=tuple(j for x in u.members for j in x.reaction_ids)+tuple(x.conversion.retest_event_id for x in u.members if x.conversion is not None)
        if len(ledger)!=len(set(ledger)):return False,"INDEPENDENT_REACTION_REUSE"
        return True,"TYPED_UNIVERSE_COMPLETE_REVIEW_ONLY"
    except (TypeError,ValueError,KeyError,AttributeError,OverflowError):
        return False,"EVIDENCE_MALFORMED"

def _rows(u):
    """Single frozen Chapter 29.1 mapping used by both strategy transports."""
    mm={x.stable_id:x for x in u.members}
    fused={i for f in u.fusions for i in f.member_ids}
    for x in u.members:
        if x.stable_id not in fused and x.method not in ADJUNCTS:
            role_confirmed=x.conversion.retest_at if x.conversion is not None else x.confirmed_at
            role_created=x.conversion.retest_at if x.conversion is not None else x.created_at
            yield (x.stable_id,x.bounds,x.role,x.stars,"role_conversion" if x.conversion is not None else x.method,role_confirmed,role_created)
    for f in u.fusions:
        children=[mm[i]for i in f.member_ids]
        kind="role_conversion" if any(x.conversion is not None for x in children) else next(m for m in ("density","trendline","channel","gap","horizontal")if any(x.method==m for x in children))
        yield (f.fused_id,f.bounds,f.role,f.stars,kind,
               max((x.conversion.retest_at if x.conversion is not None else x.confirmed_at for x in children),key=_time),
               max((x.conversion.retest_at if x.conversion is not None else x.created_at for x in children),key=_time))

@dataclass(frozen=True)
class Path:
    path_id:str
    universe_digest:str
    strategy:str
    direction:str
    origin_id:str
    projection_at:str
    signal_idx:int
    entry:float
    stop:float
    atr:float
    buffer:float
    protection_digest:str
    search_origin:float|None=None
    search_origin_kind:str|None=None
    event_id:str|None=None

def evaluate_path(u,p):
    """Calculate directional reference path through frozen PA/G obstacle search.
    No actual quote/cost or external registry trust is inferred here."""
    out={"path_id":p.path_id,"M5":"LOCKED","formal_net_RR":None,"formal_rr_pass":None,
         "reference_net_RR":None,"gross_RR":None,"obstacle_id":None,"target":None,
         "formal_trade_eligible":None,"actual_fill":None,"universe_verified":False}
    ok,reason=verify(u)
    if not ok:return {**out,"reason":reason}
    try:
        anchor=p.entry if p.search_origin is None else p.search_origin
        if type(anchor)not in (float,int) or not isfinite(anchor) or anchor<=0:return {**out,"reason":"PATH_ANCHOR_INVALID"}
        expected_kind="FROZEN_SIGNAL_CLOSE" if p.strategy!="PA" or p.path_id=="E1" else "FROZEN_PLANNED_ENTRY"
        if (p.search_origin is None)!=(p.search_origin_kind is None) or (p.search_origin_kind is not None and p.search_origin_kind!=expected_kind):return {**out,"reason":"PATH_ANCHOR_KIND_INVALID"}
        if (not p.path_id or p.universe_digest!=u.proof_digest or p.strategy not in {"PA","G1","G2","G3","G4","G5","G6"}
            or p.direction not in {"long","short"} or _time(p.projection_at)!=_time(u.root.market_as_of)
            or type(p.signal_idx)is not int or p.signal_idx<0 or not _sha(p.protection_digest)
            or not all(type(v) in (float,int) and isfinite(v) and v>0 for v in (p.entry,p.stop,p.atr))
            or type(p.buffer)not in (float,int) or not isfinite(p.buffer) or p.buffer<0):return {**out,"reason":"PATH_BINDING_INVALID"}
        rows=list(_rows(u))
        origin=next((x for x in rows if x[0]==p.origin_id),None)
        if origin is None:
            # §13.2 origin-only: admit the explicitly typed two-test fixture
            # as A, never add it to the Chapter29 target obstacle archive.
            j=next((x for x in u.members if x.stable_id==p.origin_id and x.method=="impulse_origin" and x.impulse_origin is not None),None)
            if j is None or any(j.stable_id in f.member_ids for f in u.fusions):return {**out,"reason":"ORIGIN_MISSING_OR_FUSED"}
            if u.root.lane!="SYNTHETIC_ONLY":return {**out,"reason":"V2_ACTUAL_IMPULSE_ORIGIN_ROLE_UNPROVED"}
            if j.role!=("support" if p.direction=="long" else "resistance"):return {**out,"reason":"ORIGIN_ROLE_DIRECTION_MISMATCH"}
        if (p.direction=="long" and not p.stop<p.entry) or (p.direction=="short" and not p.stop>p.entry):return {**out,"reason":"PROTECTION_DIRECTION_INVALID"}
        if p.strategy=="PA":
            obs=[ObstacleEvidence(i,*b,r,confirmed,created,True,True,s,"support_resistance" if k=="horizontal" else k)for i,b,r,s,k,confirmed,created in rows]
            nearest,state=_target(obs,p.direction,anchor,p.atr,p.projection_at,p.origin_id,complete=True)
            oid=nearest.obstacle_id if nearest else None
            target=(nearest.lower-p.buffer if p.direction=="long" else nearest.upper+p.buffer)if nearest else None
            reason="PA_FROZEN_FIRST_OBSTACLE_REFERENCE" if nearest else "PA_NO_PROVED_TARGET"
        else:
            from types import SimpleNamespace
            obs=[Obstacle(i,*b,r,s,k,True,p.signal_idx,True)for i,b,r,s,k,_,_ in rows]
            target,oid,state,reason=_first_obstacle(obs,SimpleNamespace(zone_id=p.origin_id),p.direction,p.signal_idx,anchor,p.atr,p.buffer,True)
        rr=_rr(p.entry,p.stop,target,p.direction)if target is not None else None
        return {**out,"reason":reason,"path_sha256":digest(asdict(p)),"universe_verified":True,
                "obstacle_id":oid,"target":target,"gross_RR":rr,"path_entry":p.entry,"path_stop":p.stop,"path_direction":p.direction,"search_origin":anchor,"source_authority_verified":False}
    except (ValueError,TypeError,AttributeError,OverflowError):
        return {**out,"reason":"PATH_EVIDENCE_MALFORMED"}

def inspect_independent_audits(review,fusion_audit):
    """Bind existing independently reconstructed geometry and fusion inputs.

    These actual review types explicitly do not establish historical registry
    time, complete formal roles or quote/cost. Preserve their exact hashes and
    unresolved raw members rather than promote reviewed geometry to formal.
    """
    from .reviewer import IndependentStructureReview
    from .full_fusion_audit import _hash
    result={"schema":"FORMAL_OBSTACLE_V2_ACTUAL_INPUT_INVENTORY","status":"UNKNOWN",
            "formal_obstacle_set_verified":False,"formal_net_RR":None,"M5":"LOCKED"}
    try:
        if type(review)is not IndependentStructureReview or not review.proof_bound():return {**result,"reason":"INDEPENDENT_REVIEW_UNBOUND"}
        f=dict(fusion_audit);stored=f.pop("proof_sha256",None)
        if (stored!=_hash(f) or f["review_sha256"]!=review.proof_digest or f["prefix_sha256"]!=review.prefix_digest
            or f["instrument_id"]!=review.instrument_id or _time(f["as_of"])!=_time(review.as_of)
            or f.get("formal_eligible")is not False or f.get("obstacle_set_verified")is not False):
            return {**result,"reason":"INDEPENDENT_FUSION_AUDIT_UNBOUND"}
        rows=[]
        for period in PERIODS:
            for method in METHODS:
                rr=[x for x in review.method_results if x[:2]==(period,method)]
                receipts=tuple(x for x in review.candidate_receipts if (x["timeframe"],x["method"])==(period,method))
                # Even a completely enumerated empty raw set is distinct from
                # an unverified role or omitted set. Do not infer exclusions.
                audited_empty=(len(rr)==1 and rr[0][2]=="GEOMETRY_MATCH" and rr[0][3]==rr[0][4]==0 and rr[0][-2]=="AUDITED_EMPTY_RAW_GEOMETRY" and rr[0][-1]is True and not receipts)
                rows.append({"period":period,"method":method,"method_result_digest":_hash(rr),
                    "raw_receipt_digests":tuple(_hash(x)for x in receipts),
                    "dispositions":tuple(x["disposition"]for x in receipts),
                    "disposition":"AUDITED_EMPTY" if audited_empty else "UNRESOLVED"})
        return {**result,"reason":"ACTUAL_REGISTRY_ROLE_VERSION_AND_COMPLETE_SOURCE_CLOCK_REQUIRED",
                "review_digest":review.proof_digest,"fusion_digest":stored,"inventory":tuple(rows)}
    except (ValueError,TypeError,KeyError,AttributeError,IndexError):
        return {**result,"reason":"INDEPENDENT_AUDIT_MALFORMED"}

def calculate_reference_net(path_result,*,cost_win,cost_loss,entry,stop,direction):
    """Explicitly conditional cost inputs; never a formal quote/cost join."""
    if (path_result.get("universe_verified")is not True or path_result.get("target")is None
         or direction not in {"long","short"}):return None
    if (entry,stop,direction)!=(path_result.get("path_entry"),path_result.get("path_stop"),path_result.get("path_direction")):return None
    return _rr(entry,stop,path_result["target"],direction,cost_win,cost_loss)


def join_bound_synthetic_plan(u,p,plan):
    """Bind a typed V2 universe to an existing verified synthetic execution.

    This is a regression bridge, not an actual registry signer. The nested
    frozen receipt retains its original schema; nothing overwrites V1.
    """
    from src.production.integration.formal_rr_join import classify_bound_plan,unknown,verify_join_for_plan
    synthetic=u.root.lane=='SYNTHETIC_ONLY' and isinstance(plan,dict) and plan.get('synthetic_fixture')is True
    def finish(receipt):
        result={'schema':'GDT_V2_PATH_JOIN_REVIEW_ONLY_V1','M5':'LOCKED',
                'universe_digest':u.proof_digest,'path_digest':digest(asdict(p)),
                'synthetic_classification':receipt['synthetic_classification'],
                'formal_net_RR':None,'formal_trade_eligible':None,'source_authority_verified':False,
                'reason':receipt['reason'],'frozen_adapter_receipt':receipt}
        return {**result,'join_digest':digest(result)}
    def blocked(reason):return finish(unknown(p.path_id,reason,synthetic=synthetic))
    if not synthetic:return blocked('V2_ACTUAL_REGISTRY_AUTHORITY_NOT_ESTABLISHED')
    r=evaluate_path(u,p)
    try:
        if r['universe_verified'] is not True or r['target'] is None:return blocked('V2_FULL_EFFECTIVE_OBSTACLE_UNIVERSE_UNPROVED')
        binding=plan['execution_binding'];geometry=binding['first_obstacle'];scope=binding['scope']
        method='PA' if p.strategy=='PA' else 'G'
        expected={'method':method,'path_id':p.path_id,'event_id':p.event_id,'zone_id':p.origin_id,'direction':p.direction,
                  'instrument_id':u.root.instrument_id,'timeframe':u.root.execution_timeframe,'snapshot_id':u.root.snapshot_id}
        if any(plan.get(k)!=v or scope.get(k)!=v for k,v in expected.items()) or not p.event_id:return blocked('V2_PLAN_SCOPE_MISMATCH')
        origin=next(x for x in u.members if x.stable_id==p.origin_id)
        if origin.version!=plan['zone_version'] or origin.version!=scope['zone_version'] or origin.bounds!=(plan['zone_lower'],plan['zone_upper']) or origin.stars!=plan['zone_stars']:
            return blocked('V2_ORIGIN_VERSION_OR_GEOMETRY_MISMATCH')
        if (_time(plan['signal_time'])!=_time(p.projection_at) or _time(plan['analysis_cutoff'])<_time(u.root.registry_known_at)
            or p.search_origin is None or p.search_origin_kind not in {'FROZEN_SIGNAL_CLOSE','FROZEN_PLANNED_ENTRY'}):return blocked('V2_PLAN_CLOCK_OR_FROZEN_ORIGIN_UNPROVED')
        if method=='G' and p.strategy!=plan['path_id']:return blocked('V2_G_STRATEGY_PATH_MISMATCH')
        selected=next(x for x in _rows(u)if x[0]==r['obstacle_id'])
        _,bounds,role,stars,kind,confirmed,created=selected
        if (r['obstacle_id']!=plan.get('first_obstacle_id') or geometry['obstacle_id']!=r['obstacle_id']
            or tuple(bounds)!=(geometry['lower'],geometry['upper']) or role!=geometry['role'] or kind!=geometry['kind']
            or stars!=geometry.get('stars') or geometry['target_buffer']!=p.buffer or geometry['atr20_before_signal']!=p.atr
            or geometry['search_origin']!=p.search_origin or geometry['search_origin_kind']!=p.search_origin_kind
            or (plan['entry'],plan['stop'],plan['target'])!=(p.entry,p.stop,r['target'])):return blocked('V2_NEAREST_OR_PATH_ARITHMETIC_MISMATCH')
        if method=='G' and p.signal_idx!=geometry['signal_idx']:return blocked('V2_G_SIGNAL_INDEX_MISMATCH')
        if method=='PA' and (_time(geometry['confirmed_at'])!=_time(confirmed) or _time(geometry['created_at'])!=_time(created)):return blocked('V2_PA_OBSTACLE_CLOCK_MISMATCH')
        if p.protection_digest!=digest([p.event_id,p.path_id,p.origin_id,p.direction,p.stop]):return blocked('V2_PROTECTION_BINDING_MISMATCH')
        prior=verify_join_for_plan(plan,allow_synthetic=True)
        if prior['receipt_verified']is not True or prior['synthetic_classification']=='UNKNOWN':return blocked('V2_ORIGINAL_ADAPTER_EXECUTION_UNPROVED')
        return finish(classify_bound_plan(plan,synthetic=True,obstacle_complete=True,protection_verified=True,
                                         entry_reference_verified=True,cost_review_status='SYNTHETIC_VERIFIED'))
    except (TypeError,KeyError,ValueError,AttributeError,StopIteration,OverflowError):return blocked('V2_PLAN_BINDING_MALFORMED')
