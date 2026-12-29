"""Public code-only candidate CLI. No stored reports, private data or credentials."""
import argparse
import json


def status():
    from .hybrid_math import validate_definition
    validate_definition()
    return {"schema":"GDT_HYBRID_PUBLIC_ENTRY_V1",
            "code_scope":"PUBLIC_CODE_ONLY_CANDIDATE",
            "private_saved_report":"NOT_INCLUDED",
            "real_scan":"NOT_RUN_OWNER_NOT_REGISTERED",
            "publication":"BLOCKED", "M5":"LOCKED",
            "actual_0830":"NOT_RUN", "raw_price_reads":0, "API_calls":0}


def synthetic_demo():
    import numpy as np
    import pandas as pd
    from . import hybrid_current_kernel as current
    from . import hybrid_g3456_kernel as conversion
    i=np.arange(250)
    close=100+np.sin(i/5)*3+i/100
    open_=close+np.cos(i/3)*0.1
    frame=pd.DataFrame({"open":open_,"high":np.maximum(open_,close)+.5,
        "low":np.minimum(open_,close)-.5,"close":close,"is_closed":True},
        index=pd.date_range("2024-01-01",periods=250,tz="UTC"))
    # Deterministic generated input, no external price or strategy observations.
    d1=current.run_synthetic(frame,fixture_id="SYNTHETIC_PUBLIC_D1",
                             captured_at="2024-12-01T00:00:00+00:00")
    g=conversion.run_synthetic(frame.tail(72),fixture_id="SYNTHETIC_PUBLIC_G3456_D1",
                              period="D1",captured_at="2024-12-01T00:00:00+00:00",assumed_tick=.01)
    return {"status":status(),"lane":"SYNTHETIC_ONLY","current":d1,"conversion":g,
            "whole_market":False,"is_trade_instruction":False}


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode",choices=("status","synthetic-demo"))
    args=p.parse_args(argv)
    print(json.dumps(status() if args.mode=="status" else synthetic_demo(),ensure_ascii=False,allow_nan=False))
    return 0


if __name__=="__main__":
    raise SystemExit(main())
