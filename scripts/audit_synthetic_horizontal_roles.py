"""Independent complete horizontal role comparison on nested synthetic OHLC."""
from collections import Counter
from dataclasses import asdict
from hashlib import sha256
import json,time
from src.production.integration.synthetic_pipeline import nested_synthetic_frames
from src.production.structure.automatic import calculate_automatic_structure
from src.production.structure.role_audit import audit_horizontal_role

def run():
    start=time.perf_counter();frames,raw,cutoff=nested_synthetic_frames()
    detected=calculate_automatic_structure(frames,cutoff,event_frame=raw,include_raw_evidence=True)
    results={}
    for tf,frame in frames.items():
        zones=detected["raw_method_evidence"][tf]["horizontal"]
        audits=[audit_horizontal_role(frame,z) for z in zones]
        results[tf]={"candidates":len(zones),"matches":sum(a.state=="MATCH" for a in audits),
                     "role_status":dict(Counter(a.expected_status for a in audits)),
                     "event_paths":dict(Counter(e[0] for a in audits for e in a.event_path)),
                     "rejected_reasons":dict(Counter(r for a in audits for r in a.reasons)),
                     "receipt_sha256":sha256(json.dumps([asdict(a) for a in audits],sort_keys=True,separators=(",",":")).encode()).hexdigest()}
    return {"lane":"SYNTHETIC_ONLY","status":"PASS" if all(x["candidates"]==x["matches"] for x in results.values()) else "MISMATCH",
            "raw_rows":len(raw),"timeframe_rows":{k:len(v) for k,v in frames.items()},"results":results,
            "elapsed_seconds":time.perf_counter()-start,"market_eligible":False,"obstacle_universe_verified":False,
            "scope":"Independent origin geometry, raw pivot reaction, role and version lifecycle; excludes all auxiliary/durable freeze and source authorization proof."}
if __name__=="__main__":
    result=run();print(json.dumps(result,indent=2,sort_keys=True))
    if result["status"]!="PASS":raise SystemExit(1)
