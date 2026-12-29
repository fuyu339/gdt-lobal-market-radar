"""Reader negative controls; in-memory synthetic payload, no network."""
import json,sqlite3,unittest
from datetime import datetime,timezone,timedelta
from src.collectors import hybrid_twelve_current as i,hybrid_twelve_owner as o
from src.research_simplified.hybrid_personal_core import load_source
class PersonalCoreReader(unittest.TestCase):
    def setUp(self):
        self.c=sqlite3.connect(':memory:');self.addCleanup(self.c.close)
        self.c.executescript("""CREATE TABLE attempts(scope_id,asset,period,lower_label,upper_label,plan_sha,status);
        CREATE TABLE captures(scope_id,receipt_json,original_response);
        CREATE TABLE rows(scope_id,source_label,o,h,l,c);
        CREATE TABLE invalid_labels(scope_id,source_label);""")
        cap=datetime(2026,12,26,12,tzinfo=timezone.utc);end=cap.date()-timedelta(days=1);start=end-timedelta(days=249)
        p=i.plan('G18','D1',start.isoformat(),end.isoformat(),now=cap)
        values=[dict(datetime=(start+timedelta(days=n)).isoformat(),open='2.1',high='3',low='1',close='2')for n in range(250)]
        raw=json.dumps({'status':'ok','meta':{'symbol':i.ASSETS['G18'],'interval':'1day'},'values':values}).encode()
        self.r,rows,bad=i.validate_response(raw,p,cap)
        self.r.update(scope_id='fixture',request_plan=p,accepted_rows_sha256=o._digest(rows),invalid_labels_sha256=o._digest(bad),actual_network_verified=True,personal_scope='GDT_USER_20261230_PRIVATE_PERSONAL')
        self.c.execute('INSERT INTO attempts VALUES(?,?,?,?,?,?,?)',('fixture','G18','D1',p['request']['start_date'],p['request']['end_date'],p['plan_sha256'],'CAPTURED'))
        self.c.execute('INSERT INTO captures VALUES(?,?,?)',('fixture',json.dumps(self.r),raw))
        self.c.executemany('INSERT INTO rows VALUES(?,?,?,?,?,?)',[('fixture',*x)for x in rows])
    def test_exact_raw_and_marker(self):
        self.assertEqual(len(load_source(self.c,'G18','D1')['frame']),250)
        self.c.execute("UPDATE rows SET c='2.2' WHERE source_label=(SELECT min(source_label) FROM rows)")
        with self.assertRaisesRegex(ValueError,'RAW_NORMALIZED_PARITY'):load_source(self.c,'G18','D1')
    def test_unapproved_marker_rejected(self):
        self.r.pop('personal_scope');self.c.execute('UPDATE captures SET receipt_json=?',(json.dumps(self.r),))
        with self.assertRaisesRegex(ValueError,'PERSONAL_CAPTURE_MARKER'):load_source(self.c,'G18','D1')
