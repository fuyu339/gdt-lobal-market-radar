"""Existing source-matrix reference-only adapter; synthetic XML, no market network."""
import hashlib,sqlite3,unittest,json
from contextlib import closing
from datetime import datetime,timedelta,timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from src.collectors import hybrid_personal_treasury_reference as ref
from src.research_simplified import hybrid_simple_backup as b
def xml(rows):
    return ('<feed xmlns="http://www.w3.org/2005/Atom" xmlns:m="http://schemas.microsoft.com/ado/2007/08/dataservices/metadata" xmlns:d="http://schemas.microsoft.com/ado/2007/08/dataservices">'+''.join(f'<entry><content><m:properties><d:NEW_DATE>{day}T00:00:00</d:NEW_DATE><d:BC_2YEAR>{two}</d:BC_2YEAR><d:BC_10YEAR>{ten}</d:BC_10YEAR></m:properties></content></entry>' for day,two,ten in rows)+'</feed>').encode()
class TreasuryReference(unittest.TestCase):
    def test_reference_month_attribution_dedup_future_and_unknown(self):
        with TemporaryDirectory() as tmp:
            root=b.private(Path(tmp));lock=root/'production.lock';now=datetime(2026,12,30,22,tzinfo=timezone.utc)
            calls=[];rows=[('2026-12-29','3.1','4.1'),('2026-12-30','3.2','4.2')]
            def fake(url,iid,source):
                calls.append(url);raw=xml(rows);return raw,{'status':'HTTP_OK','sha256':hashlib.sha256(raw).hexdigest()}
            a=ref.run(root,now,lock_path=lock,fetcher=fake);self.assertEqual(a['status'],'REFERENCE_CAPTURED_ONLY');self.assertEqual(a['new_reference_rows'],2)
            self.assertEqual(len(calls),1);self.assertIn('field_tdr_date_value_month=202612',calls[0])
            self.assertFalse(a['actual_market_ohlc']);self.assertTrue(all(r['ohlc']=='NOT_RUN' and r['latest']['date']=='2026-12-29' for r in a['assets']))
            self.assertEqual(ref.run(root,now,lock_path=lock,fetcher=fake)['status'],'REFERENCE_ALREADY_ATTEMPTED_NO_REPLAY');self.assertEqual(len(calls),1)
            a=ref.run(root,now+timedelta(days=1),lock_path=lock,fetcher=fake);self.assertEqual(a['new_reference_rows'],2)
            self.assertTrue(all(r['observations']==2 for r in a['assets']))
            def bad(*args):calls.append('error');raise OSError('transport')
            later=now+timedelta(days=2);self.assertEqual(ref.run(root,later,lock_path=lock,fetcher=bad)['status'],'REFERENCE_ATTEMPT_UNKNOWN_NO_REPLAY')
            n=len(calls);self.assertEqual(ref.run(root,later,lock_path=lock,fetcher=bad)['status'],'REFERENCE_ALREADY_ATTEMPTED_NO_REPLAY');self.assertEqual(len(calls),n)
    def test_private_daily_opt_in_saved_no_ohlc_ranking_and_same_day_no_replay(self):
        from tests.test_hybrid_personal_daily import PersonalDaily
        from src.research_simplified import hybrid_personal_daily as daily
        h=PersonalDaily();h.setUp();self.addCleanup(h.doCleanups);calls=[]
        now=datetime(2026,12,30,22,tzinfo=timezone.utc)
        def fake(url,iid,source):
            calls.append(url);raw=xml([('2026-12-29','3.1','4.1')]);return raw,{'status':'HTTP_OK','sha256':hashlib.sha256(raw).hexdigest()}
        original=ref.run
        def capture(root,**kw):r=h.capture(root,**kw);r['status']='PERSONAL_CAPTURE_COMPLETE';return r
        def scan(root,assets,output,**kw):
            from src.research_simplified import hybrid_personal_core as core,hybrid_phase_paired_report as paired,hybrid_stage_score_v12 as model
            scopes=core.treasury_reference_scopes(kw['reference_context'])
            self.assertEqual({x['instrument_id'] for x in scopes},{'G02','G03'})
            report=paired._build(scopes,synthetic=False,model_definition_sha=model.DEFINITION_SHA256)
            self.assertFalse(report['pair_rows'])
            html=''.join(part.decode() for part in paired._html_chunks(report))
            self.assertIn('官方美债期限收益率参考',html)
            self.assertIn('不参与关键位置',html)
            return h.scan(root,assets,output)
        with patch.object(ref,'run',side_effect=lambda *a,**kw:original(*a,**kw,fetcher=fake)):
            r=daily.run(h.root/'first',h.store,lambda:None,now=now,allow_new=True,capture=capture,scan=scan,archive_report=lambda o,r:list(o.iterdir()),enable_treasury_reference=True)
            self.assertEqual(r['status'],'PRIVATE_DAILY_COMPLETE');self.assertEqual(r['reference_context']['status'],'REFERENCE_CAPTURED_ONLY')
            _,manifest=b.latest(h.store,daily.DATA);name=next(k for k in manifest['files'] if k.endswith('.run-summary.json'));q=h.root/'summary.json';b.reconstruct(h.store,manifest,name,q);saved=json.loads(q.read_bytes())
            self.assertEqual(saved['reference_context']['kind'],'REFERENCE_ONLY');self.assertFalse(saved['reference_context']['actual_market_ohlc'])
            self.assertEqual(daily.run(h.root/'next',h.store,lambda:None,now=now,capture=capture,scan=h.scan,archive_report=lambda o,r:list(o.iterdir()),enable_treasury_reference=True)['status'],'ALREADY_COMPLETE_CLOUD_BACKUP')
        self.assertEqual(len(calls),1)
        with closing(sqlite3.connect(h.root/'next'/'data'/daily.DATA)) as db:self.assertEqual(db.execute('SELECT count(*) FROM personal_treasury_reference').fetchone()[0],2)
