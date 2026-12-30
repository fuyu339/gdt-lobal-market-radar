"""A new daily upper label must not replay any earlier attempted interval."""
from datetime import datetime,timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from contextlib import closing
import sqlite3,unittest,json
from tests.test_hybrid_personal_batch import Fake

class AttemptedTailTest(unittest.TestCase):
    def test_unknown_base_scope_next_day_collects_disjoint_tail(self):
        with TemporaryDirectory() as d:
            f=Fake(unknown='EUR/JPY')
            f.t+=timedelta(minutes=3)
            first=f.run(d,assets=('G18',))
            self.assertEqual(first['status'],'PERSONAL_NETWORK_OR_HTTP_STOP')
            old=next(q for _,p,q in f.calls if p=='/time_series')
            f.unknown=None; f.t+=timedelta(days=1); before=len(f.calls)
            next_run=f.run(d,assets=('G18',))
            new=next(q for _,p,q in f.calls[before:] if p=='/time_series' and q['interval']==old['interval'])
            self.assertGreater(new['start_date'],old['end_date'])
            self.assertEqual(next_run['status'],'PERSONAL_CAPTURE_PARTIAL')
            self.assertIn('SOURCE_PRIOR_UNKNOWN_WINDOW_NO_REPLAY',{p.get('status') for p in next_run['pages']})
            with closing(sqlite3.connect(Path(d)/'current-product.sqlite')) as db:
                self.assertEqual(db.execute("SELECT count(*) FROM attempts WHERE status='ATTEMPTED'").fetchone()[0],1)
            with closing(sqlite3.connect(Path(d)/'personal-quota.sqlite')) as db:
                self.assertEqual(db.execute("SELECT count(*) FROM debits WHERE outcome='ATTEMPTED'").fetchone()[0],1)
    def test_captured_missing_tail_cross_day_is_not_resent(self):
        with TemporaryDirectory() as d:
            f=Fake();f.t+=timedelta(minutes=3)
            original=f.send
            def delayed(path,params,key):
                raw,t=original(path,params,key)
                if path=='/time_series' and params['interval']=='1day':
                    obj=json.loads(raw)
                    obj['values'][0]['datetime']=(datetime.fromisoformat(params['end_date'])-timedelta(days=1)).date().isoformat()
                    return json.dumps(obj).encode(),t
                return raw,t
            f.send=delayed; f.run(d,assets=('G18',))
            old=next(q for _,p,q in f.calls if p=='/time_series' and q['interval']=='1day')
            f.send=original; f.t+=timedelta(days=1);before=len(f.calls)
            next_run=f.run(d,assets=('G18',))
            new=next(q for _,p,q in f.calls[before:] if p=='/time_series' and q['interval']=='1day')
            self.assertGreater(new['start_date'],old['end_date'])
            self.assertEqual(next_run['status'],'PERSONAL_CAPTURE_PARTIAL')
            self.assertIn('SOURCE_WINDOW_ALREADY_ATTEMPTED_LABEL_MISSING',{p.get('status') for p in next_run['pages']})

    def test_unknown_H4_scope_next_day_uses_only_unattempted_tail(self):
        with TemporaryDirectory() as d:
            f=Fake();f.t+=timedelta(minutes=3);original=f.send
            def failing_H4(path,params,key):
                if path=='/time_series' and params['interval']=='4h':
                    f.calls.append((f.t,path,dict(params)))
                    raise ValueError('PERSONAL_NETWORK_OR_HTTP_STOP')
                return original(path,params,key)
            f.send=failing_H4
            self.assertEqual(f.run(d,assets=('G18',))['status'],'PERSONAL_NETWORK_OR_HTTP_STOP')
            old=next(q for _,p,q in f.calls if p=='/time_series' and q['interval']=='4h')
            f.send=original;f.t+=timedelta(days=1);before=len(f.calls)
            report=f.run(d,assets=('G18',))
            new=next(q for _,p,q in f.calls[before:] if p=='/time_series' and q['interval']=='4h')
            self.assertGreater(new['start_date'],old['end_date'])
            self.assertEqual(report['status'],'PERSONAL_CAPTURE_PARTIAL')
            self.assertIn('SOURCE_PRIOR_UNKNOWN_WINDOW_NO_REPLAY',{p.get('status') for p in report['pages']})
