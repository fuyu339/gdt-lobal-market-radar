"""Synthetic transport only: never touches network or credentials."""
import io,json,sqlite3,unittest,urllib.error
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import MagicMock,patch
from datetime import timedelta
from tests.test_hybrid_personal_batch import Fake
from src.collectors import hybrid_personal_collector as c

class LocalHTTP400(unittest.TestCase):
    def diagnostic(self,body,code=400,path='/time_series',params=None):
        p=params or {'symbol':'EUR/JPY','interval':'1day','start_date':'2026-12-01','end_date':'2026-12-02'}
        error=urllib.error.HTTPError('https://test.invalid/NEVER_LOG',code,'NEVER_LOG',None,io.BytesIO(body))
        op=MagicMock();op.open.side_effect=error
        with patch.object(c.urllib.request,'build_opener',return_value=op):
            with self.assertRaises(c._NetworkStop) as got:c._send(path,p,'SYNTHETIC_FIXTURE_ONLY')
        self.assertNotIn('NEVER_LOG',repr(got.exception.diagnostic))
        return got.exception.diagnostic

    def body(self,message='Invalid start_date',code=400):
        return json.dumps({'status':'error','code':code,'message':message}).encode()

    def test_known_bounded_error_classified_only_for_price(self):
        self.assertEqual(self.diagnostic(self.body()),{'category':'HTTP_STATUS','status_code':400,'local_parameter':'START_DATE'})
        self.assertEqual(self.diagnostic(self.body(),path='/api_usage'),{'category':'HTTP_STATUS','status_code':400})

    def test_unknown_body_never_isolated_or_leaked(self):
        for body,code in [(self.body('Unauthorized API key NEVER_LOG'),400),(self.body('Plan limit exceeded'),400),
                         (self.body('Invalid start_date',403),400),(self.body(),429),(self.body(),403),
                         (b'{"status":"error","code":400,"code":400,"message":"Invalid start_date"}',400),
                         (self.body()+b' '*2048,400),(b'<html>NEVER_LOG</html>',400),
                         (b'{"status":"error","code":400,"message":"Invalid start_date","data":"NEVER_LOG"}',400)]:
            with self.subTest(code=code):
                self.assertEqual(self.diagnostic(body,code),{'category':'HTTP_STATUS','status_code':code})

    def test_wire_singleton_has_no_range_classification(self):
        p={'symbol':'EUR/JPY','interval':'1day','start_date':'2026-12-01','end_date':'2026-12-01'}
        self.assertEqual(self.diagnostic(self.body('Invalid date'),params=p)['local_parameter'],'DATE')
        self.assertNotIn('local_parameter',self.diagnostic(self.body('Invalid start_date'),params=p))

    def scenario(self,d,f,diag):
        original=f.send
        def send(path,params,key):
            if path=='/time_series' and params['symbol']=='EUR/JPY' and params['interval']=='1day':
                f.calls.append((f.t,path,dict(params)))
                raise c._NetworkStop(diag)
            return original(path,params,key)
        f.send=send
        return f.run(d,assets=('G18','G19')),original

    def test_local_failure_does_not_block_unrelated_pages_or_replay(self):
        with TemporaryDirectory() as d:
            f=Fake();f.t+=timedelta(minutes=3)
            r,original=self.scenario(d,f,{'category':'HTTP_STATUS','status_code':400,'local_parameter':'START_DATE'})
            self.assertEqual(r['status'],'PERSONAL_CAPTURE_PARTIAL')
            self.assertEqual(r['actual_requests'],5)
            self.assertEqual(r['confirmed_http_200'],4)
            self.assertEqual(r['pages'][0]['status'],'HTTP400_LOCAL_PARAMETER_NO_REPLAY')
            self.assertEqual(r['pages'][0]['network_diagnostic']['local_parameter'],'START_DATE')
            with sqlite3.connect(Path(d)/'current-product.sqlite') as db:
                self.assertEqual(db.execute("SELECT count(*) FROM attempts WHERE status='ATTEMPTED'").fetchone()[0],1)
                self.assertEqual(db.execute('SELECT count(*) FROM captures').fetchone()[0],3)
            with sqlite3.connect(Path(d)/'personal-quota.sqlite') as db:
                self.assertEqual(db.execute("SELECT count(*) FROM debits WHERE outcome='ATTEMPTED'").fetchone()[0],1)
            f.send=original;before=len(f.calls)
            f.run(d,assets=('G18','G19'))
            self.assertEqual(len(f.calls),before)
            old=next(q for _,p,q in f.calls if p=='/time_series' and q['symbol']=='EUR/JPY' and q['interval']=='1day')
            f.t+=timedelta(days=1)
            f.run(d,assets=('G18','G19'))
            new=next(q for _,p,q in f.calls[before:] if p=='/time_series' and q['symbol']=='EUR/JPY' and q['interval']=='1day')
            self.assertGreater(new['start_date'],old['end_date'])

    def test_unknown_400_403_429_transport_still_stop(self):
        for diag in ({'category':'HTTP_STATUS','status_code':400},{'category':'HTTP_STATUS','status_code':403},
                     {'category':'HTTP_STATUS','status_code':429},{'category':'TIMEOUT'}):
            with self.subTest(diag=diag),TemporaryDirectory() as d:
                r,_=self.scenario(d,Fake(),diag)
                self.assertEqual(r['status'],'PERSONAL_NETWORK_OR_HTTP_STOP');self.assertEqual(r['actual_requests'],2)
                self.assertEqual(r['deferred_pages'],3)

    def test_known_rejection_still_consumes_quota(self):
        with TemporaryDirectory() as d:
            # Provider usage 677 + 1 usage debit + 1 price debit + 110 = 789.
            # Another request is permitted at 789; then gate must stop at 790.
            r,_=self.scenario(d,Fake(baseline=677),{'category':'HTTP_STATUS','status_code':400,'local_parameter':'START_DATE'})
            self.assertEqual(r['status'],'PERSONAL_PROVIDER_QUOTA_STOP');self.assertEqual(r['actual_requests'],3)
            self.assertEqual(r['confirmed_http_200'],2)

if __name__=='__main__':unittest.main()
