"""Designed raw synthetic PA/G scenario, not market data or formal approval.

The same continuous 4h quote source creates every higher-period candle;
scenario inputs derive from prior computed support geometry. Independent
method/obstacle review must succeed before an adapter may qualify a plan.
"""
from dataclasses import asdict
from math import isfinite
from pathlib import Path
import hashlib
import json
import pandas as pd
from src.production.integration.synthetic_pipeline import (
    LANE,nested_synthetic_frames,synthetic_quote_stream,synthetic_cost_basis)
from src.production.structure.automatic import calculate_automatic_structure
from src.production.__main__ import clean
from src.production.pa import PAContext,ZoneEvidence,ObstacleEvidence,evaluate_pa
from src.production.g import FrozenZone,Obstacle,replay_g,CommonEvidence
from src.production.costs import review_cost_basis,rr_metrics
from src.production.data.quality import gate,CHECKS,validate_bars,MINIMUM

SOURCE="SYNTHETIC_CONTINUOUS_4H"
ID="SYNTHETIC_RAW_SCENARIO"
SYMBOL=ID
COLS=["open","high","low","close","is_closed"]
TICK=.00001


def _aggregate(raw):
    """Aggregate only exact complete continuous test calendar groups."""
    out={}
    for tf,freq in (("MN","ME"),("W1","W-SUN"),("D1","D")):
        g=raw.assign(end=raw.index).resample(freq).agg(
            dict(open="first",high="max",low="min",close="last",is_closed="all",end="last"))
        g["n"]=raw.resample(freq).size()
        # use independent calendar count; no fill or partial groups
        expected=([i.days_in_month*6 for i in g.index] if tf=="MN" else [42 if tf=="W1" else 6]*len(g))
        g=g.loc[g.n.eq(expected) & g.is_closed].set_index("end")[COLS]
        base=pd.Timestamp("2024-12-31T20:00Z")
        out[tf]=g.loc[g.index>=base-pd.Timedelta(days=349)] if tf=="D1" else g
    out["H4"]=raw.loc[raw.index>=pd.Timestamp("2024-12-31T20:00Z")-pd.Timedelta(hours=4*349)].copy()
    return out


def _frames_from_raw(raw):
    frames=_aggregate(raw)
    for tf,frame in frames.items():
        starts=[]
        for end in frame.index:
            if tf=="H4":start=end-pd.Timedelta(hours=4)
            elif tf=="D1":start=end-pd.Timedelta(days=1)
            elif tf=="W1":start=end-pd.Timedelta(days=7)
            else:start=end-pd.Timedelta(days=end.days_in_month)
            starts.append(start)
        frame["bar_start"]=starts;frame["bar_end"]=frame.index;frame["published_at"]=frame.index
        frame["instrument_id"]=ID;frame["source_id"]=SOURCE;frame["timeframe"]=tf;frame["timezone"]="UTC"
    return frames


def _append_day(raw, end, o,h,l,c):
    """Generate six contiguous H4 observations with exact daily extrema."""
    if not l<=min(o,c)<=max(o,c)<=h:raise ValueError("scenario OHLC invalid")
    idx=pd.date_range(end=end,periods=6,freq="4h")
    if idx[0]!=raw.index[-1]+pd.Timedelta(hours=4):raise ValueError("test calendar gap")
    # Explicit deterministic path; not reconstructed from actual market OHLC.
    knots=(o,(o+l)/2,l,(l+h)/2,h,(h+c)/2,c)
    bars=[(a,max(a,b),min(a,b),b,True) for a,b in zip(knots,knots[1:])]
    return pd.concat([raw,pd.DataFrame(bars,index=idx,columns=COLS)])


def scenario_raw(confirm_extra_atr=0., *, gapless_approach=False,history_drift=0.,history_shape="baseline",registry=None,registry_scope=None):
    if registry is not None and (not isinstance(registry_scope,str) or not registry_scope.startswith("SYNTHETIC_ONLY|")):
        raise ValueError("synthetic registry scope required")
    if not isfinite(confirm_extra_atr) or confirm_extra_atr<0:raise ValueError("invalid designed scenario perturbation")
    if not isfinite(history_drift):raise ValueError("invalid raw history drift")
    f,raw,base=nested_synthetic_frames()
    raw=raw.loc[raw.index<=base,COLS].copy()
    if history_shape not in ("baseline","wide_cycle","triangle_phase"):raise ValueError("unknown raw history shape")
    if history_shape=="wide_cycle":
        import numpy as np
        t=np.arange(len(raw))/6
        x=100+3*np.sin(t*2*np.pi/220)+.7*np.sin(t*2*np.pi/12)
        raw.loc[:,["open","high","low","close"]]=np.array([x-.05,x+.22,x-.22,x+.05]).T
    if history_shape=="triangle_phase":
        import numpy as np
        t=np.arange(len(raw))/6
        def tri(period,phase):return 1-4*np.abs((t/period+phase-t[-1]/period)%1-.5)
        x=100+3*tri(75,.08)+.5*tri(11,.10)
        raw.loc[:,["open","high","low","close"]]=np.array([x-.01,x+.04,x-.04,x+.01]).T
    if history_drift:
        # Explicit raw generator experiment: additive deterministic drift per
        # day on every OHLC value before any higher-period aggregation.
        offset=(raw.index-raw.index[0])/pd.Timedelta(days=1)*history_drift
        raw.loc[:,["open","high","low","close"]]=raw[["open","high","low","close"]].add(offset,axis=0)
        f=_frames_from_raw(raw)
    if history_shape!="baseline" and not history_drift:f=_frames_from_raw(raw)
    # The registry is optional, strictly toy clock, and observed before any
    # approach/signal rows are generated. No historical market backdating.
    if registry is not None:f=_frames_from_raw(raw)
    initial=calculate_automatic_structure(f,base,event_frame=raw,include_raw_evidence=bool(history_drift) or registry is not None,
        registry=registry,registry_scope=registry_scope,known_at=base if registry is not None else None)
    v=initial["strategy_candidate_view"]
    atr=float(initial["periods"]["D1"]["atr20"]);price=float(f["D1"].close.iloc[-1])
    supports=[z for z in v["reaction_proven_zones"]["D1"] if z.kind=="support" and z.associated_mn_w1]
    if not supports:return raw,_frames_from_raw(raw),base,initial,None,None,None
    if history_drift:
        # Scenario-selection only, not a strategy gate. Choose a computed
        # support whose projected test-close lies outside raw density boxes.
        # If none, preserve closest case; the reviewer still rejects later
        # barriers normally and never skips one for a more flattering RR.
        density=[x for methods in initial["raw_method_evidence"].values() for x in methods["density"]]
        def design_key(z):
            projected=float(z.zone_upper)+.35*atr
            contained=any(float(x.zone_lower)<=projected<=float(x.zone_upper) for x in density)
            return (contained,max(0.,z.zone_lower-price,price-z.zone_upper),z.zone_id)
        anchor=min(supports,key=design_key)
    else:anchor=min(supports,key=lambda z:(max(0.,z.zone_lower-price,price-z.zone_upper),z.zone_id))
    top=float(anchor.zone_upper);base_min=float(anchor.zone_lower)
    # Three synthetic descending daily closes entirely above computed support.
    # Scenario design uses actual earlier structure, not a prefilled score.
    closes=[top+1.9*atr,top+1.2*atr,top+.24*atr] if history_shape=="triangle_phase" else [top+1.4*atr,top+.85*atr,top+.24*atr]
    for i,c in enumerate(closes,1):
        o=(float(raw.close.iloc[-1]) if gapless_approach else top+1.65*atr) if i==1 else closes[i-2]
        raw=_append_day(raw,base+pd.Timedelta(days=i),o,max(o,c)+.05*atr,min(o,c)-.04*atr,c)
    freeze=raw.index[-1];prior_frames=_frames_from_raw(raw)
    prior=calculate_automatic_structure(prior_frames,freeze,event_frame=raw,
        include_raw_evidence=registry is not None,registry=registry,registry_scope=registry_scope,
        known_at=freeze if registry is not None else None)
    v=prior["strategy_candidate_view"]
    candidates=[z for z in v["reaction_proven_zones"]["D1"] if z.kind=="support" and z.associated_mn_w1
        and float(z.zone_upper)<min(closes) and max(0.,float(z.zone_lower)-base_min,top-float(z.zone_upper))<=atr]
    if not candidates:
        # Do not use a zone that did not exist at the actual freeze.
        return raw,prior_frames,freeze,prior,None,None,None
    z=min(candidates,key=lambda z:(abs(float(z.zone_upper)-top),z.zone_id))
    atr=float(prior["periods"]["D1"]["atr20"])
    lo=float(z.zone_lower)-.31*atr
    o=max(float(z.zone_upper)+.3*atr,lo+1.15*atr)
    c=o+.055*atr;h=c+.04*atr
    signal=freeze+pd.Timedelta(days=1)
    raw=_append_day(raw,signal,o,h,lo,c)
    # Causal later close crosses P midpoint and support boundary; target and
    # protection are not stipulated here. Those belong to strategy engine.
    p=prior_frames["D1"].iloc[-1];m=float((p.open+p.close)/2)
    cc=max(float(z.zone_upper),m,c)+(.06+confirm_extra_atr)*atr
    confirm=signal+pd.Timedelta(days=1)
    raw=_append_day(raw,confirm,c,max(c,cc)+.04*atr,min(c,cc)-.01*atr,cc)
    # Next complete candle guarantees first quote strictly after confirmation
    # and intentionally small range, not a future return target.
    cutoff=confirm+pd.Timedelta(days=1)
    raw=_append_day(raw,cutoff,cc,cc+.02*atr,cc-.02*atr,cc)
    return raw,_frames_from_raw(raw),freeze,prior,z,signal,confirm


def _exact_subset_geometry_matches(frozen,views):
    """A necessary prefilter only: overlap is never an exact match."""
    return [(i,x,z) for i,x in frozen for z in views if z.kind=="support"
            and tuple(map(float,x["bounds"]))==(float(z.zone_lower),float(z.zone_upper))]


def exact_subset_scenario_raw(confirm_extra_atr=.6):
    """One raw approach driven by independent linked horizontal evidence.

    No waveform tuning or detector-only parent substitution. The actual
    detector's frozen region must independently match the reviewed subset;
    if not, stop before inventing a signal from an unproved zone.
    """
    from src.production.structure.fusion_audit import independently_fuse_verified_horizontal_subset
    _,raw,base=nested_synthetic_frames()
    raw=raw.loc[raw.index<=base,COLS].copy()
    frames=_frames_from_raw(raw)
    scope={"lane":"SYNTHETIC_ONLY","instrument_id":ID,"source_id":SOURCE,
           "no_corporate_actions":True,"reference":"generated continuous 4h toy OHLC; no issuer or corporate actions"}
    def audited(raw,frames,at):
        detected=calculate_automatic_structure(frames,at,event_frame=raw,include_raw_evidence=True)
        event_source=raw.assign(instrument_id=ID,source_id=SOURCE,published_at=raw.index)
        subset=independently_fuse_verified_horizontal_subset(frames,event_source,at,detected,
                   instrument_id=ID,synthetic_gap_scope=scope,include_payload=True)
        return detected,event_source,subset
    evidence={"lane":LANE,"formal_eligible":False,"selection":"INDEPENDENT_VERIFIED_LINKED_HORIZONTAL_SUBSET"}
    initial,source,subset=audited(raw,frames,base)
    evidence["initial_subset"]=clean(subset)
    p=float(frames["D1"].close.iloc[-1]);atr=float(initial["periods"]["D1"]["atr20"])
    linked=[(sid,r) for sid,r in subset["subset_payload"].items() if r["kind"]=="support" and r["timeframe"]=="D1"
              and r.get("parent") and r.get("parent_stars",0)>=3.5]
    evidence["initial_linked_support_count"]=len(linked)
    if not linked:
        evidence["blocked_reason"]="NO_INDEPENDENT_LINKED_HORIZONTAL_SUPPORT"
        return raw,frames,base,initial,None,None,None,evidence
    def distance(r):return max(0.,r["bounds"][0]-p,p-r["bounds"][1])
    sid,r=min(linked,key=lambda x:(distance(x[1]),x[0]))
    evidence["initial_selected_subset"]={"id":sid,**clean(r),"distance_atr":distance(r)/atr}
    # Only a test-fixture selection, no formal zone assignment.
    lo,top=map(float,r["bounds"])
    closes=[top+1.9*atr,top+1.2*atr,top+.24*atr]
    for i,c in enumerate(closes,1):
        o=float(raw.close.iloc[-1]) if i==1 else closes[i-2]
        raw=_append_day(raw,base+pd.Timedelta(days=i),o,max(o,c)+.05*atr,min(o,c)-.04*atr,c)
    freeze=raw.index[-1];frames=_frames_from_raw(raw)
    prior,source,subset2=audited(raw,frames,freeze)
    evidence["freeze_subset"]=clean(subset2)
    atr=float(prior["periods"]["D1"]["atr20"])
    # Independent linked support membership at exact pre-signal cutoff.
    frozen=[(sid2,x) for sid2,x in subset2["subset_payload"].items()
         if x["kind"]=="support" and x["timeframe"]=="D1" and x.get("parent")
         and x.get("parent_stars",0)>=3.5 and x["bounds"][1]<min(closes)
         and max(0.,lo-x["bounds"][1],x["bounds"][0]-top)<=atr]
    evidence["freeze_linked_support_candidates"]=[{"id":i,**clean(x)} for i,x in frozen]
    # Exact geometry only prefilter. The independent audit below must also
    # prove constituents, ratings, reaction ledgers and linked parent.
    views=prior["strategy_candidate_view"]["zones"]["D1"]
    matches=_exact_subset_geometry_matches(frozen,views)
    evidence["freeze_exact_geometry_matches"]=[{"subset_id":i,"detector_zone_id":z.zone_id} for i,x,z in matches]
    if not matches:
        evidence["blocked_reason"]="NO_EXACT_DETECTOR_GEOMETRY_MATCH_TO_FROZEN_LINKED_SUBSET"
        actual=[z for z in views if z.kind=="support" and z.active and z.role_status=="VALID"]
        evidence["freeze_actual_detector_supports"]=[{"id":z.zone_id,"bounds":[float(z.zone_lower),float(z.zone_upper)],
            "parent":z.parent_zone_id,"parent_stars":z.parent_stars,"evidence_types":z.evidence_types} for z in actual]
        if frozen and actual:
            # Diagnostic nearest actual zone only; NEVER replace the selected
            # independent support or generate a signal from this mismatch.
            pairs=[(abs(float(x["bounds"][0])-float(z.zone_lower))+abs(float(x["bounds"][1])-float(z.zone_upper)),
                i,x,z) for i,x in frozen for z in actual]
            _,i,x,z=min(pairs,key=lambda item:(item[0],item[1],item[3].zone_id))
            from src.production.structure.frozen_audit import audit_frozen_zone_parent
            a=audit_frozen_zone_parent(frames,source,freeze,z.zone_id,instrument_id=ID,
                 execution_tf="D1",signal_start=None,detected=prior,synthetic_gap_scope=scope)
            evidence["nearest_geometry_mismatch_audit"]={"subset_id":i,"detector_zone_id":z.zone_id,
                 "subset_bounds":x["bounds"],"actual_bounds":[float(z.zone_lower),float(z.zone_upper)],"audit":clean(a)}
        return raw,frames,freeze,prior,None,None,None,evidence
    i,x,z=min(matches,key=lambda item:(abs(float(item[1]["bounds"][1])-top),item[0],item[2].zone_id))
    from src.production.structure.frozen_audit import audit_frozen_zone_parent
    a=audit_frozen_zone_parent(frames,source,freeze,z.zone_id,instrument_id=ID,execution_tf="D1",
         signal_start=None,detected=prior,synthetic_gap_scope=scope)
    evidence["freeze_exact_parent_audit"]=clean(a)
    # The exact-match API must affirm independent support/parent proof.
    # A blocked registry/version or missing identity never becomes a pass.
    if not isinstance(a,dict) or not all(a.get(k) is True for k in ("exact_actual_candidate_match","exact_subset_zone_match","exact_subset_parent_match","exact_parent_rating_match","exact_full_reaction_ledger_match")):
        evidence["blocked_reason"]="FROZEN_EXACT_ZONE_PARENT_PROOF_NOT_ESTABLISHED"
        return raw,frames,freeze,prior,None,None,None,evidence
    # Raw signal/confirm designed from the independently matched geometry.
    lo=float(z.zone_lower)-.31*atr;o=max(float(z.zone_upper)+.3*atr,lo+1.15*atr)
    c=o+.055*atr;h=c+.04*atr;signal=freeze+pd.Timedelta(days=1)
    raw=_append_day(raw,signal,o,h,lo,c)
    pp=frames["D1"].iloc[-1];m=float((pp.open+pp.close)/2)
    cc=max(float(z.zone_upper),m,c)+(.06+confirm_extra_atr)*atr
    confirm=signal+pd.Timedelta(days=1)
    raw=_append_day(raw,confirm,c,max(c,cc)+.04*atr,min(c,cc)-.01*atr,cc)
    raw=_append_day(raw,confirm+pd.Timedelta(days=1),cc,cc+.02*atr,cc-.02*atr,cc)
    final_frames=_frames_from_raw(raw)
    _,signal_source,signal_subset=audited(raw,final_frames,signal)
    evidence["signal_subset"]=clean(signal_subset)
    exact=audit_frozen_zone_parent(final_frames,signal_source,freeze,z.zone_id,instrument_id=ID,execution_tf="D1",
        signal_start=signal,detected=prior,synthetic_gap_scope=scope)
    evidence["exact_frozen_parent_with_signal_chronology"]=clean(exact)
    return raw,final_frames,freeze,prior,z,signal,confirm,evidence


def _toy_fx_quotes(raw,cutoff):
    """Toy FX contract: continuous mid OHLC, quantized execution bid/ask.

    Quote conversion is explicit and checked against theoretical mids. This
    intentionally synthetic contract supplies no broker/source entitlement.
    """
    import numpy as np
    raw_window=raw.iloc[-180:]
    q=synthetic_quote_stream(raw_window)
    theoretical=q.mid.copy()
    for side in ("bid","ask"):
        q[side]=(q[side]/TICK).round()*TICK
    q["mid"]=(q.bid+q.ask)/2
    costs={d:synthetic_cost_basis(ID,d,q) for d in ("long","short")}
    quote_checks={
       "identity":set(q.lane)=={LANE},
       "chronology":q.index.is_unique and q.index.is_monotonic_increasing and q.index[-1]==cutoff,
       "frequency":len(q)==4*len(raw_window),
       "two_sided":bool(((q.ask>q.bid)&(q.bid>0)).all()),
       "tick_grid":all(bool(np.allclose(q[x]/TICK,np.round(q[x]/TICK),rtol=0,atol=1e-7)) for x in ("bid","ask")),
       "rounding_tolerance":bool(((q.mid-theoretical).abs()<=TICK/2+1e-10).all()),
       "fixed_spread":bool(np.allclose(q.ask-q.bid,.02,rtol=0,atol=1e-10)),
       "cost_model":all(review_cost_basis(c).status=="SYNTHETIC_VERIFIED" for c in costs.values())}
    from src.production.integration.synthetic_calendar_audit import audit_continuous_quotes
    independent_quote=audit_continuous_quotes(raw,q,cutoff,retained_bars=180,tick_size=TICK,half_spread=.01)
    quote_checks["independent_exact_tape"]=independent_quote["verified"] is True
    contract={"lane":LANE,"instrument_id":ID,"asset_class":"TOY_FX",
       "price_convention":"continuous synthetic mid OHLC; bid/ask rounded to stated execution tick",
       "tick":TICK,"quote_frequency":"4 explicitly simulated ticks per completed synthetic 4h bar",
       "session":"continuous 4h synthetic UTC test calendar only",
       "source_id":SOURCE,"corporate_actions":"none: generated synthetic price path; no issuer or adjustment transform",
       "cost_basis":{d:clean(c) for d,c in costs.items()},"quote_checks":quote_checks,"independent_quote_audit":independent_quote,
       "special_fields_verified_in_simulator":all(quote_checks.values()),"production_entitlement":False}
    return q,costs,contract


def _receipt(frames,raw,cutoff,contract):
    expected_raw=pd.date_range(raw.index[0],raw.index[-1],freq="4h")
    checks={};per={}
    for tf,f in frames.items():
        starts=f.bar_start
        # Each retained higher-period bar must be independently reconstructable
        # from raw exact intervals and extrema, with no overlap or omission.
        same=True
        for _,r in f.iterrows():
            rr=raw.loc[(raw.index>r.bar_start)&(raw.index<=r.bar_end)]
            expected=pd.date_range(r.bar_start+pd.Timedelta(hours=4),r.bar_end,freq="4h")
            if not rr.index.equals(expected) or rr.empty or (float(rr.open.iloc[0]),float(rr.high.max()),float(rr.low.min()),float(rr.close.iloc[-1]))!=tuple(float(r[k]) for k in ("open","high","low","close")):
                same=False;break
        _,_,quality=validate_bars(f.to_dict("records"),cutoff,expected_starts=starts)
        per[tf]={"reconstructed_from_finest":same,"rows":len(f),"quality":quality}
    checks["identity"]=all(set(f.instrument_id)=={ID} and set(f.source_id)=={SOURCE} for f in frames.values())
    checks["freshness"]=frames["D1"].index[-1]==cutoff and frames["H4"].index[-1]==cutoff
    checks["periods"]=all(len(frames[t])>=MINIMUM[t] for t in MINIMUM)
    from src.production.integration.synthetic_calendar_audit import audit_continuous_calendar
    base=pd.Timestamp("2024-12-31T20:00Z")
    calendar_audit=audit_continuous_calendar(raw,frames,cutoff,ID,SOURCE,
        retain_from={"D1":base-pd.Timedelta(days=349),"H4":base-pd.Timedelta(hours=4*349)})
    checks["continuity"]=calendar_audit["verified"] is True and raw.index.equals(expected_raw) and all(q["reconstructed_from_finest"] and q["quality"]["continuity_verified"] for q in per.values())
    # Synthetic generic instrument intentionally has no venue special fields;
    # actual formal quality has no production entitlement by design.
    checks["special_fields"]=contract.get("special_fields_verified_in_simulator") is True
    return {"lane":LANE,"calendar_start":str(expected_raw[0]),"calendar_end":str(expected_raw[-1]),
       "expected_4h_count":len(expected_raw),"actual_4h_count":len(raw),"periods":per,"independent_calendar_audit":calendar_audit,"synthetic_gate":gate(checks,base_verified=True)}


def run_scenario(confirm_extra_atr=0., *, independent_review=False,gapless_approach=False,history_drift=0.,history_shape="baseline",scoped_review=False,exact_subset=False,full_repair_review=False,registry=None,registry_scope=None):
    if full_repair_review and (registry is None or exact_subset or not independent_review or not scoped_review):
        raise ValueError("full repair review requires its own observed synthetic registry and independent scope")
    if exact_subset:
        raw,frames,freeze,prior,z,signal,confirm,subset_evidence=exact_subset_scenario_raw(confirm_extra_atr)
    else:
        subset_evidence=None
        raw,frames,freeze,prior,z,signal,confirm=scenario_raw(confirm_extra_atr,gapless_approach=gapless_approach,history_drift=history_drift,history_shape=history_shape,registry=registry,registry_scope=registry_scope)
    cutoff=raw.index[-1]
    quotes,costs,contract=_toy_fx_quotes(raw,cutoff)
    receipt=_receipt(frames,raw,cutoff,contract)
    report={"lane":LANE,"formal_eligible":False,"market_data_rows":0,"status":"PARTIAL",
        "scenario_confirm_extra_atr":confirm_extra_atr,"scenario_gapless_approach":gapless_approach,"scenario_history_drift_per_day":history_drift,"scenario_history_shape":history_shape,"freeze":str(freeze),"signal":str(signal),"confirm":str(confirm),"cutoff":str(cutoff),
        "data_receipt":receipt,"quote_count":len(quotes),"synthetic_contract":contract,
        "costs":{d:clean(review_cost_basis(c)) for d,c in costs.items()},
        "actual_strategy_adapter_status":"NOT_RUN","events":[],"independent_subset_scenario":subset_evidence,"full_repair_review_requested":full_repair_review}
    if z is None:
        report["blockers"]=[(subset_evidence or {}).get("blocked_reason","NO_SAME_DIRECTION_PARENT_CANDIDATE_AT_EXACT_PRE_EVENT_CUTOFF")]
        from src.production.decisions import combine_asset,rank_boards
        from src.production.reporting import status_statistics
        asset={"instrument_id":ID,"symbol":SYMBOL,"name":"Synthetic raw scenario",
            "pool":"global","asset_class":"FX","lane":LANE,"quality_grade":None,"checks_passed":None,
            "structure_qualified":False,"zone_valid":False,"pa_status":"NOT_RUN","g_status":"NOT_RUN",
            "pa_analysis_completed":False,"g_analysis_completed":False}
        decision=combine_asset(asset,[]);ranks=rank_boards([decision])
        report.update(rows=clean([decision]),boards=clean(ranks["boards"]),board_counts=ranks["counts"],
            metrics=clean(status_statistics([decision])),limitations=["Synthetic test source only.",
            "Independent pre-event zone/parent match missing; signal creation and strategies NOT_RUN, not NO_SIGNAL."])
        return report
    signal_structure=calculate_automatic_structure(frames,signal,event_frame=raw,include_raw_evidence=full_repair_review)
    sv=signal_structure["strategy_candidate_view"]
    obs=[b for zs in sv["reaction_proven_zones"].values() for b in zs]
    b=frames["D1"];si=b.index.get_loc(signal);fi=b.index.get_loc(freeze)
    ze=ZoneEvidence.from_structure(z,source_verified=None)
    po=tuple(ObstacleEvidence.from_structure(x,evidence_verified=None) for x in obs)
    go=tuple(Obstacle(x.zone_id,x.zone_lower,x.zone_upper,x.kind,x.zone_stars,
            "horizontal" if "horizontal" in x.evidence_types else "density",None,si,None) for x in obs)
    pa=evaluate_pa(b,"long",si,ze,po,PAContext(SYMBOL,"D1",analysis_cutoff=cutoff),pattern_name="PINBAR")
    g=replay_g(b,FrozenZone.from_structure(z,b,frozen_idx=fi,valid=None),go,
                instrument=SYMBOL,timeframe="D1",tick_size=TICK,obstacles_complete=False,
                history_complete=False)["G1"]
    if pa.eligible=="TRUE" or g.status=="ELIGIBLE":raise AssertionError("unreviewed candidate promoted")
    from src.production.integration.automatic_strategy import evaluate_synthetic_candidate_core
    bridge=evaluate_synthetic_candidate_core(frames,"D1",{freeze:prior,signal:signal_structure},
        cutoff,instrument=SYMBOL,tick_size=TICK,synthetic_fixture=True)
    if bridge["plans"] or bridge["formal_eligible"]:raise AssertionError("diagnostic bridge promoted unreviewed plans")
    # Independent executable quote facts: actual first simulated quote after
    # bar-close confirmation and latest available simulated quote. Any RR is
    # provisional geometry only; no formal verified nearest-obstacle result.
    after=quotes.loc[quotes.index>confirm] if confirm is not None else quotes.iloc[:0]
    if not after.empty:
        report["simulated_quote_receipt"]={"first_after_confirmation_at":str(after.index[0]),
            "first_bid":float(after.bid.iloc[0]),"first_ask":float(after.ask.iloc[0]),
            "current_at":str(quotes.index[-1]),"current_bid":float(quotes.bid.iloc[-1]),
            "current_ask":float(quotes.ask.iloc[-1]),"first_after_confirmation_matches_calendar":after.index[0]==confirm+pd.Timedelta(seconds=1)}
        if g.target is not None and g.stop is not None:
            report["g_provisional_geometry_rr"]=rr_metrics(direction="long",plan_entry=float(after.ask.iloc[0]),
                 reference_price=float(after.ask.iloc[0]),current_price=float(quotes.ask.iloc[-1]),
                 stop=g.stop,target=g.target,cost_basis=costs["long"])
            report["g_provisional_geometry_rr"]["formal_verified"]=False
    if independent_review:
        from src.production.structure.reviewer import review_automatic_structure
        event_source=raw.assign(instrument_id=ID,source_id=SOURCE,published_at=raw.index)
        independent={};review_objects={}
        gap_scope={"lane":"SYNTHETIC_ONLY","instrument_id":ID,"source_id":SOURCE,
                   "no_corporate_actions":True,"reference":"generated continuous 4h toy OHLC; no issuer or corporate actions"}
        for label,at in (("freeze",freeze),("signal",signal)):
            rr=review_automatic_structure(frames,at,instrument_id=ID,event_frame=event_source,
                synthetic_gap_scope=gap_scope)
            if not rr.proof_bound() or rr.formal_eligible or rr.obstacle_set_verified:
                raise AssertionError("unreviewed scenario unexpectedly established formal proof")
            independent[label]=clean(rr)
            review_objects[label]=rr
        report["independent_structure_review"]=independent
        if full_repair_review:
            # Actual full detector membership at the two exact cutoffs, not
            # substitution of a separately rated horizontal subset.
            from src.production.structure.full_fusion_audit import audit_full_fused_candidate_roles
            from src.production.structure.frozen_audit import audit_frozen_zone_parent
            full={}
            for label,at,detector in (("freeze",freeze,prior),("signal",signal,signal_structure)):
                receipt_full=audit_full_fused_candidate_roles(frames,event_source,at,detector,
                    instrument_id=ID,synthetic_gap_scope=gap_scope)
                if receipt_full.get("formal_eligible") or receipt_full.get("obstacle_set_verified"):
                    raise AssertionError("synthetic candidate membership cannot confer formal authority")
                full[label]=clean(receipt_full)
            report["actual_full_fused_audit"]=full
            batch=registry.as_of(registry_scope,freeze)
            matches=[r for r in (batch or {}).get("zones",[]) if r["timeframe"]==z.timeframe and r["kind"]==z.kind
                     and (r["zone_lower"],r["zone_upper"])==(z.zone_lower,z.zone_upper)]
            expected_version=matches[0]["zone_version"] if len(matches)==1 else None
            frozen=audit_frozen_zone_parent(frames,event_source,freeze,z.zone_id,instrument_id=ID,
                execution_tf="D1",signal_start=signal,detected=prior,registry=registry,registry_scope=registry_scope,
                expected_registry_version=expected_version,synthetic_gap_scope=gap_scope,include_subset_diagnostic=False)
            report["actual_frozen_parent_audit"]=clean(frozen)
            report["observed_synthetic_registry"]={"lane":LANE,"simulated_clock":True,"production_entitlement":False,
                 "scope":registry_scope,"batch":clean(batch),"expected_registry_version":expected_version}
        if scoped_review:
            from src.production.integration.automatic_strategy import validate_scoped_first_barrier
            sr=validate_scoped_first_barrier(frames,event_source,review_objects["signal"],instrument_id=ID,
                cutoff=signal,execution_tf="D1",direction="long",origin=float(b.close.iloc[si]),
                synthetic_gap_scope=gap_scope,synthetic_fixture=True,
                calendar_retain_from={"D1":pd.Timestamp("2024-12-31T20:00Z")-pd.Timedelta(days=349),"H4":pd.Timestamp("2024-12-31T20:00Z")-pd.Timedelta(hours=4*349)})
            if sr.get("formal_eligible") or sr.get("first_obstacle_verified"):
                raise AssertionError("synthetic scoped barrier must not promote formal proof")
            report["scoped_synthetic_barrier_audit"]=clean(sr)
        if g.stop is not None and g.confirmation_idx is not None:
            from src.production.integration.automatic_strategy import diagnose_reviewed_rr,QuoteArchiveInput,TimedCostInput
            quote_archive=QuoteArchiveInput(quotes,ID,"D1",SOURCE,"SYNTHETIC",quotes.index[0],cutoff,cutoff,
                contract["quote_checks"]["frequency"],contract["quote_checks"]["chronology"])
            cost_archive={d:TimedCostInput(c,quotes.index[0],cutoff,cutoff) for d,c in costs.items()}
            rr_diag=diagnose_reviewed_rr(frames,event_source,review_objects["signal"],quote_archive,cost_archive,
                {"instrument_id":ID,"symbol":SYMBOL},"D1",cutoff,direction="long",signal_at=signal,
                entry_after=b.index[g.confirmation_idx],stop=g.stop,tick_size=TICK,synthetic_fixture=True,
                synthetic_gap_scope=gap_scope)
            if rr_diag.get("formal_eligible") or rr_diag.get("formal_rr") is not None:
                raise AssertionError("raw audited candidate must not be formal RR")
            report["reviewed_raw_barrier_rr_diagnostic"]=clean(rr_diag)
            if full_repair_review:
                # Re-run scoped event only when independent same-scope proofs
                # both affirm the actual selected zone and first barrier.
                fr=report["actual_frozen_parent_audit"]
                sr=report.get("scoped_synthetic_barrier_audit",{})
                if (fr.get("all_candidate_match_checks") is True and expected_version is not None
                        and sr.get("scope_disposition")=="AUDITED_NEAREST" and sr.get("scoped_synthetic_barrier_verified") is True):
                    from src.production.integration.automatic_strategy import evaluate_scoped_synthetic_g
                    scoped_event=evaluate_scoped_synthetic_g(frames,event_source,quote_archive,cost_archive,
                        {"instrument_id":ID,"symbol":SYMBOL},freeze=freeze,zone_id=z.zone_id,path="G1",cutoff=cutoff,
                        tick_size=TICK,synthetic_gap_scope=gap_scope,synthetic_fixture=True,
                        retained_bars=180,half_spread=.01,
                        calendar_retain_from={"D1":pd.Timestamp("2024-12-31T20:00Z")-pd.Timedelta(days=349),"H4":pd.Timestamp("2024-12-31T20:00Z")-pd.Timedelta(hours=4*349)},
                        observed_detector=prior,registry=registry,registry_scope=registry_scope,expected_registry_version=expected_version)
                    if scoped_event.get("formal_eligible") or scoped_event.get("plans"):
                        raise AssertionError("synthetic scoped result cannot confer formal opportunity")
                    report["same_scope_g_event_diagnostic"]=clean(scoped_event)
                else:
                    report["same_scope_g_event_diagnostic"]={"status":"BLOCKED","formal_eligible":False,"scoped_rr":None,
                        "freeze_match":fr.get("all_candidate_match_checks"),"scope_disposition":sr.get("scope_disposition"),
                        "reasons":["EXACT_SAME_SCOPE_FREEZE_PARENT_OR_NEAREST_BARRIER_NOT_VERIFIED"]}
    # Exercise actual downstream production-ranking logic without synthetic
    # approvals. No candidate plan or partial score enters formal OR.
    from src.production.decisions import combine_asset,rank_boards
    from src.production.reporting import status_statistics
    ar={"instrument_id":ID,"symbol":SYMBOL,"name":"Synthetic raw scenario",
        "pool":"global","asset_class":"FX","lane":LANE,"quality_grade":None,
        "checks_passed":None,"structure_qualified":False,"zone_valid":False,
        "pa_status":"NOT_RUN","g_status":"NOT_RUN","pa_analysis_completed":False,"g_analysis_completed":False}
    decision=combine_asset(ar,bridge["plans"])
    ranks=rank_boards([decision])
    report.update(rows=clean([decision]),boards=clean(ranks["boards"]),board_counts=ranks["counts"],
        metrics=clean(status_statistics([decision])),limitations=["Synthetic raw event scenario; simulated source contract only.",
          "No complete independently verified obstacle set or exhaustive formal first-run receipt; strategy adapter NOT_RUN.",
          "Observed geometry, component score and lifecycle are not formal opportunity results."])
    report.update(prior_zone=clean(z),candidate_obstacles=len(obs),pa_core=clean(pa.to_dict()),g_core=clean(g),

               candidate_bridge=clean(bridge),
               prior_candidate_digest=prior["strategy_candidate_view"]["snapshot_digest"],
               signal_candidate_digest=sv["snapshot_digest"],
               events=[{"archive_event_id":ID+"|"+pa.event_id,"method":"PA","candidate_only":True,"lane":LANE,"event":clean(pa.to_dict())},
                       {"archive_event_id":ID+"|"+g.event_id,"method":"G","candidate_only":True,"lane":LANE,"event":clean(g)}],
               blockers=["SYNTHETIC_DATA_NOT_FORMAL","INDEPENDENT_METHOD_OBSTACLE_REVIEW_REQUIRED",
                         "NO_EXHAUSTIVE_LAST30_RECEIPT","NO_FORMAL_PLAN_OR_RR"])
    return report


if __name__=="__main__":
    import argparse
    p=argparse.ArgumentParser();p.add_argument("--output",required=True);p.add_argument("--confirm-extra-atr",type=float,default=0.);p.add_argument("--independent-review",action="store_true");p.add_argument("--gapless-approach",action="store_true");p.add_argument("--history-drift",type=float,default=0.);p.add_argument("--history-shape",choices=("baseline","wide_cycle","triangle_phase"),default="baseline");p.add_argument("--scoped-review",action="store_true");p.add_argument("--exact-subset",action="store_true");p.add_argument("--full-repair-review",action="store_true");args=p.parse_args()
    o=Path(args.output)/"SYNTHETIC_ONLY";o.mkdir(parents=True,exist_ok=True)
    options=dict(independent_review=args.independent_review,gapless_approach=args.gapless_approach,
        history_drift=args.history_drift,history_shape=args.history_shape,scoped_review=args.scoped_review,
        exact_subset=args.exact_subset,full_repair_review=args.full_repair_review)
    if args.full_repair_review:
        import tempfile
        from src.production.structure.registry import ZoneRegistry
        registry_dir=Path(tempfile.mkdtemp(prefix="observed-toy-registry-",dir=o))
        registry_path=registry_dir/"synthetic-zone-registry.sqlite"
        scope="SYNTHETIC_ONLY|"+ID+"|"+registry_dir.name
        with ZoneRegistry(registry_path) as reg:
            r=clean(run_scenario(args.confirm_extra_atr,registry=reg,registry_scope=scope,**options))
        r["synthetic_registry_file"]={"path":str(registry_path),"sha256":hashlib.sha256(registry_path.read_bytes()).hexdigest(),
             "simulated_clock":True,"production_entitlement":False}
    else:r=clean(run_scenario(args.confirm_extra_atr,**options))
    blob=json.dumps(r,ensure_ascii=False,sort_keys=True,allow_nan=False,indent=2)
    file=o/("designed-pasg-"+hashlib.sha256(blob.encode()).hexdigest()[:16]+".json")
    with file.open("x",encoding="utf-8") as f:f.write(blob+"\n")
    from src.production.integration.synthetic_pipeline import archive_synthetic
    archived=archive_synthetic(r,args.output) if "rows" in r else None
    print(json.dumps({"archive":str(file),"report_archive":str(archived),"status":r["status"],"pa":r.get("pa_core",{}).get("status"),
        "g":r.get("g_core",{}).get("status"),"blockers":r.get("blockers")},ensure_ascii=False))
