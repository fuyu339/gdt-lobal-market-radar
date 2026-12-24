"""Reconcile safe source receipts with an authorized private SQLite source store.

No raw export, network, credential, deletion, or automatic research grants.
Missing files require legal re-acquisition; no reconstruction from a hash.
"""
from contextlib import closing
from pathlib import Path
from hashlib import sha256
from dataclasses import asdict
from datetime import datetime,timezone
import sqlite3
from .twelve_private_custody import _safe_root,_safe_file,_json,_sha,APP_ID,DB_NAME
from .twelve_data_bounded import Window,windows
from .twelve_data_transport import _hash

def reconcile(receipt,private_root):
    if not isinstance(receipt,dict) or receipt.get("M5")!="LOCKED" or receipt.get("formal_OHLC") not in (0,False):
        raise ValueError("UNVERIFIED_RECEIPT_SHAPE")
    expected={}
    for q in receipt.get("quality",[]):
        p=q.get("private_custody")
        if not p or p.get("status") not in ("PERSISTED_PRIVATE_QA_ONLY","UNCHANGED_NO_REVISION"):continue
        w=Window(q["symbol"],q["interval"],q["planned_start"],q["planned_end"],None if q["interval"]=="1day" else "UTC")
        if w not in windows(w.symbol,w.interval):raise ValueError("RECEIPT_WINDOW_OUTSIDE_PLAN")
        wid=p["window_id"]
        if wid in expected:raise ValueError("DUPLICATE_EXPECTED_WINDOW")
        if wid!=_sha(_json(asdict(w))):raise ValueError("RECEIPT_WINDOW_ID_MISMATCH")
        if p.get("source_body_sha256")!=q.get("raw_body_sha256") or not _hash(p.get("source_body_sha256")) or not _hash(p.get("normalized_sha256")):
            raise ValueError("SOURCE_RECEIPT_DIGEST_UNBOUND")
        expected[wid]={"symbol":w.symbol,"interval":w.interval,"start":w.start_date,"end":w.end_date,
            "source_body_sha256":p["source_body_sha256"],"normalized_sha256":p["normalized_sha256"],"row_count":p["row_count"]}
    result={"status":"PRIVATE_RECOVERY_INVENTORY_ONLY","expected_windows":len(expected),"windows":[],
        "formal_OHLC":False,"formal_research":False,"M5":"LOCKED"}
    root=Path(private_root)
    if not root.exists() or not (root/DB_NAME).exists():
        result.update(status="PRIVATE_STORE_ABSENT_REFETCH_ONLY_IF_AUTHORIZED",exact_original_DB_bytes=False,
                      exact_source_windows=0,normalized_only_windows=0,unrestored_windows=len(expected))
        result["windows"]=[dict(v,window_id=k,recovery="SOURCE_REACQUISITION_REQUIRED_NO_RAW_RECONSTRUCTION") for k,v in expected.items()]
        return result
    p=_safe_root(root)/DB_NAME;_safe_file(p)
    with closing(sqlite3.connect(p.resolve().as_uri()+"?mode=ro",uri=True)) as c:
        c.execute("PRAGMA query_only=ON")
        if c.execute("PRAGMA application_id").fetchone()!=(APP_ID,) or c.execute("PRAGMA integrity_check").fetchone()!=("ok",):
            raise ValueError("PRIVATE_RECOVERY_SCHEMA_OR_INTEGRITY_INVALID")
        if c.execute("PRAGMA foreign_key_check").fetchone() is not None:raise ValueError("PRIVATE_RECOVERY_FOREIGN_KEYS_INVALID")
        for wid,v in expected.items():
            rows=c.execute("SELECT revision,body_sha256,row_sha256,raw_source_body FROM pages WHERE window_id=? ORDER BY revision DESC",(wid,)).fetchall()
            seen=[]
            for rev,body,digest,raw in rows:
                bars=c.execute("SELECT stamp,o,h,l,c FROM bars WHERE window_id=? AND revision=? ORDER BY stamp",(wid,rev)).fetchall()
                if _sha(_json(bars))!=digest or (raw is not None and sha256(raw).hexdigest()!=body):raise ValueError("PRIVATE_RECOVERY_PAGE_HASH_MISMATCH")
                seen.append((body,digest,len(bars),raw is not None))
            exact=any(body==v["source_body_sha256"] and digest==v["normalized_sha256"] and n==v["row_count"] and raw for body,digest,n,raw in seen)
            semantic=any(digest==v["normalized_sha256"] and n==v["row_count"] for _,digest,n,_ in seen)
            status="EXACT_SOURCE_BYTES_AND_ROWS" if exact else "NORMALIZED_ROWS_ONLY" if semantic else "MISSING_OR_CHANGED_SOURCE_WINDOW"
            result["windows"].append(dict(v,window_id=wid,recovery=status))
    result["exact_original_DB_bytes"]=sha256(p.read_bytes()).hexdigest()==receipt.get("private_DB_sha256")
    result["exact_source_windows"]=sum(x["recovery"]=="EXACT_SOURCE_BYTES_AND_ROWS" for x in result["windows"])
    result["normalized_only_windows"]=sum(x["recovery"]=="NORMALIZED_ROWS_ONLY" for x in result["windows"])
    result["unrestored_windows"]=sum(x["recovery"]=="MISSING_OR_CHANGED_SOURCE_WINDOW" for x in result["windows"])
    return result


def recovery_request_plan(receipt,private_root,*,require_original_raw=True):
    """Derive an inert exact-window queue. Never authorize or execute HTTP.

    A changed vendor response cannot restore an earlier byte identity. The old
    hashes remain comparison targets, not replacements or evidence of current
    rights. Valid source bytes are untouched; normalized-only is not exact.
    """
    if type(require_original_raw) is not bool:raise TypeError("EXPLICIT_RAW_REQUIREMENT_BOOLEAN")
    observed=reconcile(receipt,private_root)
    requested=[];reused=[]
    for q in observed["windows"]:
        state=q["recovery"]
        if state=="EXACT_SOURCE_BYTES_AND_ROWS" or (state=="NORMALIZED_ROWS_ONLY" and not require_original_raw):
            reused.append({"window_id":q["window_id"],"recovery":state});continue
        if state not in ("NORMALIZED_ROWS_ONLY","MISSING_OR_CHANGED_SOURCE_WINDOW","SOURCE_REACQUISITION_REQUIRED_NO_RAW_RECONSTRUCTION"):
            raise ValueError("RECOVERY_STATUS_UNRECOGNIZED")
        w=Window(q["symbol"],q["interval"],q["start"],q["end"],None if q["interval"]=="1day" else "UTC")
        if w not in windows(w.symbol,w.interval) or _sha(_json(asdict(w)))!=q["window_id"]:
            raise ValueError("RECOVERY_PLAN_WINDOW_MISMATCH")
        requested.append({"window_id":q["window_id"],"parameters":w.parameters(),
            "old_source_body_sha256":q["source_body_sha256"],"old_normalized_sha256":q["normalized_sha256"],
            "old_row_count":q["row_count"],"recovery":state})
    result={"status":"PRIVATE_RECOVERY_REQUEST_PLAN_ONLY","source_store_state":observed["status"],
        "exact_original_DB_bytes":observed["exact_original_DB_bytes"],"expected_windows":observed["expected_windows"],
        "requests":requested,"reused":reused,"source_request_count":len(requested),"require_original_raw":require_original_raw,
        "network":"NOT_RUN","requires_current_authorization":True,"formal_OHLC":False,"formal_research":False,"M5":"LOCKED"}
    return {**result,"plan_sha256":_sha(_json(result))}
