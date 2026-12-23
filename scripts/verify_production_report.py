"""Independent consistency audit of generated formal report. Not an all-rule acceptance claim."""
import argparse,json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def verify(report_path):
    r=json.loads(Path(report_path).read_text(encoding="utf-8"))
    fixed=json.loads((ROOT/"config/production_instruments.json").read_text(encoding="utf-8"))["instruments"]
    expected={i["instrument_id"]:i["symbol"] for i in fixed}
    seen=r["core_rows"]+r["reserve_rows"]
    assert len(r["core_rows"])==61 and len(r["reserve_rows"])==8
    assert len({x["instrument_id"] for x in seen})==69
    assert {x["instrument_id"]:x["symbol"] for x in seen}==expected
    assert set(r["boards"])=={"global_attention","global_opportunities","etf_attention","etf_opportunities"}
    byid={x["instrument_id"]:x for x in seen}
    for k,board in r["boards"].items():
        assert len(board)<=10 and len(board)==r["board_counts"][k]
        ids=[x["instrument_id"] for x in board]
        assert len(ids)==len(set(ids)),f"duplicate: {k}"
        if k.endswith("opportunities"):
            for id in ids:
                row=byid[id]
                assert row.get("formal_status")=="ELIGIBLE",f"unqualified: {id}"
    if r["status"]=="BLOCKED":
        assert not any(x["formal_status"]=="NO_SIGNAL" for x in r["core_rows"] if not x.get("pa_analysis_completed") and not x.get("g_analysis_completed")), "Missing analysis mislabelled as no-signal"
    print(json.dumps({"report_run_id":r["run_id"],"report_status":r["status"],"core_rows":61,"reserve_rows":8,"board_counts":r["board_counts"],"audit":"PASSED_STRUCTURAL_REPORT_CHECKS_ONLY"},ensure_ascii=False))
    return r
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("report");a=p.parse_args();verify(a.report)
