import json,sqlite3,unittest,os
from tempfile import TemporaryDirectory
from pathlib import Path
from contextlib import closing
from unittest.mock import patch
from tests.test_hybrid_personal_metadata_expansion import MetaFake
from src.collectors import hybrid_personal_collector as c,hybrid_personal_catalog as catalog,hybrid_personal_expansion_rights as rights
from src.research_simplified import hybrid_personal_expansion_after_report as post
class ETFMetaFake(MetaFake):
    def send(self,path,params,key):
        if path=='/symbol_search' and params.get('symbol') in {x[0] for x in c.ETF_DIRECTORY.values()}:
            self.calls.append((self.t,path,params));symbol=params['symbol'];mic=next(m for s,m in c.ETF_DIRECTORY.values() if s==symbol)
            exact={'symbol':symbol,'mic_code':mic,'instrument_type':'ETF','currency':'CNY','exchange_timezone':'Asia/Shanghai','access':{'plan':'Pro'}}
            wrong={**exact,'mic_code':'XNAS'}
            rows=[wrong,exact] if symbol=='510050' else ([wrong] if symbol=='588000' else [exact,exact])
            return json.dumps({'status':'ok','data':rows}).encode(),self.t
        if path=='/time_series':raise AssertionError('ETF_PRICE_FORBIDDEN')
        return super().send(path,params,key)

class ETFDirectory(unittest.TestCase):
    def test_exact_roster_and_identity_only(self):
        ids={a for a,_,_ in catalog.etf_directory_candidates()};self.assertEqual(len(ids),18);self.assertFalse(ids&{'A01','A02','A04','A06','A10','A21'});self.assertFalse(ids&set(rights.ASSETS))
        self.assertTrue(c._metadata_route_allowed('/symbol_search',{'symbol':'510050','show_plan':'true','outputsize':'120'}));self.assertFalse(c._metadata_route_allowed('/symbol_search',{'symbol':'510300','show_plan':'true','outputsize':'120'}));self.assertFalse(c._metadata_route_allowed('/earliest_timestamp',{'symbol':'510050','interval':'1day'}))
        with TemporaryDirectory() as d:
            f=ETFMetaFake();r=f.run(d,metadata_batch='etf-1');self.assertEqual(r['status'],'METADATA_PASS_RECORDED');self.assertEqual(r['actual_requests'],4)
            with closing(sqlite3.connect(Path(d)/'personal-quota.sqlite')) as q:
                got={a:(status,json.loads(receipt)) for a,status,receipt in q.execute('SELECT asset,status,receipt FROM expansion_metadata')}
                self.assertEqual(got['A03'][0],'ETF_DIRECTORY_IDENTITY_VERIFIED_PRICE_NOT_RUN');self.assertEqual(got['A05'][0],'ETF_DIRECTORY_UNVERIFIED_PRICE_NOT_RUN');self.assertEqual(got['A07'][0],'ETF_DIRECTORY_UNVERIFIED_PRICE_NOT_RUN')
                self.assertTrue(all(x[1]['price_reads']=='NOT_RUN' and x[1]['directory']['exchange_public_minimum']=='PRO_PLUS' for x in got.values()));self.assertEqual(q.execute('SELECT count(*) FROM debits').fetchone()[0],4)
            n=len(f.calls);self.assertEqual(f.run(d,metadata_batch='etf-1')['status'],'METADATA_NO_REPLAY');self.assertEqual(len(f.calls),n)
            with self.assertRaises(ValueError):f.run(d,assets=('A03',))
    def test_directory_default_off_and_lower_priority(self):
        from tests.test_hybrid_personal_daily import PersonalDaily
        from src.research_simplified import hybrid_personal_daily as daily
        h=PersonalDaily();h.setUp();self.addCleanup(h.doCleanups);f=ETFMetaFake()
        # Real local collector / quota DB / private backup pipeline, fake transport only.
        def capture(root,**kw):
            if kw.get('metadata_batch'):return c.collect_batches(root,**kw)
            return h.capture(root,**kw)
        run=lambda now,state,allow_new=False:daily.run(state,h.store,lambda:'SYNTHETIC_FIXTURE_ONLY',now=now,allow_new=allow_new,capture=capture,scan=h.scan,archive_report=lambda o,r:list(o.iterdir()),assets=('G18',),enable_registered_expansion=True,advance_registered_expansion=True)
        with patch.object(c,'now',f.now),patch.object(c.time,'sleep',f.wait),patch.object(c,'_send',f.send),patch.dict(os.environ,{'GDT_ENABLE_ETF_DIRECTORY':'false'}):
            r=run(f.t,h.root/'one',True)
        self.assertEqual(r['status'],'PRIVATE_DAILY_COMPLETE');self.assertFalse(any(s['stage']=='etf_identity_only' for s in r['after_report_expansion']['stages']))
        f.t+=__import__('datetime').timedelta(days=1)
        with patch.object(c,'now',f.now),patch.object(c.time,'sleep',f.wait),patch.object(c,'_send',f.send),patch.dict(os.environ,{'GDT_ENABLE_ETF_DIRECTORY':'true'}):
            r=run(f.t,h.root/'next')
        self.assertEqual(r['status'],'PRIVATE_DAILY_COMPLETE');self.assertEqual(r['after_report_expansion']['stages'][-1]['stage'],'etf_identity_only');self.assertEqual(r['after_report_expansion']['stages'][-1]['etf_price'],'BLOCKED_BASIC_PRO_PLUS')
