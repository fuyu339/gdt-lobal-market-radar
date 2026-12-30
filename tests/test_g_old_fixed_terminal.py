"""Prove old frozen positive historical terminal through original code, synthetic only."""
import unittest
from dataclasses import replace
from src.production.integration.g_old_terminal import old_technical_phase,clean_old_sixth_window
from src.production.integration.g_adapter import prefix_digest
from src.production.integration.historical_inventory import _iso,_digest
from tests.test_historical_lifecycle_v2_gr_confirmed import inputs
from tests.test_gb_confirmed_quote_v2 import requests as gb_requests
from tests.test_historical_lifecycle_v2_gr import case as gr_case

def old_req(req,*,gb=False):
    b=req.frame.bars.copy();z=replace(req.zone.zone,frozen_idx=40);idx=b.index
    if gb:
        b.iloc[41:45,b.columns.get_indexer(['open','high','low','close'])]=[98.8,99.2,98.4,99.0]
    zone=replace(req.zone,zone=z,as_of=idx[40],max_input_bar_end=idx[40],archived_at=idx[40],prefix_sha256=prefix_digest(b,40))
    obs=replace(req.obstacles,prefix_sha256=prefix_digest(b,45))
    return replace(req,frame=replace(req.frame,bars=b),zone=zone,obstacles=obs)

class OldFixedTerminalTest(unittest.TestCase):
    def test_old_gr_preconfirmation_terminal_uses_original_prefix_parity(self):
        s,b,z,obs=gr_case('G1');z=replace(z,frozen_idx=40)
        b=b.iloc[:46].copy()
        for j in range(1,4):
            import pandas as pd
            b.loc[b.index[-1]+pd.Timedelta(days=1)]=[100.2,100.7,99.9,100.3,1]
        phase=old_technical_phase(s,b,z,obs,symbol='XAU/USD',tick=.01)
        self.assertEqual(phase['status'],'EXPIRED',phase);self.assertIsNone(phase['confirmation_index'])
        self.assertEqual(phase['end'],48);self.assertEqual(len(phase['event']['history']),3)
        self.assertIsNone(phase['event']['actual_fill'])
        print('OLD GR ORIGINAL TECHNICAL PRECONFIRM EXPIRY NOT AGE ALONE')

    def test_old_gr_and_gb_sixth_typed_tape_expiry_only(self):
        s,_,ci,req=inputs('G1');req=tuple(old_req(q)for q in req);b=req[-1].frame.bars;z=req[-1].zone.zone;o=req[-1].obstacles.obstacles
        phase=old_technical_phase(s,b,z,o,symbol=req[-1].frame.symbol,tick=.01)
        self.assertEqual(phase['confirmation_index'],ci)
        out=clean_old_sixth_window(s,phase,req,synthetic=True)
        self.assertEqual(out['status'],'EXPIRED');self.assertEqual(len(out['receipts']),6);self.assertFalse(out['actual_source_verified'])
        with self.assertRaisesRegex(ValueError,'EXACT_SIX_TYPED_STEPS_REQUIRED'):clean_old_sixth_window(s,phase,req[:-1],synthetic=True)
        # Sixth alone cannot establish actual terminal or replace prior quote tape.
        bad=replace(req[1],quote=replace(req[1].quote,quote_archive=replace(req[1].quote.quote_archive,quotes=req[1].quote.quote_archive.quotes.iloc[[0,2]])))
        with self.assertRaisesRegex(ValueError,'HISTORICAL_QUOTE_PREFIX_CHANGED'):clean_old_sixth_window(s,phase,(req[0],bad)+req[2:],synthetic=True)
        req=tuple(old_req(q,gb=True)for q in gb_requests('G3'));q=req[-1];b=q.frame.bars
        s=replace(s,rule='G3',snapshot_id=q.frame.snapshot_id,zone_id=q.zone.zone.zone_id,zone_version=q.zone.zone.version)
        s=replace(s,slot_id=_digest([s.method,s.instrument_id,s.snapshot_id,s.timeframe,s.cutoff,s.rules_hash,s.direction,s.rule,s.prior_as_of,s.zone_id,s.zone_version]))
        phase=old_technical_phase(s,b,q.zone.zone,q.obstacles.obstacles,symbol=q.frame.symbol,tick=.01)
        out=clean_old_sixth_window(s,phase,req,synthetic=True)
        self.assertEqual(out['status'],'EXPIRED');self.assertEqual(len(out['receipts']),6);self.assertFalse(out['actual_source_verified'])
        self.assertEqual(out['receipts'][-1]['original_status'],'EXPIRED')
        print('OLD GR AND GB ORIGINAL SIXTH NATIVE TYPED STEPS; OMITTED OR REVISED TAPE FAILS')

    def test_old_gb_preconfirmation_expiry_and_ordinary_freeze_gate_unchanged(self):
        s,_,_,_=inputs('G1');q=old_req(gb_requests('G3')[-1],gb=True);b=q.frame.bars.copy()
        s=replace(s,rule='G3',snapshot_id=q.frame.snapshot_id)
        for j in range(46,52):b.iloc[j,b.columns.get_indexer(['open','high','low','close'])]=[102.6,103,102.4,102.8]
        phase=old_technical_phase(s,b,q.zone.zone,q.obstacles.obstacles,symbol=q.frame.symbol,tick=.01)
        self.assertEqual(phase['status'],'EXPIRED',phase);self.assertIsNone(phase['confirmation_index']);self.assertEqual(phase['end'],51)
        typed=tuple(old_req(v,gb=True)for v in gb_requests('G3'));q=typed[-1]
        phase=old_technical_phase(s,q.frame.bars,q.zone.zone,q.obstacles.obstacles,symbol=q.frame.symbol,tick=.01)
        from src.production.integration.gb_confirmed_quote_v2 import _step
        with self.assertRaisesRegex(ValueError,'ORIGINAL_ZONE_OR_OBSTACLE_SCOPE_MISMATCH'):_step(typed[0],phase['phase'],1,None,synthetic=True)
        print('OLD GB NO RETEST SIXTH TECHNICAL TERMINAL; ORDINARY I-1 GATE STILL REJECTS OLD FREEZE')
