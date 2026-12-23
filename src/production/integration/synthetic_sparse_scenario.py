"""One deterministic sparse-knot raw toy history, no intermediary evidence injection.

Explicit scenario design from v4.2 §12.8/13.1: repeated independent lows
separated by months, distinct rebounds, and common finest-source M/W/D
aggregates. A real independently verified frozen region is required BEFORE
adding a signal; a merely overlapping or locally rated candidate never seeds
a signal.
"""
from __future__ import annotations
import argparse, hashlib, json, tempfile
from pathlib import Path
import numpy as np
import pandas as pd
from src.production.__main__ import clean
from src.production.structure.automatic import calculate_automatic_structure
from src.production.structure.full_fusion_audit import audit_full_fused_candidate_roles
from src.production.structure.frozen_audit import audit_frozen_zone_parent
from src.production.structure.registry import ZoneRegistry
from src.production.decisions import combine_asset,rank_boards
from src.production.reporting import status_statistics
from src.production.integration.synthetic_pipeline import LANE,archive_synthetic
from src.production.integration.synthetic_scenarios import ID,SOURCE,SYMBOL,TICK,COLS,_frames_from_raw,_toy_fx_quotes,_receipt,_append_day

# Raw scenario inputs only. Each planned turn is a price observation, NOT
# a declared pivot, qualifying reaction, structure candidate, or rating.
KNOTS=(
 ("2021-01-01T00:00Z",104.0),("2021-06-01T12:00Z",108.0),("2021-11-15T12:00Z",100.0),
 ("2022-02-01T12:00Z",109.0),("2022-08-01T12:00Z",111.0),("2022-12-19T12:00Z",100.0),
 ("2023-04-01T12:00Z",110.0),("2023-11-01T12:00Z",112.0),("2024-02-12T12:00Z",100.0),
 ("2024-03-10T12:00Z",105.0),("2024-05-13T12:00Z",100.0),("2024-06-10T12:00Z",106.0),
 ("2024-08-12T12:00Z",100.0),("2024-09-09T12:00Z",107.0),("2024-11-11T12:00Z",100.0),
 ("2024-12-01T12:00Z",103.0),("2024-12-29T20:00Z",101.10),
 ("2024-12-30T20:00Z",100.85),("2024-12-31T20:00Z",100.40),
)
GAP_SCOPE={"lane":"SYNTHETIC_ONLY","instrument_id":ID,"source_id":SOURCE,"no_corporate_actions":True,
           "reference":"piecewise sparse-knot generated H4 toy source; no issuer or corporate actions"}
RETAIN={"D1":pd.Timestamp("2024-12-31T20:00Z")-pd.Timedelta(days=349),
        "H4":pd.Timestamp("2024-12-31T20:00Z")-pd.Timedelta(hours=4*349)}

def sparse_raw():
    dates=pd.DatetimeIndex([pd.Timestamp(t) for t,_ in KNOTS])
    idx=pd.date_range(dates[0],dates[-1],freq="4h")
    # Integer grid positions avoid interpolation floating timestamp error.
    locations=np.array([idx.get_loc(t) for t in dates],dtype=float)
    closes=np.interp(np.arange(len(idx)),locations,[v for _,v in KNOTS])
    opens=np.concatenate([closes[:1],closes[:-1]])
    return pd.DataFrame({"open":opens,"high":np.maximum(opens,closes)+.02,
        "low":np.minimum(opens,closes)-.02,"close":closes,"is_closed":True},index=idx)

def _event_source(raw):
    return raw.assign(instrument_id=ID,source_id=SOURCE,published_at=raw.index)

def _necessary_frozen(a):
    # Chronology of the not-yet-generated signal cannot be asserted yet.
    # Every actual structural, scope, role and observed version proof must
    # already hold before adding a signal bar.
    fields=("exact_actual_candidate_match","exact_complete_fusion_zone_match",
            "exact_complete_fusion_parent_match","complete_method_qualifications_verified",
            "complete_fusion_impact_closure_verified","exact_parent_rating_match",
            "exact_full_reaction_ledger_match","exact_frozen_version_match")
    return all(a.get(k) is True for k in fields)

def _metadata_reference(path, identity):
    """Read only the digest of a separate receipt; never infer a data grant."""
    p=Path(path)
    if not p.is_file():return {"path":str(p),"identity":identity,"status":"NOT_RUN"}
    return {"path":str(p),"identity":identity,"status":"SEPARATE_RECEIPT_PRESENT",
            "sha256":hashlib.sha256(p.read_bytes()).hexdigest(),"production_entitlement_inferred":False}

def _canonical_archive_event(event):
    """Preserve an actual qualified shared-consumer result, never mint one."""
    if event.get("synthetic_rule_eligible") is not True:return None
    receipt=event.get("canonical_synthetic_receipt") or {}
    manifest=receipt.get("manifest") or {}
    plan=event.get("synthetic_canonical_plan") or {}
    decision=event.get("synthetic_decision") or {}
    rankings=event.get("synthetic_rankings") or {}
    if (event.get("canonical_synthetic_status")!="SYNTHETIC_FORMAL_RULE_QUALIFIED"
            or event.get("formal_eligible") is not False or event.get("plans")!=[]
            or event.get("production_entitlement") is not False
            or manifest.get("instrument_id")!=ID or manifest.get("production_entitlement") is not False
            or manifest.get("relevant_d_count")!=0 or not receipt.get("proof_sha256")
            or plan.get("synthetic_scope_only") is not True or plan.get("production_entitlement") is not False
            or decision.get("instrument_id")!=ID or decision.get("eligible") is not True
            or not rankings.get("boards") or not rankings.get("counts")):
        raise ValueError("CANONICAL_SYNTHETIC_ARCHIVE_PROOF_MISSING")
    payload=clean({"lane":LANE,"formal_eligible":False,"production_entitlement":False,
            "instrument_id":ID,"event_kind":"SYNTHETIC_SHARED_FORMAL_RULE_QUALIFIED",
            "proof_receipt":receipt,"plan":plan,"decision":decision,"rankings":rankings})
    payload["archive_event_id"]=hashlib.sha256(json.dumps(payload,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()
    return payload

def run_sparse(registry,scope):
    if not scope.startswith("SYNTHETIC_ONLY|SPARSE|"):raise ValueError("isolated sparse toy scope required")
    raw=sparse_raw();freeze=raw.index[-1];frames=_frames_from_raw(raw);source=_event_source(raw)
    q,costs,contract=_toy_fx_quotes(raw,freeze)
    receipt=_receipt(frames,raw,freeze,contract)
    detected=calculate_automatic_structure(frames,freeze,event_frame=source,include_raw_evidence=True,
        registry=registry,registry_scope=scope,known_at=freeze)
    full=audit_full_fused_candidate_roles(frames,source,freeze,detected,instrument_id=ID,synthetic_gap_scope=GAP_SCOPE)
    if full.get("formal_eligible") or full.get("obstacle_set_verified"):raise AssertionError("candidate-only boundary")
    actual={z.zone_id:z for z in detected["zones"]["D1"] if z.active and z.role_status=="VALID" and z.kind=="support" and z.associated_mn_w1}
    p=float(frames["D1"].close.iloc[-1]);atr=float(detected["periods"]["D1"]["atr20"])
    candidates=[]
    for zid,z in actual.items():
        r=full["rows"][zid]
        distance=max(0.,z.zone_lower-p,p-z.zone_upper)/atr
        local=all(r.get(k) is True for k in ("all_actual_members_verified","local_ledger_verified","local_rating_exact"))
        parent=r.get("independent_parent_id")
        exact=bool(local and r.get("parent_link_exact") is True and parent and full["rows"][parent].get("parent_rating_exact") is True)
        candidates.append({"id":zid,"bounds":[z.zone_lower,z.zone_upper],"distance_atr":distance,
            "parent_id":z.parent_zone_id,"parent_stars":z.parent_stars,"local_exact":local,"parent_exact":exact})
    eligible=[r for r in candidates if r["parent_exact"] and r["distance_atr"]<=4]
    # An independently exact candidate is chosen only from pre-existing
    # complete raw scope. If none, the nearest actual is diagnostic ONLY.
    selected=min(eligible or candidates,key=lambda r:(r["distance_atr"],r["id"]),default=None)
    batch=registry.as_of(scope,freeze)
    audit=None;expected_version=None;z=None
    if selected is not None:
        z=actual[selected["id"]]
        rows=[x for x in (batch or {}).get("zones",[]) if x["timeframe"]=="D1" and x["kind"]==z.kind
            and (x["zone_lower"],x["zone_upper"])==(z.zone_lower,z.zone_upper)]
        expected_version=rows[0]["zone_version"] if len(rows)==1 else None
        audit=audit_frozen_zone_parent(frames,source,freeze,z.zone_id,instrument_id=ID,
            execution_tf="D1",signal_start=None,detected=detected,registry=registry,registry_scope=scope,
            expected_registry_version=expected_version,synthetic_gap_scope=GAP_SCOPE,include_subset_diagnostic=False)
    report={"lane":LANE,"formal_eligible":False,"market_data_rows":0,"status":"PARTIAL",
        "scenario":"SPARSE_DATED_RAW_KNOTS_V1","raw_input_knots":KNOTS,"generator_source":"src/production/integration/synthetic_sparse_scenario.py","generator_sha256":hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "generator_parameters":{"frequency":"4h","interpolation":"piecewise linear close by integer H4 position","open":"previous close","wick_price_units":.02},"freeze":str(freeze),
        "data_receipt":receipt,"synthetic_contract":contract,"full_fusion_audit":full,
        "actual_support_candidates":candidates,"independently_exact_linked_support_count":len(eligible),
        "selected_candidate":selected,"frozen_scope_audit":audit,"raw_rows":len(raw),
        "simulated_registry":{"lane":LANE,"simulated_clock":True,"production_entitlement":False,
              "scope":scope,"batch":batch,"expected_version":expected_version},
        "signal_created":False,"actual_strategy_adapter_status":"NOT_RUN","canonical_synthetic_status":"NOT_RUN",
        "synthetic_rule_eligible":False,"synthetic_canonical_plan":None,"events":[]}
    report["separate_evidence_references"]={
        "synthetic_parent_rejection_funnel":_metadata_reference("data/manifests/checkpoint18_parent_rejection_funnel.json","SYNTHETIC_FIXED_SOURCE_PARENT_DIAGNOSTIC"),
        "actual_data_authorization_preflight":_metadata_reference("data/manifests/actual_universe_preflight.json","ACTUAL_UNIVERSE_AUTHORIZATION_METADATA_ONLY")}
    blockers=[]
    if not eligible:blockers.append("NO_INDEPENDENT_EXACT_LINKED_SUPPORT_WITHIN_4ATR")
    if audit is None or not _necessary_frozen(audit):blockers.append("EXACT_FROZEN_COMPLETE_PARENT_SCOPE_NOT_VERIFIED")
    if not receipt["synthetic_gate"]["common_data_pass"]:blockers.append("INDEPENDENT_TOY_SOURCE_CONTRACT_FAILED")
    if not blockers:
        # Only an actually verified pre-event candidate can produce raw
        # signal and confirmation candles. No score/target/RR injected.
        from src.production.integration.automatic_strategy import QuoteArchiveInput,TimedCostInput,evaluate_scoped_synthetic_g
        lo=float(z.zone_lower)-.31*atr;o=max(float(z.zone_upper)+.3*atr,lo+1.15*atr)
        c=o+.055*atr;h=c+.04*atr;signal=freeze+pd.Timedelta(days=1)
        raw=_append_day(raw,signal,o,h,lo,c)
        pp=frames["D1"].iloc[-1];m=float((pp.open+pp.close)/2)
        cc=max(float(z.zone_upper),m,c)+.06*atr
        confirm=signal+pd.Timedelta(days=1)
        raw=_append_day(raw,confirm,c,max(c,cc)+.04*atr,min(c,cc)-.01*atr,cc)
        raw=_append_day(raw,confirm+pd.Timedelta(days=1),cc,cc+.02*atr,cc-.02*atr,cc)
        final=_frames_from_raw(raw);cutoff=raw.index[-1];source=_event_source(raw)
        q,costs,contract=_toy_fx_quotes(raw,cutoff)
        qa=QuoteArchiveInput(q,ID,"D1",SOURCE,"SYNTHETIC",q.index[0],cutoff,cutoff,
            contract["quote_checks"]["frequency"],contract["quote_checks"]["chronology"])
        ca={d:TimedCostInput(c,q.index[0],cutoff,cutoff) for d,c in costs.items()}
        event=evaluate_scoped_synthetic_g(final,source,qa,ca,{"instrument_id":ID,"symbol":SYMBOL,"asset_class":"TOY_FX","source_id":SOURCE},
            freeze=freeze,zone_id=z.zone_id,path="G1",cutoff=cutoff,tick_size=TICK,
            synthetic_gap_scope=GAP_SCOPE,synthetic_fixture=True,retained_bars=180,half_spread=.01,
            calendar_retain_from=RETAIN,observed_detector=detected,registry=registry,registry_scope=scope,
            expected_registry_version=expected_version)
        if event.get("formal_eligible") or event.get("plans"):raise AssertionError("formal promotion forbidden")
        report.update(signal_created=True,signal=str(signal),confirm=str(confirm),scoped_g_event=event,
                      final_data_receipt=_receipt(final,raw,cutoff,contract),
                      actual_strategy_adapter_status=event.get("canonical_synthetic_status","NOT_RUN"),
                      canonical_synthetic_status=event.get("canonical_synthetic_status","NOT_RUN"),
                      synthetic_rule_eligible=event.get("synthetic_rule_eligible") is True,
                      synthetic_canonical_plan=event.get("synthetic_canonical_plan"))
        if report["synthetic_rule_eligible"]:
            if event.get("canonical_synthetic_status")!="SYNTHETIC_FORMAL_RULE_QUALIFIED" or not event.get("canonical_synthetic_receipt") or not event.get("synthetic_canonical_plan"):
                raise AssertionError("isolated positive requires actual canonical proof")
            report["synthetic_diagnostic_decision"]=event.get("synthetic_decision")
            report["synthetic_diagnostic_rankings"]=event.get("synthetic_rankings")
            report["events"].append(_canonical_archive_event(event))
        blockers.extend(event.get("reasons",[]))
    scope=(report.get("scoped_g_event") or {}).get("scope_proof") or {}
    report["qualification_funnel_counts"]={
        "complete_selected_parent":{"count":int(audit is not None and _necessary_frozen(audit)),
                                    "status":"VERIFIED" if audit is not None and _necessary_frozen(audit) else "BLOCKED"},
        "confirmed_first_obstacle":{"count":int(scope.get("scoped_synthetic_barrier_verified") is True and scope.get("scope_disposition")=="AUDITED_NEAREST"),
                                    "status":"VERIFIED" if scope.get("scoped_synthetic_barrier_verified") is True and scope.get("scope_disposition")=="AUDITED_NEAREST" else "BLOCKED" if scope else "NOT_RUN"},
        "automatic_synthetic_formal_rule_positive":{"count":int(report["synthetic_rule_eligible"]),"status":report["canonical_synthetic_status"]},
        "real_formal_samples":{"count":0,"status":"NOT_RUN_SYNTHETIC_LANE"}}
    asset={"instrument_id":ID,"symbol":SYMBOL,"name":"Sparse raw toy scenario","pool":"global",
       "asset_class":"FX","lane":LANE,"quality_grade":None,"checks_passed":None,
       "structure_qualified":False,"zone_valid":False,"pa_status":"NOT_RUN","g_status":"NOT_RUN",
       "pa_analysis_completed":False,"g_analysis_completed":False}
    decision=combine_asset(asset,[]);rank=rank_boards([decision])
    report.update(blockers=blockers,rows=[decision],boards=rank["boards"],board_counts=rank["counts"],
       metrics=status_statistics([decision]),limitations=["Synthetic sparse raw source, no production entitlement.",
       "A diagnostic nearest actual candidate never substitutes for an independently exact linked parent.",
       "Formal opportunity boards unchanged."])
    return clean(report)

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--output",required=True);args=p.parse_args()
    out=Path(args.output)/"SYNTHETIC_ONLY";out.mkdir(parents=True,exist_ok=True)
    rd=Path(tempfile.mkdtemp(prefix="sparse-observed-registry-",dir=out));rp=rd/"synthetic-zone-registry.sqlite"
    with ZoneRegistry(rp) as registry:r=run_sparse(registry,"SYNTHETIC_ONLY|SPARSE|"+rd.name)
    r["synthetic_registry_file"]={"path":str(rp),"sha256":hashlib.sha256(rp.read_bytes()).hexdigest(),
          "simulated_clock":True,"production_entitlement":False}
    body=json.dumps(r,ensure_ascii=False,sort_keys=True,indent=2,allow_nan=False)
    f=out/("sparse-knot-"+hashlib.sha256(body.encode()).hexdigest()[:16]+".json")
    with f.open("x",encoding="utf-8") as fp:fp.write(body+"\n")
    a=archive_synthetic(r,args.output)
    print(json.dumps({"report":str(f),"archive":str(a),"signal_created":r["signal_created"],"blockers":r["blockers"]},ensure_ascii=False))
