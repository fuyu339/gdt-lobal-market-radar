"""Narrow private transport classification; no real requests."""
import socket,ssl,urllib.error,unittest,sqlite3,json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch,MagicMock
from tests.test_hybrid_personal_batch import Fake
from src.collectors import hybrid_personal_collector as c
from datetime import timedelta

class NetworkDiagnostic(unittest.TestCase):
    def test_no_exception_payload_in_private_classification(self):
        cases=[
          (urllib.error.HTTPError('https://test.invalid/SECRET',429,'SECRET',None,None),{'category':'HTTP_STATUS','status_code':429}),
          (urllib.error.URLError(socket.gaierror(1,'SECRET')),{'category':'DNS'}),
          (urllib.error.URLError(TimeoutError('SECRET')),{'category':'TIMEOUT'}),
          (ssl.SSLError('SECRET'),{'category':'TLS'}),
          (urllib.error.URLError('SECRET'),{'category':'TRANSPORT_UNKNOWN'})]
        for exc,want in cases:
            op=MagicMock();op.open.side_effect=exc
            with self.subTest(want=want), patch.object(c.urllib.request,'build_opener',return_value=op):
                with self.assertRaises(c._NetworkStop) as got:c._send('/api_usage',{},'SYNTHETIC_FIXTURE_ONLY')
                self.assertEqual(str(got.exception),'PERSONAL_NETWORK_OR_HTTP_STOP')
                self.assertEqual(got.exception.diagnostic,want)
                self.assertNotIn('SECRET',repr(got.exception.diagnostic))
    def test_price_stop_keeps_unknown_debits_and_disjoint_next_day(self):
        with TemporaryDirectory() as d:
            f=Fake();f.t+=timedelta(minutes=3);original=f.send
            def stop(path,params,key):
                if path=='/time_series':
                    f.calls.append((f.t,path,dict(params)))
                    raise c._NetworkStop({'category':'HTTP_STATUS','status_code':429})
                return original(path,params,key)
            f.send=stop;first=f.run(d,assets=('G18',))
            self.assertEqual(first['status'],'PERSONAL_NETWORK_OR_HTTP_STOP')
            self.assertEqual(first['network_diagnostic'],{'category':'HTTP_STATUS','status_code':429,'phase':'PRICE'})
            self.assertEqual(first['actual_requests'],2);self.assertEqual(first['confirmed_http_200'],1)
            with sqlite3.connect(Path(d)/'personal-quota.sqlite') as q:
                self.assertEqual(q.execute("SELECT kind,outcome FROM debits ORDER BY id").fetchall(),[('/api_usage','HTTP_200'),('/time_series','ATTEMPTED')])
            old=next(q for _,p,q in f.calls if p=='/time_series')
            f.send=original;f.t+=timedelta(days=1);before=len(f.calls)
            f.run(d,assets=('G18',))
            new=next(q for _,p,q in f.calls[before:] if p=='/time_series' and q['interval']==old['interval'])
            self.assertGreater(new['start_date'],old['end_date'])
if __name__=='__main__':unittest.main()
