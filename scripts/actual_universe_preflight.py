#!/usr/bin/env python3
"""Run fixed-universe ACTUAL metadata rights preflight; no database/data feed."""
import argparse,json
from pathlib import Path
from src.production.structure.actual_proof import preflight_actual_universe

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output",type=Path,help="Optional metadata-only JSON file (new file, no overwrite)")
    args=p.parse_args(argv)
    report=preflight_actual_universe()
    if args.output:
        with args.output.open("x",encoding="utf-8") as f:json.dump(report,f,ensure_ascii=False,indent=2);f.write("\n")
    print(json.dumps({k:v for k,v in report.items() if k!="rows"},ensure_ascii=False,indent=2))
    return 0 # preflight success, NOT formal production success
if __name__=="__main__":raise SystemExit(main())
