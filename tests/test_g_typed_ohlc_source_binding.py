from dataclasses import replace
import unittest
import numpy as np
import pandas as pd
from tests.test_g_verified_live_quote_path_1415 import case
from tests.test_g_typed_archive_lifecycle_binding import typed
from src.production.integration.g_adapter import run_g_adapter,prefix_digest
from src.production.g import _valid_ohlc

class TypedGSource(unittest.TestCase):
    def fixture(self):
        req,_=case('G1');s=1/101
        b=req.frame.bars.copy();b[['open','high','low','close']]*=s
        zone=replace(req.zone.zone,lower=req.zone.zone.lower*s,upper=req.zone.zone.upper*s);za=replace(req.zone,zone=zone,prefix_sha256=prefix_digest(b,44))
        o=req.obstacles.obstacles[0];oa=replace(req.obstacles,obstacles=(replace(o,lower=o.lower*s,upper=o.upper*s),),prefix_sha256=prefix_digest(b,45))
        qq=req.quote.quote;cost=replace(qq.cost_basis,observed_spread=qq.cost_basis.observed_spread*s,components={k:replace(v,win=v.win*s,loss=v.loss*s)for k,v in qq.cost_basis.components.items()})
        qq=replace(qq,reference_price=qq.reference_price*s,current_price=qq.current_price*s,c_win=qq.c_win*s,c_loss=qq.c_loss*s,cost_basis=cost)
        req=replace(req,frame=replace(req.frame,bars=b),zone=za,obstacles=oa,tick_size=req.tick_size*s,quote=replace(req.quote,quote=qq))
        ref=qq.reference_price;req,_=typed(req,[(ref-.02*s,ref),(ref-.02*s,ref)])
        return req,b
    def test_exact_reviewed_numeric_prefix_and_qualification_unchanged(self):
        req,b=self.fixture()
        self.assertEqual(req.zone.prefix_sha256,'48d8fb6df17acaf7a72ed11ce1d4a53c972b7ff2db16ede6dd87ddc1cb9a2898')
        self.assertEqual(req.obstacles.prefix_sha256,'7a143371382f773751c59c8c82b7d4a2305e2e00e59d238121268e7230af7b4b')
        self.assertTrue(_valid_ohlc(b))
        r=run_g_adapter(req);self.assertTrue(r.eligible)
        self.assertAlmostEqual(r.evidence['formal_path_rr_evidence']['synthetic_net_RR'],1.9605894448252341)
    def test_same_old_digest_cannot_be_reused_for_bool_string_or_duplicate_price(self):
        req,b=self.fixture()
        for index in (44,len(b)-1):
            for value in (True,np.bool_(True),'1.0','1',float('inf'),pd.NA):
                with self.subTest(index=index,kind=type(value).__name__):
                    q=b.copy();q['close']=q['close'].astype(object);q.iloc[index,q.columns.get_loc('close')]=value
                    with self.assertRaises(ValueError):prefix_digest(q,len(q)-1)
                    self.assertFalse(_valid_ohlc(q))
                    r=run_g_adapter(replace(req,frame=replace(req.frame,bars=q)))
                    self.assertEqual(r.status,'BLOCKED',r.reject_reasons)
                    self.assertIn('FRAME_OHLC_OR_COMPLETION_REJECTED',r.reject_reasons)
                    self.assertIsNot(r.eligible,True)
                    self.assertIsNone(r.evidence['formal_path_rr_evidence']['synthetic_net_RR'])
        dup=pd.concat([b,b[['close']]],axis=1)
        with self.assertRaises(ValueError):prefix_digest(dup,len(dup)-1)
        self.assertFalse(_valid_ohlc(dup))
