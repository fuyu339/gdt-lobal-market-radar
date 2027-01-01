"""Exact-day wire regression, offline actual collector / urllib opener seam."""
import json,sqlite3,unittest,urllib.error
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import parse_qs,urlsplit
from unittest.mock import patch,MagicMock
from tests.test_hybrid_personal_batch import Fake
from src.collectors import hybrid_personal_collector as c

class SingletonWireTest(unittest.TestCase):
    def test_wire_only_singleton_d1(self):
        op=MagicMock()
        response=op.open.return_value.__enter__.return_value
        response.status=200;response.read.return_value=b'{}'
        p={'symbol':'EUR/JPY','interval':'1day','start_date':'2026-12-31','end_date':'2026-12-31','outputsize':'1000','order':'ASC'}
        with patch.object(c.urllib.request,'build_opener',return_value=op):
            c._send('/time_series',p,'SYNTHETIC_FIXTURE_ONLY')
            sent=parse_qs(urlsplit(op.open.call_args.args[0].full_url).query)
            self.assertEqual(sent,{'symbol':['EUR/JPY'],'interval':['1day'],'date':['2026-12-31'],'outputsize':['1000'],'order':['ASC']})
            self.assertEqual(p['start_date'],p['end_date']);self.assertNotIn('date',p)
            for q in [dict(p,end_date='2027-01-01'),dict(p,interval='4h',timezone='UTC',start_date='2026-12-31 00:00:00',end_date='2026-12-31 00:00:00')]:
                c._send('/time_series',q,'SYNTHETIC_FIXTURE_ONLY')
                self.assertEqual(parse_qs(urlsplit(op.open.call_args.args[0].full_url).query),{k:[v] for k,v in q.items()})

    def test_real_collector_persists_logical_range_and_does_not_replay(self):
        with TemporaryDirectory() as d:
            f=Fake();f.t+=timedelta(minutes=3)
            # Establish a captured fixture, preserving the existing plan receipt.
            first=f.run(d,assets=('G18',))
            self.assertEqual(first['status'],'PERSONAL_CAPTURE_COMPLETE')
            f.t+=timedelta(days=1)
            sent=[];reject=[True]
            def fake_open(req,timeout):
                parts=urlsplit(req.full_url);params={k:v[0] for k,v in parse_qs(parts.query).items()}
                sent.append((parts.path,params))
                if parts.path=='/api_usage':
                    raw,_=f.send('/api_usage',{},'SYNTHETIC_FIXTURE_ONLY')
                else:
                    self.assertEqual(params['interval'],'1day')
                    self.assertIn('date',params);self.assertNotIn('start_date',params);self.assertNotIn('end_date',params)
                    if reject[0]:
                        raise urllib.error.HTTPError(req.full_url,400,'fixture',None,None)
                    obj={'status':'ok','meta':{'symbol':params['symbol'],'interval':'1day'},'values':[{'datetime':params['date'],'open':'1','high':'2','low':'1','close':'1'}]}
                    raw=json.dumps(obj).encode()
                response=MagicMock();response.__enter__.return_value.status=200;response.__enter__.return_value.read.return_value=raw
                return response
            op=MagicMock();op.open.side_effect=fake_open
            def run():
                with patch.object(c,'now',f.now),patch.object(c.urllib.request,'build_opener',return_value=op):
                    return c.collect(Path(d),assets=('G18',),max_price_requests=1,credential_getter=lambda:'SYNTHETIC_FIXTURE_ONLY')
            failed=run();self.assertEqual(failed['network_diagnostic'],{'category':'HTTP_STATUS','status_code':400,'phase':'PRICE'})
            old=sent[-1][1]['date']
            f.t+=timedelta(days=1);reject[0]=False
            r=run();self.assertEqual(r['confirmed_http_200'],2)
            new=sent[-1][1]['date'];self.assertGreater(new,old)
            with sqlite3.connect(Path(d)/'current-product.sqlite') as db:
                self.assertEqual(db.execute("SELECT lower_label,upper_label,status FROM attempts WHERE period='D1' ORDER BY upper_label DESC LIMIT 2").fetchall(),[(new,new,'CAPTURED'),(old,old,'ATTEMPTED')])
                receipt=json.loads(db.execute("SELECT receipt_json FROM captures JOIN attempts USING(scope_id) WHERE period='D1' AND upper_label=?",(new,)).fetchone()[0])
                self.assertEqual((receipt['request_start'],receipt['request_end']),(new,new))
            with sqlite3.connect(Path(d)/'personal-quota.sqlite') as q:
                self.assertEqual(q.execute("SELECT count(*) FROM debits WHERE outcome='ATTEMPTED'").fetchone()[0],1)
