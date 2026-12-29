"""Actual reviewer-bound, independently fused synthetic horizontal subset."""
import json,time
from src.production.integration.synthetic_pipeline import nested_synthetic_frames
from src.production.structure.automatic import calculate_automatic_structure
from src.production.structure.fusion_audit import independently_fuse_verified_horizontal_subset
def run():
    start=time.perf_counter();f,raw,cut=nested_synthetic_frames()
    f={tf:x.loc[:cut].assign(instrument_id="SYNTHETIC_FUSION") for tf,x in f.items()};raw=raw.loc[:cut].assign(instrument_id="SYNTHETIC_FUSION")
    detected=calculate_automatic_structure(f,cut,event_frame=raw,include_raw_evidence=True)
    r=independently_fuse_verified_horizontal_subset(f,raw,cut,detected,instrument_id="SYNTHETIC_FUSION")
    return {**r,"lane":"SYNTHETIC_ONLY","elapsed_seconds":time.perf_counter()-start}
if __name__=="__main__":print(json.dumps(run(),indent=2,sort_keys=True))
