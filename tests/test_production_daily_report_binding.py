import json,hashlib,tempfile,unittest
from datetime import datetime,UTC
from pathlib import Path
from scripts.production_daily_controller import atomic_json,verify_attempt_report

class DailyReportBindingTests(unittest.TestCase):
    def make(self,root):
        output=root/"reports";mp=root/"collector.json";day="2026-12-23"
        asof="2026-12-22T22:00:02+00:00";generated="2026-12-22T22:00:03+00:00"
        sid="1"*64;rules="2"*64
        run=hashlib.sha256(json.dumps([rules,sid,asof,generated],ensure_ascii=False).encode()).hexdigest()[:24]
        archive=output/day/run;path=archive/f"Global_Radar_v4.2_{day}.json"
        report={"schema_version":"v4.2-production-1","run_id":run,"report_date":day,
                "status":"BLOCKED","saved":True,"archive_path":str(archive),"rules_hash":rules,
                "source_snapshot_id":sid,"as_of":asof,"generated_at":generated}
        atomic_json(mp,{"snapshot_id":sid,"as_of":asof})
        atomic_json(path,report);atomic_json(archive/"manifest.json",report)
        atomic_json(output/"latest.json",{"run_id":run,"report_date":day,"status":"BLOCKED","report_json":str(path)})
        return output,mp,day,run,path,report
    def verify(self,output,mp,day,prior=None,start="2026-12-22T22:00:01+00:00"):
        return verify_attempt_report(output,mp,{"local_date":day},start,prior,now=datetime(2026,12,22,22,0,4,tzinfo=UTC))
    def test_fresh_blocked_report_binding_not_false_success(self):
        with tempfile.TemporaryDirectory() as d:
            o,m,day,run,path,r=self.make(Path(d));v=self.verify(o,m,day)
            self.assertEqual(v["formal_status"],"BLOCKED");self.assertEqual(v["report_run_id"],run)
            self.assertEqual(v["archive_sha256"],hashlib.sha256(path.read_bytes()).hexdigest())
            with self.assertRaisesRegex(ValueError,"STALE"):self.verify(o,m,day,run)
            with self.assertRaisesRegex(ValueError,"TIME"):self.verify(o,m,day,start="2026-12-22T22:00:03+00:00")
    def test_tampered_snapshot_pointer_and_archive_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            o,m,day,run,path,r=self.make(Path(d))
            atomic_json(m,{"snapshot_id":"3"*64,"as_of":r["as_of"]})
            with self.assertRaisesRegex(ValueError,"SCOPE"):self.verify(o,m,day)
            atomic_json(m,{"snapshot_id":r["source_snapshot_id"],"as_of":r["as_of"]})
            r["status"]="COMPLETED";atomic_json(path,r)
            with self.assertRaisesRegex(ValueError,"MANIFEST"):self.verify(o,m,day)
            r["status"]="BLOCKED";r["synthetic_fixture"]=True;atomic_json(path,r)
            with self.assertRaisesRegex(ValueError,"SCOPE"):self.verify(o,m,day)
            atomic_json(o/"latest.json",{"run_id":run,"report_date":day,"status":"BLOCKED","report_json":str(m)})
            with self.assertRaisesRegex(ValueError,"PATH"):self.verify(o,m,day)
