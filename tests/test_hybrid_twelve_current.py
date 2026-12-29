import json
from datetime import datetime, timezone, timedelta
from unittest import TestCase, mock
from src.collectors import hybrid_twelve_current as m

NOW=datetime(2026,12,26,12,tzinfo=timezone.utc)

class HybridTwelveCurrent(TestCase):
    def plan(self,asset='G18',period='D1',start='2025-11-01',end='2026-12-25'):
        return m.plan(asset,period,start,end,now=NOW)

    def test_plan_registered_and_gate_before_any_secret(self):
        p=self.plan()
        with mock.patch.object(m,'_keychain_secret') as kc,mock.patch.object(m,'_cloud_secret') as cs:
            out=m.collect(p,'macos-keychain')
        kc.assert_not_called();cs.assert_not_called()
        self.assertEqual(out['status'],'BLOCKED_ACCOUNT_COORDINATOR_NOT_REGISTERED')
        self.assertEqual(out['requests'],0)
        self.assertEqual(self.plan('G19')['symbol'],'EUR/CHF')

    def test_date_and_m5_stops(self):
        for a,p,s,e in [('G01','D1','2025-11-01','2026-12-25'),('G18','D1','2021-01-01','2026-12-25'),('G18','D1','2025-11-01','2026-12-26'),('G18','H4','2026-09-01 00:00:00','2026-12-26 08:00:00')]:
            with self.subTest(a=a,p=p),self.assertRaises(ValueError):self.plan(a,p,s,e)

    def test_private_format_validation_not_owner_proof(self):
        p=self.plan()
        body={'status':'ok','meta':{'symbol':'EUR/JPY','interval':'1day'},'values':[
            {'datetime':'2026-12-24','open':'2.000','high':'3.01','low':'1.5','close':'2.1'},
            {'datetime':'2026-12-25','open':'4','high':'3','low':'1','close':'2'}]}
        r,rows,bad=m.validate_response(json.dumps(body).encode(),p,NOW)
        self.assertEqual(rows,[('2026-12-24','2.000','3.01','1.5','2.1')])
        self.assertEqual(bad,['2026-12-25'])
        self.assertFalse(r['actual_network_verified']);self.assertFalse(r['source_owner_registered'])
        self.assertIsNone(r['account_lease_receipt_sha256'])
        body['values'].reverse()
        with self.assertRaises(ValueError):m.validate_response(json.dumps(body).encode(),p,NOW)
        with self.assertRaises(ValueError):m.validate_response(b'{"status":"ok","status":"ok"}',p,NOW)

    def test_h4_sydney_different_utc_phases_preserve_original(self):
        p=self.plan('G19','H4','2026-09-01 00:00:00','2026-12-26 04:00:00')
        body={'status':'ok','meta':{'symbol':'EUR/CHF','interval':'4h','timezone':'UTC'},'values':[
            {'datetime':d,'open':'2.00','high':'3','low':'1','close':'2.1'}
            for d in ('2026-09-01 01:00:00','2026-12-26 04:00:00')]}
        r,rows,bad=m.validate_response(json.dumps(body).encode(),p,NOW)
        self.assertEqual([x[0] for x in rows],['2026-09-01 01:00:00','2026-12-26 04:00:00'])
        self.assertEqual(bad,[])
        body['values'][0]['datetime']='2026-09-01 00:00:00'
        with self.assertRaises(ValueError):m.validate_response(json.dumps(body).encode(),p,NOW)

    def test_credential_mock_only(self):
        key='synthetic-not-real-token'
        with mock.patch.object(m.platform,'system',return_value='Darwin'), mock.patch.object(m.subprocess,'run',return_value=mock.Mock(returncode=0,stdout=(key+'\n').encode())) as run:
            self.assertEqual(m._keychain_secret(),key)
        self.assertNotIn(key,run.call_args.args[0]);self.assertEqual(run.call_args.kwargs['stderr'],m.subprocess.DEVNULL)
        with mock.patch.dict(m.os.environ,{m.SECRET_ENV:key}):
            self.assertEqual(m._cloud_secret(),key)
            self.assertNotIn(m.SECRET_ENV,m.os.environ)

    def test_rolling_quota_boundaries_not_owner_proof(self):
        six=[NOW-timedelta(seconds=i) for i in range(1,7)]
        self.assertTrue(m.quota_decision(six,now=NOW)['within_local_budget'])
        self.assertFalse(m.quota_decision(six+[NOW],now=NOW)['within_local_budget'])
        self.assertTrue(m.quota_decision([NOW-timedelta(minutes=5)]*789,now=NOW)['within_local_budget'])
        self.assertFalse(m.quota_decision([NOW-timedelta(minutes=5)]*790,now=NOW)['within_local_budget'])
        self.assertFalse(m.quota_decision([],now=NOW)['global_account_owner_verified'])
        with self.assertRaises(ValueError):m.quota_decision([NOW+timedelta(seconds=1)],now=NOW)
