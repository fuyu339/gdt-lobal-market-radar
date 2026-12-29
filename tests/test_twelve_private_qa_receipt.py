import unittest,tempfile,sqlite3,json
from pathlib import Path
from contextlib import closing
from dataclasses import asdict
from src.collectors.twelve_data_bounded import windows
from src.collectors.twelve_private_qa_receipt import (
    APP_ID,FIXTURE,_sha,extract_windows_metadata,validate_metadata)

SCHEMA="""
create table meta(key text primary key,value text not null);
create table pages(window_id text,revision int,symbol text,interval text,start_date text,end_date text,observed_at_utc text,data_sha256 text,row_count int);
create table bars(window_id text,revision int,stamp text,open text,high text,low text,close text);
create table bar_identity(symbol text,interval text,stamp text,window_id text);
"""
class PrivateQAMetadata(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.path=Path(self.tmp.name)/'twelve-private.sqlite3'
        self.w=windows('EUR/USD','1day')[0];self.wid=_sha(asdict(self.w))
        with closing(sqlite3.connect(self.path)) as c:
            c.execute(f'pragma application_id={APP_ID}')
            c.executescript(SCHEMA)
            c.executemany('insert into meta values (?,?)',[('lane',FIXTURE),('version','1')])
            for rev in (0,1):
                c.execute('insert into pages values (?,?,?,?,?,?,?,?,?)',(self.wid,rev,self.w.symbol,self.w.interval,self.w.start_date,self.w.end_date,'2026-12-24T01:00:00+00:00','a'*64,2))
                for s in ('2010-01-04','2010-01-05'):
                    c.execute('insert into bars values (?,?,?,?,?,?,?)',(self.wid,rev,s,'999999.12345678','999999.12345678','999999.12345678','999999.12345678'))
            c.executemany('insert into bar_identity values (?,?,?,?)',[(self.w.symbol,self.w.interval,s,self.wid) for s in ('2010-01-04','2010-01-05')]);c.commit()
    def tearDown(self):self.tmp.cleanup()
    def update(self,sql,params=()):
        with closing(sqlite3.connect(self.path)) as c:c.execute(sql,params);c.commit()
    def test_private_metadata_read_only_revisions_and_no_price_or_provider_digest(self):
        before=self.path.read_bytes()
        r=extract_windows_metadata(self.path,fixture=True);a=validate_metadata(r,fixture=True)
        self.assertEqual(before,self.path.read_bytes())
        self.assertEqual(r['total_latest_rows'],2);self.assertEqual(r['rows'][0]['latest_revision'],1)
        self.assertEqual(a['status'],'RECEIVED_UNVERIFIED_PRIVATE_QA_METADATA')
        self.assertFalse(a['source_prices_recomputed']);self.assertFalse(a['formal_research'])
        b=json.dumps(r);self.assertNotIn('999999',b);self.assertNotIn('a'*64,b)
        self.assertEqual(r,extract_windows_metadata(self.path,fixture=True))
    def test_no_real_access_without_review_and_lane(self):
        with self.assertRaises(PermissionError):extract_windows_metadata(self.path)
        r=extract_windows_metadata(self.path,fixture=True)
        with self.assertRaises(ValueError):validate_metadata(r)
    def test_forbidden_fields_and_forged_qualification_even_rehashed(self):
        r=extract_windows_metadata(self.path,fixture=True)
        for amend in ('add_price','formal','wrong_asset','wrong_cut','bad_total','dup'):
            q=json.loads(json.dumps(r))
            if amend=='add_price':q['rows'][0]['open']=1.2
            elif amend=='formal':q['formal_research']=True
            elif amend=='wrong_asset':q['rows'][0]['symbol']='XAU/USD'
            elif amend=='wrong_cut':q['rows'][0]['last']='2022-01-01'
            elif amend=='bad_total':q['total_latest_rows']=3
            else:q['rows'].append(q['rows'][0])
            q['metadata_sha256']=_sha({k:v for k,v in q.items() if k!='metadata_sha256'})
            with self.assertRaises(ValueError):validate_metadata(q,fixture=True)
    def test_out_of_cut_and_unknown_window_rejected_before_price_use(self):
        self.update('update bars set stamp=? where revision=1 and stamp=?',('2022-01-01','2010-01-05'))
        with self.assertRaises(ValueError):extract_windows_metadata(self.path,fixture=True)
        self.update('update pages set window_id=? where revision=1',('b'*64,))
        with self.assertRaises(ValueError):extract_windows_metadata(self.path,fixture=True)
    def test_mismatched_counts_identity_and_missing_revision(self):
        self.update('update pages set row_count=3 where revision=1')
        with self.assertRaises(ValueError):extract_windows_metadata(self.path,fixture=True)
        self.update('update pages set row_count=2 where revision=1')
        self.update('delete from bar_identity where stamp=?',('2010-01-05',))
        with self.assertRaises(ValueError):extract_windows_metadata(self.path,fixture=True)
    def test_actual_offline_collector_to_metadata_handoff(self):
        from datetime import datetime,timezone
        from src.collectors.windows_twelve_data_local import collect_fixture
        from src.collectors.twelve_data_transport import FixtureTransport
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            ws=windows("EUR/USD","1h")
            payload={_sha(asdict(w)):{"kind":"OK","response":{"status":"ok","meta":{"symbol":w.symbol,"interval":w.interval,"timezone":"UTC"},"values":[{"datetime":w.start_date,"open":"7711.12345","high":"7712.12345","low":"7710.12345","close":"7711.12346"}]}} for w in ws}
            result=collect_fixture(root,symbol="EUR/USD",interval="1h",transport=FixtureTransport(json.dumps(payload).encode()),clock=lambda:datetime(2026,12,24,tzinfo=timezone.utc))
            path=root/"twelve-private.sqlite3"
            r=extract_windows_metadata(path,fixture=True)
            self.assertEqual(result["latest_geometry_rows"],len(ws));self.assertEqual(r["total_latest_rows"],len(ws))
            self.assertEqual(validate_metadata(r,fixture=True)["window_count"],len(ws))
            self.assertNotIn("7711.12345",json.dumps(r));self.assertFalse(r["formal_research"])
    def test_manual_export_CLI_default_no_key_real_gate(self):
        from scripts import windows_twelve_metadata_handoff as cli
        from contextlib import redirect_stdout
        from unittest.mock import patch
        import io
        o=io.StringIO()
        with redirect_stdout(o):self.assertEqual(cli.main([]),0)
        a=json.loads(o.getvalue())
        self.assertTrue(all(a[f] is False for f in cli.FLAGS))
        self.assertTrue(all(a[f]=="" for f in cli.HASHES))
        with self.assertRaises(PermissionError):cli.reviewed(a)
        with patch.object(cli.local,"_is_windows",return_value=False),patch.object(cli.local,"_private_root",side_effect=AssertionError("no local access")):
            o=io.StringIO()
            with redirect_stdout(o):
                self.assertEqual(cli.main(["export","--private-root",self.tmp.name,"--review",str(Path(self.tmp.name)/"absent.json")]),2)
            self.assertEqual(json.loads(o.getvalue())["status"],"HANDOFF_BLOCKED")
    def test_expired_manual_review_and_hardlinked_database_fail_closed(self):
        from scripts import windows_twelve_metadata_handoff as cli
        import os
        a=cli.template()
        a.update({f:True for f in cli.FLAGS});a.update({h:"a"*64 for h in cli.HASHES})
        a.update(reviewed_at_utc="2025-01-01T00:00:00+00:00",verified_until_utc="2025-01-02T00:00:00+00:00")
        with self.assertRaises(PermissionError):cli.reviewed(a)
        os.link(self.path,self.path.with_name("other-link.sqlite"))
        with self.assertRaisesRegex(ValueError,"QA_METADATA_DB_LINK_REFUSED"):extract_windows_metadata(self.path,fixture=True)
    def test_db_journal_gate(self):
        p=Path(str(self.path)+'-wal');p.write_bytes(b'fake')
        with self.assertRaises(ValueError):extract_windows_metadata(self.path,fixture=True)
