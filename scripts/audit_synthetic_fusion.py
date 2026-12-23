"""Isolated raw OHLC candidate fusion comparison; no market approval."""
import json,time
from src.production.integration.synthetic_pipeline import nested_synthetic_frames
from src.production.structure.automatic import calculate_automatic_structure,_automatic_candidates,_fuse_automatic
from src.production.structure.fusion_audit import audit_candidate_fusion,audit_clusters
from src.production.structure import production_pivots,cluster_price_candidates
from src.indicators import compute_indicators

def run():
    start=time.perf_counter();f,raw,cut=nested_synthetic_frames()
    f={tf:x.loc[:cut] for tf,x in f.items()};raw=raw.loc[:cut]
    det=calculate_automatic_structure(f,cut,event_frame=raw)
    cand={};atr={};pre={};clusters={}
    for tf,x in f.items():
        i=compute_indicators(x);atr[tf]=float(i.atr20.iloc[-1]);cand[tf]=_automatic_candidates(x,tf,i,production_pivots(x,tf),{})[0]
        zones,ids,_=_fuse_automatic(x,tf,atr[tf],cand[tf]);pre[tf]=(zones,ids)
        from dataclasses import asdict
        clusters[tf]=asdict(audit_clusters(cand[tf],atr[tf],cut,cluster_price_candidates(cand[tf],atr[tf])))
    report=audit_candidate_fusion(cand,f,raw,atr,cut,det,pre)
    return {**report,"cluster_audits":clusters,"lane":"SYNTHETIC_ONLY","raw_rows":len(raw),
            "elapsed_seconds":time.perf_counter()-start,"scope":"Independently recomputed candidate geometry, recent inputs, reaction IDs, stars, parent links only; raw roles and first obstacle universe not certified."}
if __name__=="__main__":
    r=run();print(json.dumps(r,indent=2,sort_keys=True))
    if r["status"]!="MATCH" or any(v["state"]!="MATCH" for v in r["cluster_audits"].values()):raise SystemExit(1)
