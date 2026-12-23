"""Production v4.2 fixed-pool data qualification pipeline (never modifies research)."""
from __future__ import annotations
import argparse,json
from datetime import datetime,timezone
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from .quality import CHECKS,gate,ratio,dt
from .sources import empty_periods,binance_probe,treasury_probe
from .storage import save_snapshot,digest
from .entitlements import load_matrix,evaluate
ROOT=Path(__file__).resolve().parents[3]
UTC=timezone.utc

def load_config():
    return (json.loads((ROOT/"config/production_instruments.json").read_text()),
            json.loads((ROOT/"config/production_sources.json").read_text()))

def unavailable(a,live):
    blockers=["no verified compliant production OHLC source/cutoff/calendar"]
    if a["asset_class"]=="ETF":blockers+=["exchange fund identity/listing/benchmark and point-in-time turnover/adjustment/contract fields unresolved","EastMoney and Yahoo production acquisition/redistribution not approved"]
    if a["asset_class"]=="FUTURE":blockers+=["exact exchange and contract month / settlement / rollover mapping required; no generic proxy"]
    if a["asset_class"]=="METAL_SPOT":blockers+=["must use verified same-definition spot, not futures"]
    if a["asset_class"]=="FX":blockers+=["historical research access doesn't establish current production rights; no mixed cutoff"]
    return {"periods":empty_periods(),"checks":{k:"UNKNOWN" for k in CHECKS},"base_verified":False,"latest_decisive_missing":False,
            "source_log":[],"scan_attempted":False,"source_id":None,"source_status":"NOT_RUN" if not live else "BLOCKED_NO_CLEARED_SOURCE",
            "primary_first_pass":False,"special_data":{},"blockers":blockers,"approved_rows":[]}

def metrics(assets):
    core=[a for a in assets if a["pool"]!="reserve"]
    def one(rows):
        # U cannot be inferred from calendar days when exchanges/calendars unknown.
        # Currently 24/7 crypto are the only assets with verified expected update calendar.
        u=[a for a in rows if a.get("update_expected") is True]
        unknown=sum(a.get("update_expected")=="UNKNOWN" for a in rows)
        known_denominator=u if unknown==0 else []
        return {"N":len(rows),"U":len(u) if unknown==0 else "UNKNOWN","U_known":len(u),"U_unknown":unknown,
            "scan_rate":ratio(sum(a.get("scan_attempted") for a in rows),len(rows)),
            "primary_first_rate":ratio(sum(a.get("primary_first_pass") for a in known_denominator),len(known_denominator)),
            "backup_recovery_rate":ratio(0,0), # no validated switch was attempted
            "update_success_rate":ratio(sum(a.get("common_data_pass") for a in known_denominator),len(known_denominator)),
            "latest_available_rate":ratio(sum(a.get("common_data_pass") and a["data_checks"]["freshness"] is True for a in rows),len(rows))}
    d={"global":one([a for a in assets if a["pool"]=="global"]),"etf":one([a for a in assets if a["pool"]=="etf"]),"core":one(core)}
    d["period_coverage"]={}
    for p in ("MN","W1","D1","H4"):
        relevant=[a for a in core if p in a["required_structure"] or p in a["required_execution"]]
        d["period_coverage"][p]=ratio(sum(a["periods"][p]["approved"] is True for a in relevant),len(relevant))
    d["dual_source_rate"]=ratio(sum(a["quality_grade"]=="S" for a in core),len(core))
    d["data_5_5_rate"]=ratio(sum(a["checks_passed"]==5 for a in core),len(core))
    d["repairs_rate"]=ratio(0,0)
    # Strategy agent computes actual numbers, not this data module.
    for item in ("pa_analysis_rate","g_analysis_rate","pa_only_count","g_only_count","both_count","conflict_count","formal_ranked_count"):
        d[item]="NOT_RUN"
    return d

def merge_asset(a,result,live):
    q=gate(result["checks"],base_verified=result["base_verified"],latest_decisive_missing=result["latest_decisive_missing"])
    if not live:q["status"]="NOT_RUN"
    # Restricted/unchecked data may never be passed through to runtime.
    periods=result["periods"]
    for p in periods:periods[p]["bars"]=[]
    return dict(a,**q,periods=periods,scan_attempted=result["scan_attempted"],source_id=result["source_id"],
           source_status=result["source_status"],primary_first_pass=result["primary_first_pass"],special_data=result["special_data"],
           blockers=result["blockers"],probe_log=result["source_log"],
           update_expected=True if a["asset_class"]=="CRYPTO_SPOT" else "UNKNOWN")

def run(args):
    asof=dt(args.as_of) if args.as_of else datetime.now(UTC)
    if asof>datetime.now(UTC)+__import__("datetime").timedelta(seconds=2):raise ValueError("as-of in future")
    ic,sc=load_config();rows=ic["instruments"]
    if len(rows)!=69 or len({x["instrument_id"] for x in rows})!=69:raise ValueError("asset pool changed")
    matrix=load_matrix();results={};refs=[]
    if args.live:
        # Production daily acquisition is separate from earlier bounded
        # diagnostic source probes. Unknown/denied permission means no request.
        crypto=[x for x in rows if x["asset_class"]=="CRYPTO_SPOT"]
        for a in crypto:
            decision=evaluate(matrix,a["instrument_id"],"binance_spot_rest","PRIVATE_DAILY_RADAR",automatic_acquisition=True)
            if decision["allowed"] and decision["formal_eligible"]:
                results[a["instrument_id"]]=binance_probe(a,asof)
            else:
                r=unavailable(a,True);r.update(source_id="binance_spot_rest",source_status=decision["reason"])
                r["blockers"].append("private daily acquisition not granted")
                results[a["instrument_id"]]=r
        ys=[x for x in rows if x["asset_class"]=="YIELD" and evaluate(matrix,x["instrument_id"],"treasury_daily_reference","PRIVATE_DAILY_RADAR",data_kind="REFERENCE_ONLY",attribution=True,automatic_acquisition=True)["allowed"]]
        if ys:
            result,refs=treasury_probe(ys,asof);results.update(result)
    enriched=[];logs=[];approved=[]
    for a in rows:
        r=results.get(a["instrument_id"]) or unavailable(a,args.live)
        merged=merge_asset(a,r,args.live)
        source=r.get("source_id") or "NO_SOURCE"
        private_gate=evaluate(matrix,a["instrument_id"],source,"PRIVATE_DAILY_RADAR",quality_passed=merged["common_data_pass"])
        public_gate=evaluate(matrix,a["instrument_id"],source,"PUBLIC_REPORT",quality_passed=merged["common_data_pass"])
        merged["source_use_gate"]={"private_daily_ohlc":private_gate,"public_ohlc":public_gate}
        if not private_gate["formal_eligible"]:
            if merged["common_data_pass"]:
                merged["status"]="BLOCKED_PERMISSION";merged["common_data_pass"]=False
            for period in merged["periods"].values():period["approved"]=False
            merged["blockers"].append("formal private daily entitlement: "+private_gate["reason"])
        else:
            approved.extend(r["approved_rows"])
        enriched.append(merged);logs.extend(r["source_log"])
    refs=[r for r in refs if evaluate(matrix,r["instrument_id"],r["source_id"],"PRIVATE_DAILY_RADAR",data_kind="REFERENCE_ONLY",attribution=True)["allowed"]]
    manifest={"schema_version":1,"version":"v4.2-production","as_of":asof.isoformat(),"config_hash":digest([ic,sc,matrix]),
              "execution_mode":"LIVE_LIMITED" if args.live else "OFFLINE_NOT_RUN",
              "assets":enriched,"source_log":logs,"metrics":metrics(enriched),
              "data_approved_rows":len(approved),"reference_observations":len(refs),
              "notes":["No restricted raw OHLC in report/manifest. Metadata-only checks do not establish formal market data permission.",
                       "Treasury single daily yield references never synthesized into OHLC.",
                       "Unscanned/blocked assets remain fixed rows. Unknown U prevents fabricated rate calculations.",
                       "Source switching, historical repair and publication permissions remain incomplete; review docs/production-data.md."]}
    sid=save_snapshot(args.db,manifest,approved,refs)
    p=Path(args.manifest);p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+"\n")
    print(json.dumps({"snapshot_id":sid,"data_approved_rows":len(approved),"reference_observations":len(refs),
                     "fixed_assets":len(rows),"metrics":manifest["metrics"]},ensure_ascii=False),flush=True)
    return manifest

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live",action="store_true");parser.add_argument("--as-of")
    parser.add_argument("--manifest",default="data/manifests/production_scan.json")
    parser.add_argument("--db",default="data/production_market.sqlite")
    args=parser.parse_args();run(args)

if __name__=="__main__":main()
