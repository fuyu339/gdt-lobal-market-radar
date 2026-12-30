"""Fail-closed production orchestration and a five-asset source-linked stage audit.

The runtime adapter pathway accepts ONLY typed preverified historical/quote
contexts and an explicit exhaustive candidate inventory. The CLI cannot
manufacture these from present-day structure or historical research data.
"""
from __future__ import annotations
from dataclasses import dataclass,asdict,replace
from pathlib import Path
from datetime import datetime,timezone
import argparse,hashlib,json,sqlite3
from contextlib import closing
import pandas as pd
from src.production.data.storage import load_bars
from src.production.data.quality import CHECKS
from src.production.decisions import combine_asset,AND
from src.production.structure import build_market_snapshot
from src.production.integration.pa_adapter import evaluate_pa_adapter,HistoricalPAEvidence,historical_prefix_digests
from src.production.integration.g_adapter import run_g_adapter,GAdapterInput,decision_plan_from_g_event
from src.production.lifecycle.recovery import replay_initial_30

ROOT=Path(__file__).resolve().parents[3]
PRIORITY_IDS=("G04","G08","G11","A01","A21")
GOOD={"S","A","B"}

def _time(x):
    try:
        t=pd.Timestamp(x)
        return t.tz_convert("UTC") if t.tz is not None else None
    except (ValueError,TypeError):return None

def _digest(obj):
    return hashlib.sha256(json.dumps(obj,sort_keys=True,ensure_ascii=False,default=str,separators=(",",":")).encode()).hexdigest()

@dataclass(frozen=True)
class PACandidate:
    candidate_id:str
    signal_idx:int
    direction:str
    context:object
    historical:HistoricalPAEvidence
    pattern_name:str
    # Preserve exact admitted typed archives; never backfill a missing clock.
    quote_archive:object|None=None
    timed_cost:object|None=None
    market_as_of:object|None=None

@dataclass(frozen=True)
class GCandidate:
    candidate_id:str
    request:GAdapterInput

@dataclass(frozen=True)
class CandidateInventory:
    method:str
    instrument_id:str
    snapshot_id:str
    cutoff:object
    rules_hash:str
    evidence_id:str
    prefix_digests:dict
    covered_timeframes:tuple
    candidate_ids:tuple
    exhaustive_verified:bool|None
    all_candidates_enumerated:bool|None
    point_in_time_revisions_verified:bool|None

@dataclass(frozen=True)
class RuntimeInventoryProof:
    """Inputs for independent raw historical scope reconstruction, not pass flags."""
    calendars:dict
    catalogs:dict
    slot_evaluations:tuple
    gr_lifecycle_inputs:tuple=()
    lifecycle_component_inputs:tuple=()
    v2_catalog_clocks:object|None=None

@dataclass(frozen=True)
class VerifiedAssetContexts:
    pa_inventory:CandidateInventory|None=None
    g_inventory:CandidateInventory|None=None
    pa_candidates:tuple=()
    g_candidates:tuple=()
    first_run_replay:dict|None=None
    runtime_inventory_proof:RuntimeInventoryProof|None=None

def load_approved_frames(db,asset,snapshot_id,cutoff):
    """The production SQLite APPROVED view is the only runtime OHLC source."""
    c=_time(cutoff)
    if c is None or asset.get("quality_grade") not in GOOD or asset.get("checks_passed")!=5 or asset.get("common_data_pass") is not True:
        return {},["PRODUCTION_DATA_APPROVAL_5_5_REQUIRED"]
    if not all(asset.get("data_checks",{}).get(k) is True for k in CHECKS):
        return {},["FIVE_NECESSARY_DATA_CHECKS_INCOMPLETE"]
    frames={};reasons=[]
    for tf in set(asset.get("required_structure",()))|set(asset.get("required_execution",())):
        meta=asset.get("periods",{}).get(tf) or {}
        if meta.get("approved") is not True or not meta.get("source_id"):
            reasons.append(tf+"_NOT_APPROVED");continue
        actual=load_bars(db,snapshot_id,asset["instrument_id"],tf)
        try:
            f=pd.DataFrame(actual)
            required={"open","high","low","close","is_closed","bar_start","bar_end","published_at","instrument_id","timeframe","source_id"}
            if f.empty or not required.issubset(f.columns):raise ValueError("missing verified bars/provenance")
            f.index=pd.to_datetime(f.bar_end,utc=True)
            if not f.index.is_unique or not f.index.is_monotonic_increasing or not f.is_closed.isin([1,True]).all():raise ValueError("bad closed chronology")
            if set(f.instrument_id)!={asset["instrument_id"]} or set(f.timeframe)!={tf} or set(f.source_id)!={meta["source_id"]}:raise ValueError("source/asset mismatch")
            published=pd.to_datetime(f.published_at,utc=True)
            if (published>c).any() or (f.index>c).any():raise ValueError("approval contains future/publication data")
            frames[tf]=f
        except (ValueError,TypeError,KeyError) as ex:reasons.append(tf+"_APPROVED_READ_INVALID:"+str(ex))
    return frames,reasons

def _inventory_error(inv,method,asset,frames,snapshot,cutoff,rules,candidates):
    if inv is None:return method+"_EXHAUSTIVE_CANDIDATE_INVENTORY_MISSING"
    if not isinstance(inv,CandidateInventory) or inv.method!=method or inv.instrument_id!=asset["instrument_id"] or inv.snapshot_id!=snapshot or inv.rules_hash!=rules or _time(inv.cutoff)!=cutoff:return method+"_INVENTORY_SCOPE_OR_CUTOFF_MISMATCH"
    if not inv.evidence_id or inv.exhaustive_verified is not True or inv.all_candidates_enumerated is not True or inv.point_in_time_revisions_verified is not True:return method+"_INVENTORY_UNVERIFIED"
    if set(inv.covered_timeframes)!=set(asset.get("required_execution",())):
        return method+"_INVENTORY_EXECUTION_PERIODS_INCOMPLETE"
    try:
        if dict(inv.prefix_digests)!=historical_prefix_digests(frames,cutoff):return method+"_INVENTORY_APPROVED_PREFIX_MISMATCH"
        ids=[x.candidate_id for x in candidates]
        if len(ids)!=len(set(ids)) or set(ids)!=set(inv.candidate_ids) or len(inv.candidate_ids)!=len(ids):return method+"_CANDIDATE_ENUMERATION_MISMATCH"
    except (ValueError,KeyError,AttributeError,TypeError):return method+"_INVENTORY_CONTRACT_ERROR"
    return None

def _replay_receipts(context,asset,frames,cutoff,rules_hash):
    """Require replay for every allowed execution timeframe and bind each
    historical receipt to the actual approved frame's bar and prefix bytes."""
    required=set(asset.get("required_execution",()))
    if not required:
        return {"status":"NOT_RUN","reason":"NO_EXECUTABLE_TIMEFRAMES"}
    if not context:
        return {"status":"NOT_RUN","reason":"HISTORICAL_EVIDENCE_ENVELOPE_MISSING"}
    by_tf={context.get("timeframe"):context} if "schema_version" in context else context
    receipts={}
    for tf in required:
        e=by_tf.get(tf)
        if not e or tf not in frames:
            receipts[tf]={"status":"NOT_RUN","reason":"HISTORICAL_EVIDENCE_PER_EXECUTION_PERIOD_MISSING"};continue
        if e.get("rules_hash")!=rules_hash or e.get("instrument_id")!=asset["instrument_id"] or _time(e.get("cutoff"))!=cutoff:
            receipts[tf]={"status":"NOT_RUN","reason":"FIRST_RUN_RECEIPT_SCOPE_MISMATCH"};continue
        f=frames[tf]
        try:
            expected=[_time(v) for v in e.get("calendar_evidence",{}).get("expected_bar_ends",[])][-30:]
            actual=list(f.index.tz_convert("UTC")[-30:])
            if len(actual)!=30 or expected!=actual:raise ValueError("REPLAY_CALENDAR_DOES_NOT_MATCH_APPROVED_FRAME_LAST_30")
            # Every replay must have an actual approved warmup prefix, even
            # an explicitly empty inventory with no event births.
            warmup=e.get("warmup_evidence") or {}
            warm_at=_time(warmup.get("as_of"))
            if warm_at is None or warm_at not in f.index or _time(warmup.get("last_bar_end"))!=warm_at:
                raise ValueError("REPLAY_WARMUP_FREEZE_NOT_IN_APPROVED_FRAME")
            if warmup.get("prefix_sha256")!=historical_prefix_digests({tf:f},warm_at)[tf]:
                raise ValueError("REPLAY_WARMUP_PREFIX_DIGEST_NOT_APPROVED_FRAME")
            for step in e.get("steps") or []:
                stamp=_time(step.get("as_of"))
                if stamp not in f.index:raise ValueError("REPLAY_BAR_NOT_IN_APPROVED_FRAME")
                if step.get("prefix_sha256")!=historical_prefix_digests({tf:f},stamp)[tf]:
                    raise ValueError("REPLAY_PREFIX_DIGEST_NOT_APPROVED_FRAME")
                original=f.loc[stamp];bar=step.get("bar") or {}
                if not all(float(original[k])==float(bar[k]) for k in ("open","high","low","close")):
                    raise ValueError("REPLAY_BAR_PRICE_NOT_APPROVED_FRAME")
            receipts[tf]=replay_initial_30(e)
        except (ValueError,TypeError,KeyError,AttributeError) as ex:
            receipts[tf]={"status":"NOT_RUN","reason":str(ex)}
    return {"status":"COMPLETED" if all(r["status"]=="COMPLETED" for r in receipts.values()) else "PARTIAL" if any(r["status"]=="COMPLETED" for r in receipts.values()) else "NOT_RUN",
            "period_receipts":receipts}

def _runtime_inventory_review(contexts,asset,frames,snapshot_id,cutoff,rules_hash):
    """Recompute expected historical candidate scope from actual approved input.

    Live formal eligibility cannot follow from caller flags. The current
    inventory binder can verify an empty historical scope but cannot yet prove
    nonempty event birth/transition mapping or live candidate context scope.
    Keep positive formal readiness false until that proof exists.
    """
    proof=contexts.runtime_inventory_proof
    result={"status":"NOT_RUN","formal_replay_verified":False,"live_inventory_ready":False}
    if not isinstance(proof,RuntimeInventoryProof):return {**result,"reason":"INDEPENDENT_RUNTIME_INVENTORY_PROOF_MISSING"}
    from src.production.integration.historical_inventory import enumerate_historical_requirements,bind_verified_replay,audit_gr_lifecycle_components
    try:
        # Explicit actual V2 historical source review is never silently
        # replaced by the old V1 catalogue. Missing or inexact V2 clocks
        # must block that lane, not be inferred to mean no candidates.
        if proof.v2_catalog_clocks is not None:
            from src.production.integration.historical_inventory_v2 import enumerate_actual_v2_requirements
            req=enumerate_actual_v2_requirements(frames,asset,snapshot_id=snapshot_id,cutoff=cutoff,
                rules_hash=rules_hash,catalog_clocks=proof.v2_catalog_clocks)
        else:
            req=enumerate_historical_requirements(frames,asset,snapshot_id=snapshot_id,cutoff=cutoff,rules_hash=rules_hash,
                calendars=proof.calendars,catalogs=proof.catalogs)
        if req.get("requirements_verified") is not True:
            return {**result,"reason":"RAW_HISTORICAL_SCOPE_RECONSTRUCTION_BLOCKED","details":req.get("reasons",[])}
        # Optional exact G-R birth/pre-confirmation components are independently
        # recomputed against this actual prefix; never elevate their partial
        # proof into the full historical/event or current live inventory gate.
        gr_review=audit_gr_lifecycle_components(req,frames,proof.gr_lifecycle_inputs)
        from src.production.integration.lifecycle_component_runtime import audit_lifecycle_components
        component_review=audit_lifecycle_components(req,frames,asset,proof.catalogs,proof.lifecycle_component_inputs,cutoff=cutoff,rules_hash=rules_hash)
        r=bind_verified_replay(req,proof.slot_evaluations,asset=asset,frames=frames,cutoff=cutoff,rules_hash=rules_hash,replay_envelopes=contexts.first_run_replay)
        return {**result,"status":"BLOCKED","reason":"INDEPENDENT_LIVE_AND_EVENT_MAPPING_NOT_RUN","g_reverse_lifecycle_components":gr_review,"pa_g_lifecycle_components":component_review,
                "historical_requirements_sha256":req.get("requirements_sha256"),"historical_slot_count":len(req.get("slots",[])),
                "historical_coverage_state":r.get("status"),"details":r.get("reasons",[])}
    except (ValueError,TypeError,KeyError,AttributeError) as exc:
        return {**result,"reason":"RUNTIME_INVENTORY_CONTRACT_INVALID:"+type(exc).__name__}

def orchestrate_verified_asset(asset,frames,*,snapshot_id,cutoff,rules_hash,contexts=None,synthetic_fixture=False):
    """Evaluate exhaustive preverified candidate inventory via independent PA/G
    adapters; never infer inventory from current zones. Consumer is downstream
    of production data approval. Empty unverified inventory != NO_SIGNAL.
    """
    c=_time(cutoff)
    results={"instrument_id":asset["instrument_id"],"snapshot_id":snapshot_id,
             "status":"BLOCKED","stages":{},"pa_status":"NOT_RUN","g_status":"NOT_RUN",
             "pa_analysis_completed":False,"g_analysis_completed":False,
             "formal_plans":[],"candidate_diagnostics":[],"causal_replay":None,"formal_replay_verified":False,
             "formal_rr_evidence_summary":{"scope":"EXACT_ADAPTER_PATH_GATE_ONLY","status":"NOT_RUN","admitted_paths":0,"classification_counts":{},"synthetic_classification_counts":{},"unadmitted_unknown_evidence_count":0,"actual_trade_qualification_granted":False,"M5":"LOCKED"},
             "synthetic_fixture":synthetic_fixture is True}
    need=set(asset.get("required_structure",()))|set(asset.get("required_execution",()))
    if c is None or not snapshot_id or asset.get("quality_grade") not in GOOD or asset.get("checks_passed")!=5 or asset.get("common_data_pass") is not True or not all(asset.get("data_checks",{}).get(k) is True for k in CHECKS) or not need.issubset(frames):
        results["stages"]["formal_data"]={"status":"BLOCKED","reason":"FORMAL_DATA_5_5_OR_REQUIRED_PERIODS_NOT_ESTABLISHED"}
        return results
    results["stages"]["formal_data"]={"status":"COMPLETED","periods":sorted(frames)}
    contexts=contexts or VerifiedAssetContexts()
    results["causal_replay"]=_replay_receipts(contexts.first_run_replay,asset,frames,c,rules_hash)
    if synthetic_fixture is not True:
        review=_runtime_inventory_review(contexts,asset,frames,snapshot_id,c,rules_hash)
        results["independent_runtime_inventory"]=review
        if review.get("formal_replay_verified") is not True or review.get("live_inventory_ready") is not True:
            # Preserve the explicit synthetic-forbidden diagnostic without
            # running any blocked candidate or trusting caller inventory.
            for candidate in contexts.g_candidates:
                if isinstance(candidate,GCandidate) and isinstance(candidate.request,GAdapterInput) and candidate.request.synthetic_fixture is True:
                    results["candidate_diagnostics"].append({"candidate_id":candidate.candidate_id,"method":"G","reason":"SYNTHETIC_FIXTURE_FORBIDDEN_IN_PRODUCTION"})
            for candidate in contexts.pa_candidates:
                if isinstance(candidate,PACandidate) and getattr(getattr(candidate.context,"cost_basis",None),"evidence_kind",None)=="SYNTHETIC":
                    results["candidate_diagnostics"].append({"candidate_id":candidate.candidate_id,"method":"PA","reason":"SYNTHETIC_FIXTURE_FORBIDDEN_IN_PRODUCTION"})
            for method in ("pa","g"):
                results["stages"][method]={"status":"NOT_RUN","reason":review["reason"]}
            return results
    else:
        results["independent_runtime_inventory"]={"status":"SYNTHETIC_FIXTURE_ONLY","formal_replay_verified":False,"live_inventory_ready":False}
    formal=[]
    replay_ok=results["causal_replay"].get("status")=="COMPLETED"
    for method in ("PA","G"):
        low=method.lower()
        candidates=getattr(contexts,low+"_candidates")
        inv=getattr(contexts,low+"_inventory")
        error=_inventory_error(inv,method,asset,frames,snapshot_id,c,rules_hash,candidates)
        if error:
            results["stages"][low]={"status":"NOT_RUN","reason":error};continue
        if not replay_ok:
            results["stages"][low]={"status":"NOT_RUN","reason":"VERIFIED_30_BAR_CAUSAL_REPLAY_REQUIRED"};continue
        if not candidates:
            results[low+"_status"]="NO_SIGNAL";results[low+"_analysis_completed"]=True
            results["stages"][low]={"status":"COMPLETED","outcome":"NO_SIGNAL","evidence_id":inv.evidence_id};continue
        method_plans=[];all_run=True
        for candidate in candidates:
            if method=="PA":
                if not isinstance(candidate,PACandidate):
                    all_run=False;results["candidate_diagnostics"].append({"method":method,"reason":"TYPED_PA_CANDIDATE_REQUIRED"});continue
                r=evaluate_pa_adapter(frames,asset,snapshot_id,candidate.signal_idx,candidate.direction,
                                      candidate.context,candidate.historical,as_of=c,pattern_name=candidate.pattern_name,synthetic_fixture=synthetic_fixture is True,
                                      market_as_of=candidate.market_as_of,quote_archive=candidate.quote_archive,timed_cost=candidate.timed_cost)
                results["candidate_diagnostics"].append({"candidate_id":candidate.candidate_id,"method":method,"status":r["status"],"reasons":r["reasons"],"result":r.get("result"),"observed_plans":r.get("observed_plans"),"provenance":r.get("provenance"),"formal_path_rr_evidence":r.get("formal_path_rr_evidence",{})})
                if r["status"]!="RUN":all_run=False
                else:
                    if synthetic_fixture is not True and any(p.get("synthetic_fixture") is True for p in r["plans"]):
                        all_run=False;results["candidate_diagnostics"].append({"method":method,"reason":"SYNTHETIC_FIXTURE_FORBIDDEN_IN_PRODUCTION"})
                    else:method_plans.extend({**p,"formal_path_rr_evidence":r.get("formal_path_rr_evidence",{}).get(p["path_id"])} for p in r["plans"])
            else:
                if not isinstance(candidate,GCandidate) or not isinstance(candidate.request,GAdapterInput) or candidate.request.frame is None:
                    all_run=False;results["candidate_diagnostics"].append({"method":method,"reason":"TYPED_G_CANDIDATE_REQUIRED"});continue
                req=candidate.request;frame=req.frame
                if req.synthetic_fixture is True and synthetic_fixture is not True:
                    all_run=False;results["candidate_diagnostics"].append({"candidate_id":candidate.candidate_id,"method":method,"reason":"SYNTHETIC_FIXTURE_FORBIDDEN_IN_PRODUCTION"});continue
                # Replace arbitrary candidate bars with exact approved frame.
                official=frames.get(frame.timeframe);meta=asset.get("periods",{}).get(frame.timeframe,{})
                if official is None or frame.snapshot_id!=snapshot_id or frame.instrument_id!=asset["instrument_id"] or frame.symbol!=asset["symbol"] or frame.source_id!=meta.get("source_id") or _time(req.cutoff)!=c:
                    all_run=False;results["candidate_diagnostics"].append({"candidate_id":candidate.candidate_id,"method":method,"reason":"G_FRAME_SCOPE_NOT_MATCHED"});continue
                actual=replace(req,frame=replace(frame,bars=official))
                r=run_g_adapter(actual)
                observed=[{**decision_plan_from_g_event(e,evidence=r.evidence),"signal_time":e.signal_time,"formal_path_rr_evidence":r.evidence.get("formal_path_rr_evidence")} for e in r.events.values()]
                results["candidate_diagnostics"].append({"candidate_id":candidate.candidate_id,"method":method,"status":r.status,"reasons":r.reject_reasons,"events":{k:asdict(v) for k,v in r.events.items()},"evidence":r.evidence,"observed_plans":observed})
                if r.status!="COMPLETE" or r.eligible is None:all_run=False
                elif r.events:method_plans.extend(observed)
        # A partial inventory is visible for audit, not elevated to an entire
        # method result. A verified method stands independently of unknown other.
        results[low+"_analysis_completed"]=all_run
        if all_run:
            formal.extend(method_plans)
            results[low+"_status"]="ELIGIBLE" if any(p["status"]=="ELIGIBLE" for p in method_plans) else "INSUFFICIENT"
        else:results[low+"_status"]="UNKNOWN"
        results["stages"][low]={"status":"COMPLETED" if all_run else "PARTIAL","evaluated_inventory_count":len(candidates),"evidence_id":inv.evidence_id}
    results["formal_plans"]=formal
    results["asset_decision"]=combine_asset({**asset,"snapshot_id":snapshot_id,"pa_status":results["pa_status"],"g_status":results["g_status"]},formal,require_scope=True,allow_synthetic=synthetic_fixture is True)
    # Only price-free path classifications leave the exact adapter/decision
    # handoff as aggregate report-status evidence. Do not collapse a blocked
    # candidate, missing receipt or a synthetic math pass into a market pass.
    from collections import Counter
    from .formal_rr_join import verify_join_for_plan
    summary=Counter();synthetic_summary=Counter()
    for p in formal:
        v=verify_join_for_plan(p,allow_synthetic=synthetic_fixture is True)
        summary[v["classification"]]+=1
        if v["synthetic_classification"] is not None:synthetic_summary[v["synthetic_classification"]]+=1
    # Unadmitted PA siblings can still contain a verified gate-negative
    # path and an unresolved path; retain both. A receipt without its bound
    # observed plan is UNKNOWN, never a negative market result.
    unseen=Counter();synthetic_unseen=Counter()
    for d in results["candidate_diagnostics"]:
        if d.get("method")=="PA":
            rec=d.get("formal_path_rr_evidence")or{};not_admitted=not results["pa_analysis_completed"]
        else:
            r=(d.get("evidence")or{}).get("formal_path_rr_evidence")
            rec={r.get("path_id"):r}if isinstance(r,dict) else {};not_admitted=not results["g_analysis_completed"]
        if not not_admitted:continue
        seen=set()
        for p in d.get("observed_plans")or():
            path=p.get("path_id");v=verify_join_for_plan({**p,"formal_path_rr_evidence":rec.get(path)},allow_synthetic=synthetic_fixture is True)
            unseen[v["classification"]]+=1;seen.add(path)
            if v["synthetic_classification"]is not None:synthetic_unseen[v["synthetic_classification"]]+=1
        missing_count=len(set(rec)-seen)
        if missing_count:unseen["UNKNOWN"]+=missing_count
    results["formal_rr_evidence_summary"]={"scope":"EXACT_ADAPTER_PATH_GATE_ONLY","status":"EVALUATED" if formal or summary or unseen else "NO_PATH_RECEIPTS",
        "admitted_paths":len(formal),"classification_counts":dict(summary),
        "synthetic_classification_counts":dict(synthetic_summary),"unadmitted_classification_counts":dict(unseen),
        "unadmitted_synthetic_classification_counts":dict(synthetic_unseen),"unadmitted_unknown_evidence_count":unseen["UNKNOWN"],
        "actual_trade_qualification_granted":False,"M5":"LOCKED"}
    results["status"]="COMPLETED" if results["pa_analysis_completed"] and results["g_analysis_completed"] else "PARTIAL"
    return results

def revision_audit(db,snapshot_id):
    """Read immutable correction history from production database; no revising old reports."""
    if not snapshot_id or not Path(db).is_file():return {"status":"UNKNOWN","repairs":[],"reason":"SNAPSHOT_DB_UNAVAILABLE"}
    try:
        with closing(sqlite3.connect("file:"+str(Path(db).resolve())+"?mode=ro",uri=True)) as con, con:
            rows=con.execute("select instrument_id,bar_start,prior_revision,new_revision,detail_json from repairs where snapshot_id=? order by instrument_id,bar_start",(snapshot_id,)).fetchall()
        return {"status":"COMPLETED","repairs":[{"instrument_id":i,"bar_start":t,"prior_revision":p,"new_revision":n,**json.loads(meta)} for i,t,p,n,meta in rows]}
    except (sqlite3.Error,ValueError) as ex:return {"status":"UNKNOWN","repairs":[],"reason":str(ex)}

def _priority_sidecars(sidecars):
    """Metadata-only sidecar evidence; omit local paths, quote values, raw
    observations, and diagnostic prices. None of this changes formal approval.
    """
    sidecars=sidecars or {};by_id={}
    def add(iid,row):
        if iid in PRIORITY_IDS:by_id.setdefault(iid,[]).append(row)
    fx=sidecars.get("fx",{})
    for row in fx.get("evidence_rows",[]):
        fields=("source_id","source_url","source_sha256","local_candidate_sha256","archive_period","timeframe","interface_status",
                "data_obtained","candidate_count","archived_count","structurally_valid_count","history_start","history_end",
                "license_private_historical","license_private_local_current","license_public_derived","calendar_complete",
                "validation_blockers","data_quality_grade")
        add(row.get("instrument_id"),{"kind":"PRIVATE_DIAGNOSTIC_ONLY",**{k:row.get(k) for k in fields},
                                     "formal_eligible":False,"formal_approved_count":0})
    ecb=sidecars.get("ecb",{})
    for row in ecb.get("instruments",[]):
        add(row.get("instrument_id"),{"kind":"REFERENCE_ONLY_NOT_MARKET_OHLC","source_url":ecb.get("source_url"),
                     "source_sha256":ecb.get("source_sha256"),"reference_snapshot_id":ecb.get("snapshot_id"),
                     "reference_observations":row.get("reference_observations"),"first_date":row.get("first_date"),
                     "last_date":row.get("last_date"),"formal_eligible":False,"formal_approved_count":0,
                     "source_rights":ecb.get("source_rights"),"attribution":ecb.get("attribution")})
    etf=sidecars.get("etf",{})
    for row in etf.get("rows",[]):
        fields=("exchange","verified_identity_label","listing_date","official_source","current_trade_status")
        add(row.get("instrument_id"),{"kind":"IDENTITY_ONLY_NOT_MARKET_OHLC",**{k:row.get(k) for k in fields},
                                    "formal_eligible":False,"formal_approved_count":0})
    for row in etf.get("risk_notice_evidence",[]):
        add(row.get("instrument_id"),{"kind":"RISK_NOTICE_REFERENCE_ONLY","notice_date":row.get("notice_date"),"source_url":row.get("source"),
                                    "finding":row.get("finding"),"formal_eligible":False,"formal_approved_count":0})
    etf_probe=sidecars.get("etf_probe",{})
    for row in etf_probe.get("evidence_rows",[]):
        fields=("timeframe","interface_status","data_obtained","candidate_count","archived_count","structurally_valid_count",
                "history_start","history_end","license_private_historical","license_local_current","license_public_derived",
                "source","source_date","source_links","validation_blockers")
        add(row.get("instrument_id"),{"kind":"BOUNDED_ETF_SOURCE_PROBE_ONLY",**{k:row.get(k) for k in fields},
                                    "formal_eligible":False,"formal_approved_count":0})
    for row in etf_probe.get("reference_disclosures",[]):
        fields=("classification","metadata_status","interface_status","data_kind","current_rules","source_links","source_date",
                "historical_rules_verified","current_availability_verified")
        add(row.get("instrument_id"),{"kind":"ETF_RULE_DISCLOSURE_REFERENCE_ONLY",**{k:row.get(k) for k in fields},
                                    "formal_eligible":False,"formal_approved_count":0})
    fx_database=sidecars.get("fx_database",{})
    for row in fx_database.get("snapshots",[]):
        fields=("snapshot_id","timeframe","archive_period","rows","source_sha256","candidate_file_sha256")
        add(row.get("instrument_id"),{"kind":"PRIVATE_DIAGNOSTIC_DB_ONLY",**{k:row.get(k) for k in fields},
                                    "formal_eligible":False,"formal_approved_count":0,"integrity_check":fx_database.get("integrity_check")})
    for name in ("structure_d1","structure_h4"):
        sidecar=sidecars.get(name,{})
        if sidecar.get("private_usage_only") is not True or sidecar.get("formal_eligible") is not False:continue
        for row in sidecar.get("records",[]):
            fields=("timeframe","source_id","observed_bars","segments","confirmed_pivots","confirmed_reactions",
                    "reaction_qualified_horizontal_pairs","observed_positive_bucket_gaps","conservative_gap_resets",
                    "provenance_id","prefix_hash_check","calendar_verified","entitlement_verified","checks_passed","status")
            add(row.get("instrument_id"),{"kind":"PRIVATE_STRUCTURE_DIAGNOSTIC",**{k:row.get(k) for k in fields},
                                         "formal_eligible":False,"formal_approved_count":0,"public_derived_permission":"UNKNOWN"})
    return by_id

def priority_stage_proof(manifest,db_path,*,rules_hash="v4.2-production",contexts_by_id=None,sidecars=None):
    """Only source-linked observations and stages actually performed. No data
    values in proof artifact; no diagnostic or restricted-price promotion.
    """
    config=json.loads((ROOT/"config/production_instruments.json").read_text(encoding="utf-8"))
    cfg={x["instrument_id"]:x for x in config["instruments"]}
    by_id={a["instrument_id"]:a for a in manifest.get("assets",[])}
    snapshot=manifest.get("snapshot_id");cutoff=manifest.get("as_of")
    stages=[]
    supplementary=_priority_sidecars(sidecars)
    for iid in PRIORITY_IDS:
        asset=by_id.get(iid)
        item={"instrument_id":iid,"symbol":cfg[iid]["symbol"],"stages":{}}
        if asset is None or asset.get("symbol")!=cfg[iid]["symbol"]:
            item["stages"]["source_probe"]={"status":"NOT_RUN","reason":"SOURCE_MANIFEST_SCOPE_MISSING"}
            asset={**cfg[iid],"status":"NOT_RUN","quality_grade":None}
        else:
            item["stages"]["source_probe"]={"status":"COMPLETED" if asset.get("scan_attempted") else "NOT_RUN",
                                          "source_status":asset.get("source_status"),"probe_log_count":len(asset.get("probe_log",[]))}
        evidence=supplementary.get(iid,[])
        item["supplementary_evidence"]=evidence
        item["stages"]["supplementary_source_progress"]={"status":"PARTIAL" if evidence else "NOT_RUN",
            "evidence_count":len(evidence),"kinds":sorted(set(x["kind"] for x in evidence)),
            "candidate_period_entries":sum(x["kind"]=="PRIVATE_DIAGNOSTIC_ONLY" and bool(x.get("data_obtained")) for x in evidence),
            "formal_approved_count":0,"reason":"NON_FORMAL_EVIDENCE_ONLY; NO_PROMOTION"}
        structure_diagnostics=[e for e in evidence if e["kind"]=="PRIVATE_STRUCTURE_DIAGNOSTIC"]
        item["stages"]["private_structure_diagnostic"]={"status":"COMPLETED" if structure_diagnostics and all(x.get("status")=="PRIVATE_DIAGNOSTIC_COMPLETED" and x.get("prefix_hash_check") is True for x in structure_diagnostics) else "NOT_RUN",
            "formal_eligible":False,"diagnostic_periods":[x.get("timeframe") for x in structure_diagnostics],
            "reason":"PRIVATE_DIAGNOSTIC_ONLY; FORMAL STRUCTURE, PA AND G NOT ESTABLISHED"}
        item["data_quality"]={"grade":asset.get("quality_grade"),"checks_passed":asset.get("checks_passed"),
                              "data_checks":asset.get("data_checks"),"blockers":asset.get("blockers"),
                              "periods":{p:{k:v for k,v in info.items() if k in {"approved","count","first_date","last_date","status","source_id"}}
                                         for p,info in (asset.get("periods") or {}).items()}}
        frames,reasons=load_approved_frames(db_path,asset,snapshot,cutoff)
        item["stages"]["formal_data"]={"status":"COMPLETED" if frames and not reasons else "BLOCKED","approved_periods":{k:len(v) for k,v in frames.items()},"reasons":reasons}
        if frames:
            try:
                struct=build_market_snapshot(frames,as_of=cutoff,asset_class=asset["asset_class"],data_qualified=not reasons)
                item["stages"]["structure"]={"status":struct["status"],"screen_eligible":struct.get("screen_eligible"),"screen_reason":struct.get("screen_reason"),
                    "period_statuses":{p:s.get("status") for p,s in struct["periods"].items()}}
            except (ValueError,KeyError,TypeError) as ex:item["stages"]["structure"]={"status":"BLOCKED","reason":str(ex)}
        else:item["stages"]["structure"]={"status":"NOT_RUN","reason":"NO_APPROVED_COMPLETE_PERIODS"}
        result=orchestrate_verified_asset(asset,frames,snapshot_id=snapshot,cutoff=cutoff,rules_hash=rules_hash,contexts=(contexts_by_id or {}).get(iid))
        for method in ("pa","g"):
            item["stages"][method]=result["stages"].get(method,{"status":"NOT_RUN","reason":"FORMAL_DATA_GATE_BLOCKED"})
        item["stages"]["historical_replay"]={"status":(result.get("causal_replay") or {}).get("status","NOT_RUN"),
                                           "reason":(result.get("causal_replay") or {}).get("reason","FORMAL_DATA_GATE_BLOCKED")}
        decision=result.get("asset_decision")
        item["stages"]["formal_decision"]={"status":"COMPLETED" if decision and result["status"]=="COMPLETED" else "BLOCKED",
                                          "eligible":decision.get("eligible") if decision else None,"qualified_plan_count":len(result["formal_plans"])}
        item["status"]="COMPLETED" if all(s["status"]=="COMPLETED" for k,s in item["stages"].items() if k not in ("supplementary_source_progress","private_structure_diagnostic")) else "BLOCKED" if not frames else "PARTIAL"
        stages.append(item)
    completed=sum(x["status"]=="COMPLETED" for x in stages)
    return {"schema_version":"v4.2-priority-five-stage-proof-1","source_snapshot_id":snapshot,
            "as_of":cutoff,"generated_at":datetime.now(timezone.utc).isoformat(),
            "status":"COMPLETED" if completed==len(PRIORITY_IDS) else "PARTIAL" if completed else "BLOCKED",
            "private_usage_only":True,"publication_allowed":False,
            "completed_formal_assets":completed,"assets":stages,
            "scope":"FORMAL_APPROVED_ONLY; diagnostics and research excluded; no market data prices redistributed"}

def cli(argv=None):
    parser=argparse.ArgumentParser()
    parser.add_argument("--manifest",default="data/manifests/production_scan.json")
    parser.add_argument("--db",default="data/production_market.sqlite")
    parser.add_argument("--output",default="results/production/priority_five_stage_proof.json")
    parser.add_argument("--fx-sidecar",default="data/manifests/priority_fx_probe.json")
    parser.add_argument("--ecb-sidecar",default="data/manifests/priority_ecb_reference.json")
    parser.add_argument("--etf-sidecar",default="data/manifests/production_etf_identity.json")
    parser.add_argument("--etf-probe-sidecar",default="data/manifests/priority_etf_probe.json")
    parser.add_argument("--fx-db-sidecar",default="data/manifests/priority_fx_database.json")
    parser.add_argument("--structure-d1-sidecar",default="data/candidate/priority_structure_D1_summary.json")
    parser.add_argument("--structure-h4-sidecar",default="data/candidate/priority_structure_H4_summary.json")
    args=parser.parse_args(argv)
    path=Path(args.manifest);manifest=json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    sidecars={}
    reference_sources={}
    for k,name in (("fx",args.fx_sidecar),("ecb",args.ecb_sidecar),("etf",args.etf_sidecar),("etf_probe",args.etf_probe_sidecar),("fx_database",args.fx_db_sidecar),("structure_d1",args.structure_d1_sidecar),("structure_h4",args.structure_h4_sidecar)):
        f=Path(name)
        if not f.is_file():continue
        try:
            raw=f.read_bytes();sidecars[k]=json.loads(raw)
            reference_sources[k]={"filename":f.name,"sha256":hashlib.sha256(raw).hexdigest()}
        except (ValueError,OSError):reference_sources[k]={"filename":f.name,"status":"UNREADABLE"}
    proof=priority_stage_proof(manifest,args.db,sidecars=sidecars)
    proof["supplementary_manifests"]=reference_sources
    output=Path(args.output);output.parent.mkdir(parents=True,exist_ok=True);output.write_text(json.dumps(proof,ensure_ascii=False,indent=2,default=str)+"\n",encoding="utf-8");output.chmod(0o600)
    print(json.dumps({"status":proof["status"],"completed_formal_assets":proof["completed_formal_assets"],"source_snapshot_id":proof["source_snapshot_id"],"output":str(output)}))
    return 0
if __name__=="__main__":raise SystemExit(cli())
