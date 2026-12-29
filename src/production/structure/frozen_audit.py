"""Exact candidate freeze audit on independently reviewed full fusion; subset diagnostic only."""
from dataclasses import asdict
import math
from .fusion_audit import (_stamp,_hash,independently_fuse_candidate_period,audit_candidate_fusion,
                          independently_fuse_verified_horizontal_subset,_event_identity)
from .automatic import calculate_automatic_structure,_automatic_candidates,_fuse_automatic
from .full_fusion_audit import audit_full_fused_candidate_roles
from . import production_pivots
from src.indicators import compute_indicators

FULL_FROZEN_MATCH_FIELDS=(
    "exact_actual_candidate_match","exact_complete_fusion_zone_match","exact_complete_fusion_parent_match",
    "complete_method_qualifications_verified","complete_fusion_impact_closure_verified",
    "exact_parent_rating_match","exact_full_reaction_ledger_match",
    "exact_frozen_version_match","signal_chronology_verified")

def complete_frozen_candidate_gate(receipt):
    """Internal conjunction over independently produced candidate facts.

    Not an external proof validator. Horizontal subset fields deliberately
    absent; missing, unknown or non-boolean required facts fail closed.
    """
    return all(receipt.get(k) is True for k in FULL_FROZEN_MATCH_FIELDS)

def audit_frozen_zone_parent(frames,event_frame,freeze,zone_id,*,instrument_id,
                             execution_tf="D1",signal_start=None,detected=None,
                             registry=None,registry_scope=None,expected_registry_version=None,
                             synthetic_gap_scope=None,mechanical_gap_reviews=None,include_subset_diagnostic=True):
    """Rebuild exact chosen full detector geometry and audit all relevant methods.

    Matching requires independently qualified actual constituents, role,
    bounds, stars, full event ledgers, independently selected parent and
    conservative possible-fusion impact closure. A pure-horizontal subset
    is diagnostic only; legal nonhorizontal evidence may change geometry. Persistent registry proof
    requires a batch actually known at/before freeze, exact detector batch
    identity, child and parent versions. Never writes or backdates a registry.
    """
    cut=_stamp(freeze)
    if execution_tf not in ("D1","H4") or not zone_id or execution_tf not in frames:raise ValueError("exact execution zone required")
    used={t:f.loc[:cut] for t,f in frames.items()};fin=event_frame.loc[:cut]
    if cut not in used[execution_tf].index:raise ValueError("exact closed execution freeze required")
    if signal_start is not None and (_stamp(signal_start)<=cut or _stamp(signal_start) not in frames[execution_tf].index):raise ValueError("first signal bar close must be an observed execution close after freeze")
    supplied=detected
    fresh=calculate_automatic_structure(used,cut,execution_tf=execution_tf,event_frame=fin,
            mechanical_gap_reviews=mechanical_gap_reviews,include_raw_evidence=True)
    out={"status":"FROZEN_CANDIDATE_AUDIT_ONLY","instrument_id":instrument_id,"freeze":str(cut),"as_of":str(cut),"execution_tf":execution_tf,
         "signal_start":None if signal_start is None else str(_stamp(signal_start)),
         "zone_id":zone_id,"formal_eligible":False,"obstacle_set_verified":False,
         "exact_actual_candidate_match":False,"exact_subset_zone_match":False,"exact_subset_parent_match":False,
         "exact_complete_fusion_zone_match":False,"exact_complete_fusion_parent_match":False,
         "complete_method_qualifications_verified":False,"complete_fusion_impact_closure_verified":False,
         "exact_parent_rating_match":False,"exact_full_reaction_ledger_match":False,
         "exact_frozen_version_match":False,"signal_chronology_verified":signal_start is not None,
         "expected_registry_version":expected_registry_version,"registry_scope":registry_scope,"all_candidate_match_checks":False,"reasons":[]}
    def finish():
        out["reasons"]=tuple(out["reasons"]);out["proof_sha256"]=_hash(out);return out
    if supplied is not None:
        sf=supplied.get("strategy_candidate_view",{});ff=fresh.get("strategy_candidate_view",{})
        # Exact candidate set and snapshot identity, not caller asserted hash
        # alone. Registry metadata is intentionally not part of candidate set.
        try:
            if (sf.get("snapshot_digest")!=ff.get("snapshot_digest") or {t:tuple(asdict(z) for z in v) for t,v in supplied.get("zones",{}).items()}!={t:tuple(asdict(z) for z in v) for t,v in fresh["zones"].items()} or
                ("method_reviews" in supplied and supplied["method_reviews"]!=fresh["method_reviews"]) or
                (supplied.get("raw_method_evidence") is not None and _hash({t:{m:tuple(asdict(z) for z in zs) for m,zs in v.items()} for t,v in supplied["raw_method_evidence"].items()})!=_hash({t:{m:tuple(asdict(z) for z in zs) for m,zs in v.items()} for t,v in fresh["raw_method_evidence"].items()}))):
                out["reasons"].append("SUPPLIED_DETECTOR_SNAPSHOT_MISMATCH");return finish()
        except (TypeError,ValueError,KeyError,AttributeError):
            out["reasons"].append("SUPPLIED_DETECTOR_RAW_PAYLOAD_INVALID");return finish()
    allzones={z.zone_id:z for zs in fresh["zones"].values() for z in zs}
    z=allzones.get(zone_id)
    if z is None or z.timeframe!=execution_tf or not z.active or z.role_status!="VALID":
        out["reasons"].append("EXACT_ACTIVE_FREEZE_CANDIDATE_MISSING");return finish()
    if _stamp(z.created_at)>cut or _stamp(z.confirmed_at)>cut:
        out["reasons"].append("FUTURE_FREEZE_ZONE");return finish()
    p=allzones.get(z.parent_zone_id)
    out.update(detector_snapshot_digest=fresh["strategy_candidate_view"]["snapshot_digest"],
               candidate_version=z.zone_version,candidate_geometry=(z.zone_lower,z.zone_upper),candidate_role=z.kind,candidate_stars=z.zone_stars,parent_candidate_id=z.parent_zone_id,
               parent_candidate_version=None if p is None else p.zone_version,parent_geometry=None if p is None else (p.zone_lower,p.zone_upper),parent_stars=None if p is None else p.zone_stars,
               candidate_zone_sha256=_hash(asdict(z)),parent_zone_sha256=None if p is None else _hash(asdict(p)))
    cand={};pre={};atrs={};own={}
    for t,f in used.items():
        ind=compute_indicators(f);atrs[t]=float(ind.atr20.iloc[-1])
        cand[t],_= _automatic_candidates(f,t,ind,production_pivots(f,t),mechanical_gap_reviews or {})
        zz,mm,_=_fuse_automatic(f,t,atrs[t],cand[t]);pre[t]=(zz,mm)
        own.update(independently_fuse_candidate_period(cand[t],f,t,atrs[t],cut)[0])
    audit=audit_candidate_fusion(cand,used,fin,atrs,cut,fresh,pre)
    out["actual_fusion_expected_sha256"]=audit["expected_sha256"];out["actual_fusion_actual_sha256"]=audit["actual_sha256"]
    if audit["status"]!="MATCH" or zone_id not in own:
        out["reasons"].append("INDEPENDENT_ACTUAL_FUSION_MISMATCH");return finish()
    out["exact_actual_candidate_match"]=True
    actual=own[zone_id];parent_actual=own.get(z.parent_zone_id)
    out["actual_constituent_ids"]=actual["constituents"];out["actual_parent_constituent_ids"]=None if parent_actual is None else parent_actual["constituents"]
    try:
        full=audit_full_fused_candidate_roles(used,fin,cut,fresh,instrument_id=instrument_id,
            synthetic_gap_scope=synthetic_gap_scope,mechanical_gap_reviews=mechanical_gap_reviews,scope_zone_id=zone_id)
    except (ValueError,TypeError,KeyError,IndexError):
        out["reasons"].append("INDEPENDENT_COMPLETE_FUSION_PROOF_INCOMPLETE");return finish()
    if full["proof_sha256"]!=_hash({k:v for k,v in full.items() if k!="proof_sha256"}) or full["actual_fusion_sha256"]!=audit["actual_sha256"]:
        out["reasons"].append("COMPLETE_FUSION_RECEIPT_BINDING_MISMATCH");return finish()
    sc=full["scope_audit"];fr=full["rows"].get(zone_id);pr=full["rows"].get(z.parent_zone_id)
    child_complete=bool(fr and fr["all_actual_members_verified"] and fr["local_ledger_verified"] and fr["local_rating_exact"])
    parent_complete=bool(pr and pr["all_actual_members_verified"] and pr["local_ledger_verified"] and pr["local_rating_exact"]
        and pr["parent_rating_exact"] and fr and fr["parent_link_exact"] and fr.get("independent_parent_id")==z.parent_zone_id
        and p is not None and p.zone_stars>=3.5 and z.parent_stars==p.zone_stars)
    out.update(review_sha256=full["review_sha256"],prefix_sha256=full["prefix_sha256"],
               full_fusion_proof_sha256=full["proof_sha256"],full_fusion_scope= sc,
               exact_complete_fusion_zone_match=child_complete,exact_complete_fusion_parent_match=parent_complete,
               complete_method_qualifications_verified=sc["complete_method_qualifications_verified"],
               complete_fusion_impact_closure_verified=sc["complete_fusion_impact_closure_verified"],
               exact_full_reaction_ledger_match=bool(fr and pr and fr["local_ledger_verified"] and pr["local_ledger_verified"]),
               exact_parent_rating_match=bool(parent_complete and fr["parent_rating_exact"]))
    if not child_complete:out["reasons"].append("EXACT_COMPLETE_FUSION_CHILD_UNVERIFIED")
    if not parent_complete:out["reasons"].append("EXACT_COMPLETE_FUSION_PARENT_UNVERIFIED")
    if not out["complete_method_qualifications_verified"]:out["reasons"].append("COMPLETE_RELEVANT_METHOD_QUALIFICATIONS_UNVERIFIED")
    if not out["complete_fusion_impact_closure_verified"]:out["reasons"].append("COMPLETE_FUSION_IMPACT_CLOSURE_UNVERIFIED")
    # Horizontal subset is optional diagnostic only, never a gate or reason.
    reviewed=None
    if include_subset_diagnostic:
        try:
            reviewed=independently_fuse_verified_horizontal_subset(used,fin,cut,fresh,instrument_id=instrument_id,
                synthetic_gap_scope=synthetic_gap_scope,include_payload=True)
        except (ValueError,TypeError,KeyError,IndexError):pass
    payload=reviewed["subset_payload"] if reviewed is not None else {}
    out.update(subset_diagnostic_status="AVAILABLE" if reviewed is not None else "NOT_AVAILABLE",
               subset_payload_sha256=None if reviewed is None else reviewed["subset_payload_sha256"],
               subset_zone_count=len(payload),candidate_match_inventory_scope="HORIZONTAL_SUBSET_DIAGNOSTIC_ONLY")
    def match(obj,record):
        if obj is None or record is None:return None
        candidates=[(i,v) for i,v in payload.items() if v["timeframe"]==obj.timeframe and v["kind"]==obj.kind and
                    v["bounds"]==(obj.zone_lower,obj.zone_upper) and v["constituents"]==record["constituents"]]
        return candidates[0] if len(candidates)==1 else None
    child=match(z,actual);parent=match(p,parent_actual)
    out["exact_subset_zone_match"]=child is not None
    out["exact_subset_parent_match"]=parent is not None and child is not None and child[1]["parent"]==parent[0]
    def ledger_match(obj,entry):
        if obj is None or entry is None:return False
        v=entry[1];events=v["event_ledger"]
        if len(events)!=v["independent_events"] or len({e[0] for e in events})!=len(events) or obj.test_count!=len(events):return False
        # The actual detector contains recent display identities only. The
        # independently reconstructed full ledger must match count, magnitude
        # and the precise last-five display IDs, not merely be a superset.
        actual_ids=set(fresh["reaction_identity"]["event_ids"].get(obj.zone_id,()))
        expected_ids={e[0] for e in sorted(events,key=lambda e:(_stamp(e[1]),e[0]))[-5:]}
        if actual_ids!=expected_ids:return False
        by_id={e[0]:e for e in events}
        for rr in obj.reactions:
            eid=_event_identity(used[obj.timeframe],fin,obj.kind,rr)
            if eid not in expected_ids or _stamp(rr.anchor_at)!=_stamp(by_id[eid][1]) or not math.isclose(rr.reaction_atr,by_id[eid][2],rel_tol=1e-12,abs_tol=1e-12):
                return False
        return bool(events) and obj.reaction_atr is not None and math.isclose(obj.reaction_atr,max(e[2] for e in events),rel_tol=1e-12,abs_tol=1e-12)
    # Inventory all actual execution candidates at this same exact prefix
    # to enable a scenario to choose a truly matched subset, not a nearest
    # approximate zone. This is still not a durable or formal proof.
    inventory=[]
    for candidate in allzones.values():
        if candidate.timeframe!=execution_tf or not candidate.active or candidate.role_status!="VALID":continue
        cp=allzones.get(candidate.parent_zone_id)
        cm=match(candidate,own.get(candidate.zone_id));pm=match(cp,own.get(candidate.parent_zone_id))
        link=bool(cm and pm and cm[1]["parent"]==pm[0])
        ratings=bool(link and cm[1]["stars"]==candidate.zone_stars and pm[1]["stars"]==cp.zone_stars and candidate.parent_stars==cp.zone_stars and cp.zone_stars>=3.5)
        ledger=bool(ledger_match(candidate,cm) and ledger_match(cp,pm))
        inventory.append({"zone_id":candidate.zone_id,"parent_id":candidate.parent_zone_id,"role":candidate.kind,
                          "exact_child":cm is not None,"exact_parent":pm is not None,"exact_link":link,
                          "exact_ratings":ratings,"exact_ledgers":ledger,
                          "all_subset_checks":link and ratings and ledger})
    out["candidate_match_inventory"]=tuple(sorted(inventory,key=lambda row:row["zone_id"]))
    out["subset_exact_full_reaction_ledger_match"]=ledger_match(z,child) and ledger_match(p,parent)
    out["subset_exact_parent_rating_match"]=bool(out["exact_subset_parent_match"] and child[1]["stars"]==z.zone_stars and
        parent[1]["stars"]==p.zone_stars and z.parent_stars==p.zone_stars and p.zone_stars>=3.5)
    if not out["exact_full_reaction_ledger_match"]:out["reasons"].append("FULL_INDEPENDENT_REACTION_LEDGER_DIFFERS_OR_UNAVAILABLE")
    if not out["exact_parent_rating_match"]:out["reasons"].append("EXACT_PARENT_RATING_OR_LINK_UNVERIFIED")
    if registry is None or not registry_scope or supplied is None or not supplied.get("registry_batch_id"):
        out["reasons"].append("DURABLE_FREEZE_BATCH_NOT_SUPPLIED")
    else:
        batch=registry.as_of(registry_scope,cut)
        if not batch or batch["batch_id"]!=supplied["registry_batch_id"] or _stamp(batch["known_at"])>cut:
            out["reasons"].append("DURABLE_FREEZE_BATCH_MISSING_OR_TIME_MISMATCH")
        else:
            def find_registry(obj,record):
                if obj is None or record is None:return None
                found=[r for r in batch["zones"] if r["timeframe"]==obj.timeframe and r["kind"]==obj.kind and
                       (r["zone_lower"],r["zone_upper"])==(obj.zone_lower,obj.zone_upper) and tuple(r["constituent_ids"])==record["constituents"]]
                return found[0] if len(found)==1 else None
            a,b=find_registry(z,actual),find_registry(p,parent_actual)
            valid=bool(a and b and a["parent_zone_id"]==b["zone_id"] and a["parent_zone_version"]==b["zone_version"] and
                       all(_stamp(r["first_known_at"])<=_stamp(r["version_known_at"])<=cut for r in (a,b)) and
                       (expected_registry_version is None or a["zone_version"]==expected_registry_version))
            if valid:
                out.update(exact_frozen_version_match=True,registry_batch_id=batch["batch_id"],
                           registry_zone_id=a["zone_id"],registry_zone_version=a["zone_version"],
                           registry_parent_id=b["zone_id"],registry_parent_version=b["zone_version"])
            else:out["reasons"].append("EXACT_DURABLE_CHILD_PARENT_VERSION_MISMATCH")
    out["all_candidate_match_checks"]=complete_frozen_candidate_gate(out)
    out["reasons"].append("CANDIDATE_ONLY_FULL_OBSTACLE_SOURCE_AND_METHOD_GATES_UNCHANGED")
    return finish()
