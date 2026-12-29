from pathlib import Path
from tempfile import TemporaryDirectory
from datetime import datetime,timezone
import json,sqlite3,unittest
from unittest.mock import patch
from src.collectors import hybrid_personal_collector as c

class TestPersonalCollector(unittest.TestCase):
    def test_caps_and_next_labels(self):
        t=datetime(2026,12,29,21,0,tzinfo=timezone.utc)
        p=list(c.plans(('G18','G19'),t,{('G18','D1'):'2026-12-27'}))
        self.assertEqual(len(p),4)
        self.assertEqual(p[0]['request']['start_date'],'2026-12-28')
        with TemporaryDirectory() as d:
            with self.assertRaises(ValueError):c.collect(Path(d),assets=('EURUSD',),credential_getter=lambda:None)
    def test_committed_predebit_on_network_failure(self):
        with TemporaryDirectory() as d:
            with patch.object(c,'_send',side_effect=ValueError('PERSONAL_NETWORK_OR_HTTP_STOP')):
                r=c.collect(Path(d),credential_getter=lambda:'SYNTHETIC_FIXTURE_ONLY')
            self.assertEqual(r['actual_requests'],1)
            self.assertEqual(r['status'],'PERSONAL_NETWORK_OR_HTTP_STOP')
            with sqlite3.connect(Path(d)/'personal-quota.sqlite') as q:
                self.assertEqual(q.execute('SELECT kind,outcome FROM debits').fetchall(),[('/api_usage','ATTEMPTED')])
    def test_private_capture_validation(self):
        with TemporaryDirectory() as d:
            def send(path,params,key):
                stamp=c.now()
                if path=='/api_usage':
                    obj=dict(plan_category='basic',current_usage=0,plan_limit=8,daily_usage=0,plan_daily_limit=800,timestamp=stamp.strftime('%Y-%m-%d %H:%M:%S'))
                else:
                    obj={'status':'ok','meta':{'symbol':params['symbol'],'interval':params['interval']},'values':[{'datetime':params['end_date'],'open':'1','high':'2','low':'1','close':'1'}]}
                return json.dumps(obj).encode(),stamp
            with patch.object(c,'_send',side_effect=send):
                r=c.collect(Path(d),credential_getter=lambda:'SYNTHETIC_FIXTURE_ONLY',max_price_requests=1)
            self.assertEqual(r['status'],'PERSONAL_CAPTURE_COMPLETE')
            self.assertEqual(r['actual_requests'],2)
            self.assertEqual(r['pages'][0]['valid_rows'],1)
            with sqlite3.connect(Path(d)/'current-product.sqlite') as db:
                self.assertEqual(db.execute('SELECT count(*) FROM captures').fetchone()[0],1)
