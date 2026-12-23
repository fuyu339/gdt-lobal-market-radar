"""One isolated temporary storage/ledger smoke; never opens project database.

Use on the separate real 08:30 wake to verify current runner can perform the
storage path. The fixture is not market data and never leaves TemporaryDirectory.
No production activation or external service is called.
"""
from contextlib import closing
from datetime import datetime,UTC
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import hashlib,json,sqlite3,stat
from scripts.production_daily_controller import RunLedger,atomic_json
from src.production.data.storage import connect,save_snapshot,load_bars

def _state(path):
    with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True)) as c:
        tables=("snapshots","instruments","raw","bars","quality","source_log","repairs","macro_reference")
        data={}
        for k in tables:
            rows=c.execute(f"SELECT * FROM {k}").fetchall()
            data[k]=sorted(rows,key=lambda row:json.dumps(row,default=str))
        h=hashlib.sha256(json.dumps(data,sort_keys=True,separators=(",",":")).encode()).hexdigest()
        return {"logical_sha256":h,"counts":{k:len(v) for k,v in data.items()},
                "integrity":c.execute("PRAGMA integrity_check").fetchone()[0],
                "mode":oct(stat.S_IMODE(path.stat().st_mode))}

def run():
    at=datetime.now(UTC).isoformat()
    with TemporaryDirectory(prefix="gdt-isolated-recovery-") as name:
        root=Path(name);db=root/"fixture.sqlite";back=root/"backup.sqlite"
        # This is deliberately a test-only fixture in a temporary DB, not an
        # approved market source. The production entry rejects explicitly
        # synthetic lane/ID input; here exercise its transaction path.
        asset={"instrument_id":"G14","common_data_pass":True,"checks_passed":5,"quality_grade":"A",
               "data_checks":{k:True for k in ("identity","freshness","periods","continuity","special_fields")},
               "status":"PASS","periods":{"D1":{"approved":True}}}
        def manifest(day):
            return {"assets":[asset],"source_log":[],"config_hash":"isolated-fixture","as_of":day}
        row={"instrument_id":"G14","source_id":"fixture","timeframe":"D1","bar_start":"2024-01-01T00:00:00+00:00",
             "bar_end":"2024-01-02T00:00:00+00:00","open":10.,"high":12.,"low":9.,"close":11.,
             "archive_allowed":True,"production_allowed":True}
        m=manifest("2024-01-02T00:00:00+00:00")
        first=save_snapshot(db,m,[row]);s1=_state(db)
        assert save_snapshot(db,m,[row])==first and _state(db)==s1
        corrected={**row,"close":11.5}
        second=save_snapshot(db,manifest("2024-01-03T00:00:00+00:00"),[corrected]);s2=_state(db)
        assert second!=first and s2["counts"]["snapshots"]==2 and s2["counts"]["repairs"]==1
        assert load_bars(db,first,"G14","D1")[0]["close"]==11.
        assert load_bars(db,second,"G14","D1")[0]["revision"]==1
        try:save_snapshot(db,manifest("2024-01-04T00:00:00+00:00"),[corrected,corrected])
        except sqlite3.IntegrityError:pass
        else:raise AssertionError("duplicate transaction unexpectedly committed")
        assert _state(db)==s2
        try:save_snapshot(db,dict(manifest("2024-01-04T00:00:00+00:00"),lane="SYNTHETIC_ONLY"),[corrected])
        except ValueError:pass
        else:raise AssertionError("synthetic lane was accepted")
        assert _state(db)==s2
        with closing(sqlite3.connect(db.resolve().as_uri()+"?mode=ro",uri=True)) as src, closing(connect(back)) as dst:
            src.backup(dst)
        restored=_state(back);assert restored==s2
        led=RunLedger(root/"ledger");attempt,status=led.begin("2024-01-02","isolated_slot")
        assert status=="STARTED"
        def outage(path,data):
            if path.name=="completed.json":raise OSError("isolated forced pointer failure")
            return atomic_json(path,data)
        try:
            with patch("scripts.production_daily_controller.atomic_json",side_effect=outage):
                led.finish(attempt,"COMPLETED",{"fixture":True})
        except OSError:pass
        else:raise AssertionError("isolated pointer fault not triggered")
        same=RunLedger(root/"ledger").begin("2024-01-02","isolated_slot")
        assert same==(None,"ALREADY_COMPLETED") and len(list(attempt.parent.iterdir()))==1
        return {"scope":"ISOLATED_TEMPORARY_SYNTHETIC_STORAGE_ONLY","executed_at_utc":at,
                "formal_eligible":False,"real_incremental_status":"NOT_RUN","first":s1,"incremented":s2,
                "idempotence_verified":True,"old_revision_preserved":True,"transaction_rollback_verified":True,
                "explicit_synthetic_lane_rejected":True,"restore_logical_equality":True,
                "ledger_pointer_recovery_no_duplicate":True,"restored":restored}
if __name__=="__main__":print(json.dumps(run(),sort_keys=True,indent=2))
