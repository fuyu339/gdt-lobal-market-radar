"""Read-only validated SQLite snapshot gate; never reads raw data for simulation."""
from pathlib import Path
from urllib.parse import quote
import sqlite3
from contextlib import closing
import json
import hashlib
import pandas as pd

QUALITY_OK={"S","A","B"}

def sha256_file(path):
    h=hashlib.sha256()
    with open(path,"rb") as stream:
        for b in iter(lambda:stream.read(1024*1024),b""):
            h.update(b)
    return h.hexdigest()

def _contains_snapshot(o,snapshot):
    if isinstance(o,dict):
        if o.get("snapshot_id")==snapshot or snapshot in o:
            return True
        return any(_contains_snapshot(v,snapshot) for v in o.values())
    if isinstance(o,list):
        return any(_contains_snapshot(v,snapshot) for v in o)
    return False

def _manifest_approval(manifest,q):
    # Require the same quality decision from the immutable manifest, not just
    # a matching hash-like string somewhere in an unrelated source log.
    if manifest.get("snapshot_id") != q.get("snapshot_id"):
        return False
    if manifest.get("status") == "BLOCKED" or not manifest.get("formal_approved_rows"):
        return False
    records=manifest.get("instruments",[])
    return any(r.get("instrument_id")==q["instrument_id"] and r.get("source_id")==q["source_id"]
               and r.get("research_eligible") is True and r.get("grade")==q["grade"]
               and r.get("valid_count")==q["valid_count"]
               and r.get("coverage")==q["coverage"]
               and r.get("calendar_verified") is True and r.get("cutoff_verified") is True
               for r in records)


def _check_bars(frame,q,tick,warmup_bars,minimum_years):
    if frame.empty or len(frame)<=warmup_bars+4:
        return "Insufficient approved bars or warmup"
    if len(frame)!=int(q["valid_count"]):
        return "Approved row count differs from quality manifest"
    if not frame.index.is_monotonic_increasing or not frame.index.is_unique:
        return "Nonchronological or duplicate bar timestamps"
    dates=pd.to_datetime(frame["trade_date"],errors="raise")
    if not dates.is_monotonic_increasing or not dates.is_unique:
        return "Duplicate or unordered trading dates"
    if dates.iloc[0].date().isoformat()!=q["first_date"][:10] or dates.iloc[-1].date().isoformat()!=q["last_date"][:10]:
        return "Approved date coverage differs from manifest"
    research_start=dates.iloc[warmup_bars]
    # Calendar anniversary requirement, not a fabricated bar-count assumption.
    if dates.iloc[-1] < research_start + pd.DateOffset(years=minimum_years):
        return "Fewer than five years research coverage after 250-bar warmup"
    if not frame.is_closed.isin([1,True]).all():
        return "Incomplete bars cannot enter simulation"
    # Do not mix source time cutoffs or price scales within a snapshot.
    for field in ["timezone","bid_ask_type","adjustment_type","tick_size"]:
        if field not in frame or frame[field].isna().any() or len(set(frame[field].astype(str)))!=1:
            return "Missing or inconsistent "+field
    db_tick=float(frame["tick_size"].iloc[0])
    if tick is not None and abs(float(tick)-db_tick)>max(1e-10,1e-8*db_tick):
        return "Configured tick differs from verified bar scale"
    if db_tick<=0:
        return "Invalid tick"
    return None

def load_approved(db_path, manifest_path, instruments, *, snapshot=None,
                  timeframe="D1", warmup_bars=250, minimum_years=5,
                  minimum_coverage=.995):
    """Return list of quality rows, dictionary of approved instrument frames,
    and per-asset gate decisions. SQL opened read-only. Missing files are
    represented as BLOCKED, not an empty-success backtest.
    """
    db_path=Path(db_path); manifest_path=Path(manifest_path)
    frames={}; quality=[]; decisions={}
    if not db_path.is_file() or not manifest_path.is_file():
        return quality,frames,{i["instrument_id"]:{"status":"BLOCKED","reason":"SQLite or collection manifest missing"} for i in instruments}
    manifest=json.loads(manifest_path.read_text(encoding="utf-8"))
    with closing(sqlite3.connect("file:"+quote(str(db_path.resolve()),safe="/")+"?mode=ro",uri=True)) as con, con:
        con.row_factory=sqlite3.Row
        try:
            qrows=[dict(q) for q in con.execute("SELECT * FROM data_quality WHERE timeframe=?",(timeframe,))]
        except sqlite3.OperationalError as ex:
            return quality,frames,{i["instrument_id"]:{"status":"BLOCKED","reason":"SQLite quality schema unavailable: "+str(ex)} for i in instruments}
        quality=qrows
        for i in instruments:
            iid=i["instrument_id"]; found=[q for q in qrows if q["instrument_id"]==iid and (snapshot is None or q["snapshot_id"]==snapshot)]
            valid=[q for q in found if int(q.get("research_eligible") or 0)==1 and q.get("grade") in QUALITY_OK
                   and q.get("coverage") is not None and float(q["coverage"])>=minimum_coverage
                   and _manifest_approval(manifest,q)]
            if not valid:
                decisions[iid]={"status":"BLOCKED","reason":"No manifest-matched approved S/A/B snapshot with minimum calendar coverage",
                                "candidate_quality_rows":len(found)}
                continue
            if len(valid)!=1:
                decisions[iid]={"status":"BLOCKED","reason":"Ambiguous source/snapshot; select a unique approved snapshot explicitly",
                                "eligible_quality_rows":len(valid)}
                continue
            q=valid[0]
            if i.get("asset_class")=="ETF":
                decisions[iid]={"status":"BLOCKED","reason":"Actual verified ETF price-scale/corporate-action conversion, availability/limits and historical settlement rules required",
                                "snapshot_id":q["snapshot_id"],"grade":q["grade"]}
                continue
            try:
                frame=pd.read_sql_query("SELECT * FROM clean_bars WHERE snapshot_id=? AND instrument_id=? AND source_id=? AND timeframe=? ORDER BY bar_end",
                    con,params=[q["snapshot_id"],iid,q["source_id"],timeframe])
                # Preserve absolute chronological bar-end timestamps as index.
                frame.index=pd.to_datetime(frame["bar_end"],utc=True,errors="raise")
                err=_check_bars(frame,q,i.get("tick_size"),warmup_bars,minimum_years)
                if err:
                    decisions[iid]={"status":"BLOCKED","reason":err,"snapshot_id":q["snapshot_id"],"grade":q["grade"]}
                    continue
            except (ValueError,KeyError,TypeError,sqlite3.Error) as ex:
                decisions[iid]={"status":"BLOCKED","reason":"Clean-bar validation failed: "+str(ex)}
                continue
            frames[iid]={"frame":frame,"quality":q,"tick":float(frame["tick_size"].iloc[0])}
            decisions[iid]={"status":"READY","snapshot_id":q["snapshot_id"],"grade":q["grade"],
                            "coverage":q["coverage"],"bars":len(frame)}
    return quality,frames,decisions
