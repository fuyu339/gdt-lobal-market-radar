"""Actual collector seam: all reviewed FX scopes fit the finite daily wait budget."""
from datetime import timedelta
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from tests.test_hybrid_personal_batch import Fake
from tests.test_hybrid_personal_metadata_expansion import MetaFake
from tests.test_hybrid_personal_expansion_rights import ExpansionRights
from src.collectors import hybrid_personal_collector as c, hybrid_personal_expansion_rights as rights

class RegisteredDailyCapacity(unittest.TestCase):
    def test_all_admitted_FX_scopes_collect_disjoint_daily_updates(self):
        with TemporaryDirectory() as d:
            m=MetaFake();f=Fake();m.t=f.t=f.t.replace(hour=1,minute=3)-timedelta(days=1)
            for batch in c.EXPANSION_BATCHES:
                self.assertEqual(m.run(d,metadata_batch=batch)['status'],'METADATA_PASS_RECORDED')
                m.t+=timedelta(seconds=61)
            f.t=m.t
            p,pin=ExpansionRights().permit(d,f.t,scope=tuple(rights.ASSETS))
            with patch.object(rights,'REVIEWED_RIGHTS_SHA256',{pin}):
                reg=rights.load(p,f.t)
            for batch in c.EXPANSION_BATCHES:
                first=f.run(d,price_batch=batch,registered_expansion=reg)
                self.assertEqual(first['status'],'PERSONAL_CAPTURE_COMPLETE',first)
                f.t+=timedelta(seconds=61)
            # All 12 original scopes also have captured pages.
            f.run(d)
            f.t+=timedelta(days=1)
            before=len(f.calls)
            self.assertEqual(len(c.ALLOWED),12)
            next_run=f.run(d,registered_expansion=reg)
            sent=f.calls[before:]
            self.assertEqual(next_run['status'],'PERSONAL_CAPTURE_COMPLETE',next_run)
            self.assertEqual(set(next_run['expansion_assets']),set(rights.ASSETS))
            self.assertEqual(next_run['actual_requests'],39)
            self.assertEqual(next_run['deferred_pages'],0)
            self.assertEqual(len({(q['symbol'],q['interval']) for _,route,q in sent if route=='/time_series'}),38)
            self.assertTrue(all(sum(t-timedelta(seconds=60)<s<=t for s,_,_ in sent)<=7 for t,_,_ in sent))
            self.assertAlmostEqual(next_run['quota_wait_seconds'],300.5)
            prices=[q for _,route,q in sent if route=='/time_series']
            self.assertEqual([q['symbol'] for q in prices[:24]], [c.intake.ASSETS[a] for a in c.ALLOWED for _ in range(2)])
            before=len(f.calls)
            same_day=f.run(d,registered_expansion=reg)
            self.assertEqual(same_day['actual_requests'],0)
            self.assertEqual(len(f.calls),before)
