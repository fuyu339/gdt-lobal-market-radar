"""Separate requested UTC output from pinned Sydney exchange metadata, no live calls."""
import json,base64,sqlite3,unittest
from contextlib import closing
from datetime import datetime,timezone
from src.collectors import hybrid_personal_history_quarantine as p
from src.collectors import hybrid_personal_history_executor as ex
from src.collectors import hybrid_personal_history_lifecycle as life
from tests import test_hybrid_personal_history_quarantine_batch as fbatch
from tests import test_hybrid_personal_history_executor as fstrict

class H4Zones(unittest.TestCase):
    def test_raw_zone_combinations_and_other_identity_ohlc_range_unchanged(self):
        a,z='2020-02-01 00:00:00','2020-02-01 04:00:00'
        g={'asset':'G18','symbol':'EUR/JPY','period':'H4','first':a,'last':z}
        t=datetime(2026,12,31,tzinfo=timezone.utc)
        base={'symbol':'EUR/JPY','interval':'4h','type':'Physical Currency'}
        row={'datetime':a,'open':'1','high':'2','low':'0.5','close':'1.2'}
        def raw(m,r=row):return p.canonical({'status':'ok','meta':{**base,**m},'values':[r]})
        for m in ({},{'timezone':'UTC'},{'exchange_timezone':'Australia/Sydney'},{'timezone':'UTC','exchange_timezone':'Australia/Sydney'}):
            with self.subTest(meta=m):self.assertEqual(p.validate(raw(m),g,t),[(a,'1','2','0.5','1.2')])
        for m in ({'timezone':'Australia/Sydney'},{'exchange_timezone':'UTC'},{'exchange_timezone':None},{'timezone':None},{'timezone':'UTC','exchange_timezone':'Europe/London'},{'timezone':'Australia/Sydney','exchange_timezone':'Australia/Sydney'},{'symbol':'USD/JPY'},{'type':'Common Stock'},{'interval':'1day'}):
            with self.subTest(meta=m),self.assertRaisesRegex(ValueError,'QUARANTINE_RESPONSE_SCOPE'):p.validate(raw(m),g,t)
        zones={'timezone':'UTC','exchange_timezone':'Australia/Sydney'}
        with self.assertRaisesRegex(ValueError,'QUARANTINE_RESPONSE_RANGE'):p.validate(raw(zones,{**row,'datetime':'2020-02-01 08:00:00'}),g,t)
        with self.assertRaisesRegex(ValueError,'QUARANTINE_RESPONSE_OHLC'):p.validate(raw(zones,{**row,'low':'1.5'}),g,t)
        for period,interval in [('MN','1month'),('W1','1week'),('D1','1day')]:
            gg={**g,'period':period,'first':'2020-02-01','last':'2020-02-01'}
            obj={'status':'ok','meta':{**base,'interval':interval,'timezone':'UTC'},'values':[{**row,'datetime':'2020-02-01'}]}
            with self.subTest(period=period),self.assertRaisesRegex(ValueError,'QUARANTINE_RESPONSE_SCOPE'):p.validate(p.canonical(obj),gg,t)
    def test_raw_actual_entry_requires_pinned_sydney_directory_even_if_response_sydney(self):
        f=fbatch.Batch();f.setUp();self.addCleanup(f.doCleanups)
        # Synthetic directory metadata is originally verified. Tamper its
        # declared exchange zone and re-pin in the page registration to prove
        # actual directory validation (not merely hash binding) still blocks.
        qpath=f.f.data/'personal-quota.sqlite'
        with closing(sqlite3.connect(qpath)) as q:
            receipt,=q.execute("SELECT receipt_json FROM history_metadata_steps WHERE asset='G18' AND step='directory'").fetchone()
            x=json.loads(receipt);d=json.loads(base64.b64decode(x['raw_response_b64']))
            d['data'][0]['exchange_timezone']='Europe/London'
            r=p.canonical(d);x.update(raw_response_b64=base64.b64encode(r).decode(),body_sha256=p.pre.digest(r))
            with q:q.execute("UPDATE history_metadata_steps SET receipt_json=? WHERE asset='G18' AND step='directory'",(p.canonical(x).decode(),))
        f.register(f.grant('H4','2020-02-01 00:00:00','2020-02-01 04:00:00'))
        r=f.go();self.assertEqual(r['actual_requests'],0)
        self.assertEqual(r['pages'][0]['diagnostic'],'QUARANTINE_METADATA_NATIVE_ZONE')
    def test_strict_native_requires_separate_utc_calendar_and_real_directory_for_explicit_exchange(self):
        f=fstrict.HistoryExecutor();f.setUp();self.addCleanup(f.doCleanups);f.scope(native=True)
        reg=ex._registered(f.store,f.t);cal=reg.calendars['G18','H4'];label=cal.first
        page={'asset':'G18','symbol':'EUR/JPY','period':'H4','lower_label':label,'upper_label':label,'reviewed_max_rows_per_request':cal.page_limit,'grant_sha256':reg.pin,'native_calendar_sha256':cal.calendar_pin,'executable':False}
        req=life.request_args(page)
        meta={'symbol':'EUR/JPY','interval':'4h','type':'Physical Currency'}
        row={'datetime':label,'open':'1','high':'2','low':'0.5','close':'1.2'}
        def raw(m):return ex.canonical({'status':'ok','meta':{**meta,**m},'values':[row]})
        # Existing omission/explicit UTC output remains valid under exact
        # calendar and request; explicit Sydney exchange requires directory.
        for m in ({},{'timezone':'UTC'}):self.assertEqual(len(ex._rows(raw(m),page,cal,f.t,request=req)[0]),1)
        zones={'timezone':'UTC','exchange_timezone':'Australia/Sydney'}
        with self.assertRaisesRegex(ValueError,'HISTORY_RESPONSE_SCOPE'):ex._rows(raw(zones),page,cal,f.t,request=req)
        for m in ({'exchange_timezone':'Australia/Sydney'},zones):
            self.assertEqual(len(ex._rows(raw(m),page,cal,f.t,request=req,reviewed_h4_exchange_zone='Australia/Sydney')[0]),1)
        for m in ({'exchange_timezone':'UTC'},{'timezone':'Europe/London','exchange_timezone':'Australia/Sydney'},{'exchange_timezone':None},{'type':'Common Stock','exchange_timezone':'Australia/Sydney'}):
            with self.assertRaisesRegex(ValueError,'HISTORY_RESPONSE_SCOPE'):
                ex._rows(raw(m),page,cal,f.t,request=req,reviewed_h4_exchange_zone='Australia/Sydney')
        with self.assertRaisesRegex(ValueError,'HISTORY_RESPONSE_SCOPE'):
            ex._rows(raw(zones),page,cal,f.t,request={**req,'timezone':'Australia/Sydney'},reviewed_h4_exchange_zone='Australia/Sydney')
        with self.assertRaisesRegex(ValueError,'HISTORY_RESPONSE_SCOPE'):
            ex._rows(raw(zones),{**page,'native_calendar_sha256':'0'*64},cal,f.t,request=req,reviewed_h4_exchange_zone='Australia/Sydney')

if __name__=='__main__':unittest.main()
