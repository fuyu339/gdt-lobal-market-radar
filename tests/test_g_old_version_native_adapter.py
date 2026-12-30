"""Isolated genuine V2 G adapter using true older fixed origin, no actual authority."""
import unittest
import pandas as pd
from dataclasses import replace
from unittest.mock import patch
from tests.test_production_g_adapter import make
from tests.test_g_typed_archive_lifecycle_binding import typed
from tests.test_production_pa_adapter import add_meta
from tests.test_formal_v2_reverse_kernels import universe,H
from src.production.structure.formal_obstacle_v2 import PERIODS,Member
from src.production.integration.historical_inventory import CandidateSlot,_digest,_iso
from src.production.integration import g_original_version_replay as m

def fixture():
    req=make();price=req.quote.quote.reference_price;req,_=typed(req,[(price-.02,price),(price-.02,price)])
    b=req.frame.bars;z=replace(req.zone.zone,frozen_idx=40);o=req.obstacles.obstacles[0]
    at=b.index[45];prior=b.index[44];f={p:add_meta([(101.,101.2,100.8,101.)]*5,at,p)for p in PERIODS if p!=req.frame.timeframe};f[req.frame.timeframe]=b
    zc=str(b.index[40]);oc=str(b.index[o.available_idx]);origin=Member(z.zone_id,z.version,'horizontal',z.period,z.role,True,zc,zc,zc,(z.lower,z.upper),H,('origin',),z.stars)
    target=Member(o.obstacle_id,1,'density',req.frame.timeframe,o.role,True,oc,oc,oc,(o.lower,o.upper),H,('target',),o.stars)
    u=universe(f,at,req.frame.instrument_id,req.frame.snapshot_id,req.frame.timeframe,origin,target)
    cut,prior=_iso(at),_iso(prior)
    payload=['G',req.frame.instrument_id,req.frame.snapshot_id,req.frame.timeframe,cut,'rules-fixture','long','G1',prior,z.zone_id,z.version]
    slot=CandidateSlot(_digest(payload),'G',req.frame.instrument_id,req.frame.snapshot_id,req.frame.timeframe,cut,'rules-fixture','long','G1',45,45,prior,'prior','signal',{}, {},z.zone_id,z.version,'prior-proof')
    return slot,f,u,req,z
class OldNativeAdapterTest(unittest.TestCase):
    def test_genuine_adapter_rr_with_older_initial_frozen_index_synthetic_only(self):
        s,f,u,r,z=fixture();out=m.rehearse_fixed_original_version_adapter(s,f,u,r,original_zone=z)
        self.assertEqual(out['native_execution_status'],'SYNTHETIC_KERNEL_RUN',out);self.assertEqual(out['event'].signal_idx,45);self.assertEqual(out['initial_frozen_index'],40)
        native=out['native_execution_result'];ev=native['kernel_result'].events['G1'];self.assertEqual(ev.signal_idx,45);self.assertEqual(ev.confirmation_idx,46)
        self.assertEqual(native['formal_paths']['G1']['synthetic_classification'],'QUALIFIED');self.assertGreaterEqual(native['formal_paths']['G1']['synthetic_net_RR'],1.5)
        self.assertIsNone(native['formal_paths']['G1']['formal_net_RR']);self.assertFalse(native['source_authority_verified']);self.assertIsNone(out['formal_trade_eligible'])
    def test_missing_actual_origin_and_missing_synthetic_quote_fail_closed(self):
        s,f,u,r,z=fixture();b=r.frame.bars.copy();b['bar_start']=b.index-pd.Timedelta(days=1);f=dict(f);f['D1']=b;r=replace(r,frame=replace(r.frame,bars=b),synthetic_fixture=False,market_as_of=b.index[-1])
        inputs=m.OldFixedVersionReplayInput(s,f,{},r.frame.bars.index[40],r.cutoff,r,'actual-current-source-example')
        with patch('src.production.integration.formal_v2_kernels.run_g_v2')as kernel:
            out=m.run_actual_fixed_original_version(inputs);self.assertEqual(out['reason'],'ORIGINAL_G_EACH_CLOSED_ROLE_REVIEW_REQUIRED');self.assertIsNone(out['native_execution_result']);kernel.assert_not_called()
        s,f,u,r,z=fixture();r=replace(r,quote=None)
        out=m.rehearse_fixed_original_version_adapter(s,f,u,r,original_zone=z)
        self.assertEqual(out['status'],'CURRENT_FIRST_TRIGGER_VERIFIED');self.assertEqual(out['native_execution_status'],'ORIGINAL_G_SYNTHETIC_QUOTE_COST_MISSING');self.assertIsNone(out['native_execution_result']);self.assertIsNone(out['formal_trade_eligible'])
    def test_earlier_trigger_blocks_native_adapter(self):
        s,f,u,r,z=fixture();b=r.frame.bars.copy();b.iloc[41,b.columns.get_indexer(['open','high','low','close'])]=[99.6,101.3,99.4,100.5];f=dict(f);f['D1']=b;r=replace(r,frame=replace(r.frame,bars=b))
        with patch('src.production.integration.formal_v2_kernels.run_synthetic_g_v2')as native:
            out=m.rehearse_fixed_original_version_adapter(s,f,u,r,original_zone=z);self.assertEqual(out['reason'],'ORIGINAL_G_EARLIER_TRIGGER_EVENT_HISTORY_REQUIRED');self.assertIsNone(out['native_execution_result']);native.assert_not_called()
