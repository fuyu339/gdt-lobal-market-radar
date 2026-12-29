"""Synthetic-only integration smoke lane; never use as a production approval.

OHLC-derived structure -> actual adapter boundary -> independent OR -> four
ranking boards -> append-only, explicitly synthetic archive. Missing verified
parent/obstacle/quote evidence stays unknown. No private market data or synthetic
fixture is published to production report directories.
"""
from __future__ import annotations
from datetime import datetime, timezone
from pathlib import Path
import hashlib
import json
import csv, html, sqlite3
from contextlib import closing
import pandas as pd
from src.production.decisions import combine_asset, rank_boards
from src.production.integration.pa_adapter import evaluate_pa_adapter
from src.production.integration.g_adapter import run_g_adapter, GAdapterInput
from src.production.reporting import status_statistics
from src.production.__main__ import clean

LANE = "SYNTHETIC_ONLY_NOT_PRODUCTION"


def synthetic_frames(seed=0):
    """Repeatable algorithmic OHLC, not imported fixture scores or zones."""
    import math
    all_frames={}
    for tf, freq, n in (("MN","ME",72),("W1","W-FRI",160),("D1","B",320),("H4","4h",480)):
        idx=pd.date_range(end="2020-12-31T00:00Z", periods=n, freq=freq)
        bars=[]
        for i in range(n):
            x=100+0.009*i+4*math.sin((i+seed)/4.7)
            c=x+.25*math.sin(i*.91)
            bars.append((x,max(x,c)+.8,min(x,c)-.8,c,True))
        all_frames[tf]=pd.DataFrame(bars,index=idx,columns=["open","high","low","close","is_closed"])
    return all_frames


def synthetic_quote_stream(event_frame, *, duration="4h", half_spread=.01):
    """Deterministic simulated path, never a reconstructed actual market tape.

    The simulator explicitly defines open -> low/high -> high/low -> close
    order, based on the generated bar direction. Mid-price reconstructs the
    source OHLC exactly; bid/ask are generated simultaneously. No real fills.
    """
    import math
    delta=pd.Timedelta(duration)
    if not isinstance(event_frame.index,pd.DatetimeIndex) or event_frame.index.tz is None or not event_frame.index.is_unique or not event_frame.index.is_monotonic_increasing:
        raise ValueError("synthetic quote requires ordered aware event timestamps")
    if delta<=pd.Timedelta(seconds=3) or not math.isfinite(half_spread) or half_spread<=0:
        raise ValueError("duration/spread invalid")
    times=[];records=[];prev=None
    for stamp,r in event_frame.iterrows():
        if not bool(r["is_closed"]):raise ValueError("synthetic bar incomplete")
        end=stamp.tz_convert("UTC");start=end-delta
        if prev is not None and start<prev:raise ValueError("synthetic event windows overlap")
        o,h,l,c=(float(r[x]) for x in ("open","high","low","close"))
        if not all(math.isfinite(x) and x>half_spread for x in (o,h,l,c)) or not l<=min(o,c)<=max(o,c)<=h:
            raise ValueError("synthetic OHLC invalid")
        order=(o,l,h,c) if c>=o else (o,h,l,c)
        for t,mid in zip((start+pd.Timedelta(seconds=1),start+delta/3,start+delta*2/3,end),order):
            times.append(t);records.append((mid-half_spread,mid+half_spread,mid,LANE))
        prev=end
    fr=pd.DataFrame(records,index=pd.DatetimeIndex(times,tz="UTC"),columns=["bid","ask","mid","lane"])
    return fr


def synthetic_cost_basis(instrument_id,direction,quotes):
    """Synthetic sandbox cost inputs in price units; no market fee assumptions."""
    from src.production.costs import CostBasis,CostComponent,DIRECTIONS
    if direction not in DIRECTIONS or quotes.empty or set(quotes["lane"])!={LANE}:
        raise ValueError("synthetic quote provenance required")
    spread=float(quotes.ask.iloc[-1]-quotes.bid.iloc[-1])
    if spread<=0:raise ValueError("invalid spread")
    entry,exit=DIRECTIONS[direction]
    comp={"spread":CostComponent(0.,0.,"APPLICABLE","synthetic execution-side quotes embed spread"),
          "commission":CostComponent(.005,.005,"APPLICABLE","synthetic tariff per unit"),
          "slippage":CostComponent(.005,.005,"APPLICABLE","synthetic execution charge per unit"),
          **{k:CostComponent(0.,0.,"NOT_APPLICABLE","sandbox has no financing/tax/overnight charge") for k in ("financing","overnight","tax")}}
    return CostBasis(instrument_id,direction,"SYNTHETIC_TARIFF","SYNTHETIC",entry,exit,True,spread,comp)


def run_synthetic_pipeline(*, output=None):
    """Calculate two deterministic synthetic assets; no caller evidence injection.

    In absence of formal evidence this test deliberately calls the PA/G
    preflight only. No fabricated 5/5 approval, causal quote or data-source
    entitlement. A positive strategy fixture is a separate adapter unit test.
    """
    from src.production.structure.automatic import calculate_automatic_structure
    cutoff=pd.Timestamp("2020-12-31T00:00Z")
    rows=[]
    for iid,pool,seed in (("G04","global",0),("A01","etf",7)):
        frames=synthetic_frames(seed)
        s=calculate_automatic_structure(frames,cutoff,execution_tf="D1")
        asset={"instrument_id":iid,"pool":pool,"symbol":"SYNTHETIC_"+iid,
               "name":"SYNTHETIC ONLY","asset_class":"FX" if pool=="global" else "ETF",
               "quality_grade":None,"checks_passed":None,"snapshot_id":LANE,
               "structure_qualified":False,"zone_valid":False,"structure_state":"UNKNOWN",
               "structure_status":s.get("status"),
               "attention":None,"synthetic_calculation":clean(s)}
        if s.get("formal_eligible") is True:
            raise AssertionError("synthetic structure unexpectedly marked formal")
        pa=evaluate_pa_adapter(frames,asset,None,len(frames["D1"])-1,"long",None,None,
                               as_of=cutoff)
        gs={p:run_g_adapter(GAdapterInput(None,None,None,None,None,None,None,p,cutoff,None))
            for p in ("G1","G2","G3","G4")}
        if pa.get("plans") or any(g.events or g.eligible is True for g in gs.values()):
            raise AssertionError("synthetic preflight unexpectedly produced formal plan")
        asset.update(pa_status=pa["status"],g_status="NOT_RUN",
                     pa_analysis_completed=False,g_analysis_completed=False,
                     adapter_preflight={"PA":clean(pa),"G":clean(gs)})
        rows.append(combine_asset(asset,[]))
    ranked=rank_boards(rows)
    report={"lane":LANE,"status":"PARTIAL","as_of":cutoff.isoformat(),
            "formal_eligible":False,"market_data_rows":0,
            "synthetic_rows":sum(len(f) for f in synthetic_frames().values())*len(rows),
            "limitations":["Synthetic OHLC-only structure; no independent source chronology or gap review.",
                           "PA/G preflight invoked; actual historical strategy qualification NOT_RUN without approved source, reviewed structure, quote and costs.",
                           "Four boards reflect eligibility gate, not market absence."],
            "rows":clean(rows),"boards":clean(ranked["boards"]),"board_counts":ranked["counts"],
            "metrics":clean(status_statistics(rows))}
    if output is not None:
        archive_synthetic(report,output)
    return report


def nested_synthetic_frames(scale=1.0):
    """Same raw nested 4h generator as reaction-identity regression.

    Independently scale each synthetic instrument before aggregation. Nested
    periods come from the same finest source; no independent synthetic
    indicators, structural roles, scores or RR are injected.
    """
    import numpy as np
    idx=pd.date_range("2021-01-01","2025-01-01",freq="4h",tz="UTC")
    t=np.arange(len(idx))/6
    x=100+3*np.sin(t*2*np.pi/100)+.45*np.sin(t*2*np.pi/8)
    finest=pd.DataFrame(dict(open=(x-.05)*scale,high=(x+.15)*scale,
           low=(x-.15)*scale,close=(x+.05)*scale,is_closed=True),index=idx)
    frames={}
    for tf,freq in [("MN","ME"),("W1","W-SUN"),("D1","D")]:
        frames[tf]=finest.assign(end=finest.index).resample(freq).agg(
            dict(open="first",high="max",low="min",close="last",is_closed="all",end="last")
        ).iloc[1:-1].set_index("end")
    frames["D1"]=frames["D1"].iloc[-350:]
    frames["H4"]=finest.iloc[-350:]
    return frames,finest,frames["D1"].index[-1]


def _synthetic_attention_candidate(asset,structure):
    """Exercise ranked attention selection using exact automatic candidate facts.

    A diagnostic attention board is not the formal watch board; the actual
    formal proof gate remains false. The shadow row is passed solely to the
    existing ranking function and never added to the formal report rows.
    """
    view=structure["strategy_candidate_view"]
    proven=view["reaction_proven_zones"]
    price=structure["periods"]["D1"]["current_price"]
    atr=structure["periods"]["D1"]["atr20"]
    parents=[z for tf in ("MN","W1") for z in proven[tf] if z.associated_mn_w1 and z.active and z.role_status=="VALID"]
    nearest=min(parents,key=lambda z:(max(0.,z.zone_lower-price,price-z.zone_upper),-z.zone_stars,z.zone_id),default=None)
    distance=max(0.,nearest.zone_lower-price,price-nearest.zone_upper) if nearest else None
    near=distance is not None and (distance/price<=.05 or distance/atr<=3)
    candidate_pass=bool(near and view["reaction_proven_parent_ids"] and view["reaction_proven_attention"] is not None)
    return {**asset,"lane":LANE,"structure_qualified":candidate_pass,"zone_valid":candidate_pass,
            "structure_state":"TOUCH" if candidate_pass and distance==0 else "APPROACH" if candidate_pass else "UNKNOWN",
            "attention":view["reaction_proven_attention"],"zone":clean(nearest),
            "zone_stars":nearest.zone_stars if nearest else None,"candidate_distance":distance,
            "candidate_screen_pass":candidate_pass,"candidate_only":True,
            "formal_eligible":False,"eligible":None,"formal_status":"UNKNOWN"}


def _candidate_core_diagnostics(frames,finest,cutoff,asset):
    """Run actual strategy cores without pretending candidate proof is formal.

    PA scans raw patterns on both directions (no verified prior zone). G
    freezes a real automatic candidate snapshot before future bars. All
    obstacle, history, quote and common eligibility review flags remain
    unknown; observed events are not qualified strategy outputs.
    """
    from src.production.pa import PAContext,evaluate_pa,ZoneEvidence,ObstacleEvidence
    from src.production.g import FrozenZone,replay_g,Obstacle
    from src.production.structure.automatic import calculate_automatic_structure
    from src.patterns import pinbar,engulfing
    frame=frames["D1"].loc[frames["D1"].index<=cutoff]
    freeze_idx=len(frame)-8
    if freeze_idx<60:raise ValueError("synthetic warmup unavailable")
    freeze=frame.index[freeze_idx]
    prior=calculate_automatic_structure(frames,freeze,event_frame=finest)
    v=prior["strategy_candidate_view"]
    pa=[];gg=[];events=[]
    candidates=[z for zs in v["reaction_proven_zones"].values() for z in zs]
    p_obstacles=tuple(ObstacleEvidence.from_structure(z,evidence_verified=None) for z in candidates)
    g_obstacles=tuple(Obstacle(z.zone_id,z.zone_lower,z.zone_upper,z.kind,z.zone_stars,
        "horizontal" if "horizontal" in z.evidence_types else "density",None,freeze_idx,None)
        for z in candidates)
    context=PAContext(asset["symbol"],"D1",analysis_cutoff=cutoff)
    for i in range(freeze_idx+1,len(frame)):
        for d in ("long","short"):
            pats=[]
            if pinbar(frame.iloc[i],d):pats.append("PINBAR")
            if engulfing(frame.iloc[i-1],frame.iloc[i],d):pats.append("ENGULFING")
            for pattern in pats or [None]:
                # Same pre-event frozen view; only diagnostic, not exact
                # prior and signal-time proof. No optimistic target skip.
                start=i-1 if pattern=="ENGULFING" else i
                choices=[z for z in candidates if pattern and start>freeze_idx and z.kind==("support" if d=="long" else "resistance") and z.associated_mn_w1]
                price=float(frame.close.iloc[i])
                nearest=min(choices,key=lambda z:(max(0.,z.zone_lower-price,price-z.zone_upper),z.zone_id),default=None)
                ze=ZoneEvidence.from_structure(nearest,source_verified=None) if nearest else None
                r=evaluate_pa(frame,d,i,ze,p_obstacles,context,pattern_name=pattern)
                if r.eligible=="TRUE":raise AssertionError("unverified PA candidate qualified")
                pa.append(clean(r.to_dict()))
    # No formal obstacle set. Still run actual causal G touch/breakout and
    # lifecycle transitions from computed pre-event parent-associated zones.
    for z in v["reaction_proven_zones"]["D1"]:
        if not z.associated_mn_w1:continue
        frozen=FrozenZone.from_structure(z,frame,frozen_idx=freeze_idx,valid=None)
        stories=replay_g(frame,frozen,g_obstacles,instrument=asset["symbol"],timeframe="D1",tick_size=.01,
                         obstacles_complete=False,history_complete=False)
        for path,event in stories.items():
            if event.status=="ELIGIBLE":raise AssertionError("candidate G unexpectedly qualified")
            ev=clean(event)
            gg.append(ev)
            if event.event_id:
                events.append({"archive_event_id":asset["instrument_id"]+"|"+event.event_id,
                    "lane":LANE,"candidate_only":True,"method":"G","event":ev})
    return {"status":"CANDIDATE_CORE_ONLY","formal_qualified":False,"freeze":freeze.isoformat(),
            "snapshot_digest":v["snapshot_digest"],"pa_candidate_results":pa,"g_path_results":gg,"candidate_obstacle_count":len(candidates),
            "events":events,"formal_adapter_status":"NOT_RUN"}


def run_positive_synthetic_candidates(*, output=None):
    """Positive, diagnostic-only automatic structure-to-attention smoke lane.

    Exact reaction IDs, attention and watch candidates arise from nested raw
    OHLC. No formal approval, obstacle completeness, strategy score or RR is
    fabricated. The formal boards stay gated independently.
    """
    from src.production.structure.automatic import calculate_automatic_structure
    from src.production.costs import review_cost_basis
    rows=[];shadow=[];quote_counts={};structure_audit={};counts=0;events=[]
    for iid,pool,scale in (("G04","global",1.0),("A01","etf",2.0)):
        frames,finest,cutoff=nested_synthetic_frames(scale)
        structure=calculate_automatic_structure(frames,cutoff,event_frame=finest)
        if structure["formal_eligible"] or structure["strategy_candidate_view"]["obstacles_verified"]:
            raise AssertionError("candidate structure must not provide formal proof")
        q=synthetic_quote_stream(finest.loc[finest.index<=cutoff].iloc[-180:])
        costs={d:synthetic_cost_basis(iid,d,q) for d in ("long","short")}
        quote_counts[iid]=len(q)
        asset={"instrument_id":iid,"symbol":"SYNTHETIC_"+iid,"name":"SYNTHETIC ONLY",
               "pool":pool,"asset_class":"FX" if pool=="global" else "ETF",
               "lane":LANE,"quality_grade":None,"checks_passed":None,
               "structure_qualified":False,"zone_valid":False,"structure_state":"UNKNOWN",
               "pa_status":"NOT_RUN","g_status":"NOT_RUN","pa_analysis_completed":False,"g_analysis_completed":False}
        rows.append(combine_asset(asset,[]))
        shadow.append(_synthetic_attention_candidate(asset,structure))
        diagnostics=_candidate_core_diagnostics(frames,finest,cutoff,asset)
        events.extend(diagnostics["events"])
        structure_audit[iid]={"candidate_core_diagnostics":diagnostics,"source_formula":"nested_synthetic_4h","structure":clean(structure),
              "cost_inputs":{d:clean(c) for d,c in costs.items()},"cost_reviews":{d:clean(review_cost_basis(c)) for d,c in costs.items()}}
        counts+=sum(len(f) for f in frames.values())
    formal=rank_boards(rows); candidate=rank_boards(shadow)
    report={"lane":LANE,"status":"PARTIAL","as_of":cutoff.isoformat(),
      "formal_eligible":False,"market_data_rows":0,"synthetic_rows":counts,"synthetic_quote_rows":sum(quote_counts.values()),
      "rows":clean(rows),"boards":clean(formal["boards"]),"board_counts":formal["counts"],
      "candidate_boards":clean(candidate["boards"]),"candidate_board_counts":candidate["counts"],
      "candidate_structure_audit":structure_audit,"events":events,
      "metrics":clean(status_statistics(rows)),
      "limitations":["Causal nested synthetic OHLC and reaction-proven attention candidates, not formal watch eligibility.",
       "Candidate boards are synthetic diagnostics and distinct from formal boards.",
       "Actual PA/G core diagnostics run on raw patterns and prior computed candidate geometry; obstacle/method review missing, formal adapter qualification NOT_RUN, not NO_SIGNAL.",
       "No market data or orders."]}
    if output is not None:archive_synthetic(report,output)
    return report


def designed_pinbar_diagnostic():
    """Generate a raw next-day scenario from prior automatic support only.

    The six 4h OHLC inputs aggregate into one real strict core pinbar. This
    proves pattern computation, not historical approval or PA qualification.
    """
    from src.production.structure.automatic import calculate_automatic_structure
    from src.production.pa import PAContext,ZoneEvidence,ObstacleEvidence,evaluate_pa
    from src.patterns import pinbar
    frames,finest,freeze=nested_synthetic_frames()
    prior=calculate_automatic_structure(frames,freeze,event_frame=finest)
    v=prior["strategy_candidate_view"]
    b=frames["D1"];price=float(b.close.iloc[-1]);atr=prior["periods"]["D1"]["atr20"]
    pool=[z for z in v["reaction_proven_zones"]["D1"] if z.kind=="support" and z.associated_mn_w1]
    zone=min(pool,key=lambda z:(max(0.,z.zone_lower-price,price-z.zone_upper),z.zone_id))
    low=(zone.zone_lower+zone.zone_upper)/2
    o=max(float(zone.zone_upper)+.7*atr,low+.8*atr)
    c=o+.06*atr;high=c+.05*atr
    # Six independently defined chronological four-hour bars. Only one
    # contains the synthetic excursion and recovery; the aggregated daily
    # close/wick is calculated, never passed as a precomputed indicator.
    ends=pd.date_range(freeze+pd.Timedelta(hours=4),periods=6,freq="4h")
    raw=pd.DataFrame([(o,o+.01*atr,o-.01*atr,o,True),
                      (o,o+.01*atr,low,o,True),
                      (o,high,o-.01*atr,c,True),
                      (c,c+.01*atr,c-.01*atr,c,True),
                      (c,c+.01*atr,c-.01*atr,c,True),
                      (c,c+.01*atr,c-.01*atr,c,True)],index=ends,columns=b.columns)
    daily={
        "open":float(raw.open.iloc[0]),"high":float(raw.high.max()),"low":float(raw.low.min()),
        "close":float(raw.close.iloc[-1]),"is_closed":bool(raw.is_closed.all())}
    final=ends[-1]
    execution=pd.concat([b,pd.DataFrame([daily],index=[final])])
    if not pinbar(execution.iloc[-1],"long"):raise AssertionError("designed raw scenario did not form pinbar")
    ze=ZoneEvidence.from_structure(zone,source_verified=None)
    obstacles=tuple(ObstacleEvidence.from_structure(z,evidence_verified=None)
        for zs in v["reaction_proven_zones"].values() for z in zs)
    result=evaluate_pa(execution,"long",len(execution)-1,ze,obstacles,
        PAContext("SYNTHETIC_PINBAR","D1",analysis_cutoff=final),pattern_name="PINBAR")
    if result.eligible=="TRUE":raise AssertionError("designed pinbar attained unreviewed qualification")
    return {"lane":LANE,"candidate_only":True,"formal_eligible":False,
            "freeze":freeze.isoformat(),"scenario_cutoff":final.isoformat(),
            "prior_candidate_digest":v["snapshot_digest"],"prior_zone":clean(zone),
            "generated_h4":[{"end":str(i),**clean(r.to_dict())} for i,r in raw.iterrows()],
            "aggregated_D1":daily,"pattern_detected":result.pattern,"PA_core":clean(result.to_dict()),
            "limitations":["Explicit designed raw OHLC scenario, not market data or profitability proof.",
              "Prior computed zone and obstacles remain unreviewed; actual score, RR and formal eligibility not asserted."]}


def archive_synthetic(report, root):
    """Separate explicit synthetic subtree, no production latest.json or Pages."""
    if report.get("lane")!=LANE or report.get("formal_eligible") is not False:
        raise ValueError("synthetic archive requires synthetic lane")
    root=Path(root)
    now=datetime.now(timezone.utc).isoformat()
    payload=json.dumps(report,ensure_ascii=False,sort_keys=True,indent=2,allow_nan=False)
    run_id=hashlib.sha256((payload+now).encode()).hexdigest()[:24]
    target=root/"SYNTHETIC_ONLY"/run_id
    target.mkdir(parents=True,exist_ok=False)
    (target/"synthetic-report.json").write_text(payload+"\n",encoding="utf-8")
    (target/"synthetic-events.json").write_text(json.dumps({"lane":LANE,"events":report.get("events",[])},ensure_ascii=False,sort_keys=True,indent=2,allow_nan=False)+"\n",encoding="utf-8")
    (target/"synthetic-rankings.json").write_text(json.dumps({"lane":LANE,"board_counts":report["board_counts"],"boards":report["boards"]},ensure_ascii=False,indent=2,allow_nan=False)+"\n",encoding="utf-8")
    if "candidate_boards" in report:
        (target/"synthetic-candidate-rankings.json").write_text(json.dumps({"lane":LANE,"candidate_only":True,"counts":report["candidate_board_counts"],"boards":report["candidate_boards"]},ensure_ascii=False,indent=2,allow_nan=False)+"\n",encoding="utf-8")
    markdown="# SYNTHETIC ONLY / 非正式生产\n\n"+"\n".join("- "+x for x in report["limitations"])+"\n\n"+str(report["board_counts"])+"\n"
    (target/"synthetic-report.md").write_text(markdown,encoding="utf-8")
    (target/"synthetic-report.html").write_text("<!doctype html><html lang='zh'><meta charset='utf-8'><title>SYNTHETIC ONLY</title><body><pre>"+html.escape(markdown)+"</pre></body></html>",encoding="utf-8")
    with (target/"synthetic-assets.csv").open("w",encoding="utf-8-sig",newline="") as f:
        w=csv.writer(f);w.writerow(("lane","instrument_id","formal_status","eligible","rank_score"))
        for r in report["rows"]:w.writerow((LANE,r["instrument_id"],r["formal_status"],r["eligible"],r["rank_score"]))
    # Dedicated database is contained entirely in the synthetic run directory.
    # No calls to the production snapshot store or report archive.
    db=target/"synthetic-audit.sqlite"
    db.touch(mode=0o600,exist_ok=False)
    with closing(sqlite3.connect(db)) as con,con:
        con.executescript("create table runs (id text primary key, lane text, payload_hash text);"
                          "create table assets (id text primary key, decision_json text);"
                          "create table boards (name text primary key, item_count integer, items_json text);"
                          "create table events (id text primary key, event_json text);")
        con.execute("insert into runs values (?,?,?)",(run_id,LANE,hashlib.sha256(payload.encode()).hexdigest()))
        con.executemany("insert into assets values (?,?)",[(r["instrument_id"],json.dumps(r,ensure_ascii=False,allow_nan=False)) for r in report["rows"]])
        con.executemany("insert into boards values (?,?,?)",[(name,len(items),json.dumps(items,ensure_ascii=False,allow_nan=False)) for name,items in report["boards"].items()])
        con.executemany("insert into events values (?,?)",[(e["archive_event_id"],json.dumps(e,ensure_ascii=False,allow_nan=False)) for e in report.get("events",[])])
        assert con.execute("pragma integrity_check").fetchone()==("ok",)

    return target


if __name__ == "__main__":
    import argparse
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output",required=True,help="Parent directory for isolated SYNTHETIC_ONLY archive")
    parser.add_argument("--positive-candidates",action="store_true",help="Run raw nested OHLC candidate diagnostics, not formal strategy")
    args=parser.parse_args()
    result=run_positive_synthetic_candidates() if args.positive_candidates else run_synthetic_pipeline()
    target=archive_synthetic(result,args.output)
    print(json.dumps({"lane":LANE,"archive":str(target),"status":result["status"],
                      "synthetic_rows":result["synthetic_rows"],"market_data_rows":0,
                      "board_counts":result["board_counts"]},ensure_ascii=False))
