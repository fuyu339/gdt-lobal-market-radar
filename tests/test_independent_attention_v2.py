import unittest
import numpy as np
import pandas as pd
from dataclasses import replace
from src.production.structure import ProductionZone,attention_score
from src.production.integration.independent_attention_v2 import (rehearse_original_attention,compute_actual_attention,compute_actual_attention_boards,_periods)
from src.production.decisions import rank_boards

def fixture():
    periods={'MN':'ME','W1':'W-FRI','D1':'D','H4':'4h'};frames={};zones=[]
    for tf,freq in periods.items():
        ix=pd.date_range(end='2025-12-31T00:00Z',periods=64,freq=freq)
        t=np.arange(len(ix));v=100+.5*t+3*np.sin(t*.55)
        f=pd.DataFrame({'open':v,'high':v+.3,'low':v-.3,'close':v,'is_closed':True},index=ix);frames[tf]=f
        # Explicit synthetic fixture zone, not a market role proof.
        price=float(v[-1])
        z=ProductionZone(tf,tf,'support',price-.1,price+.1,(ix[-4],),ix[-4],ix[0],60,0,3,1.6,4.,
                         last_test_at=ix[-4],first_recognized_at=ix[0],evidence_types=('horizontal','trendline'))
        zones.append(z)
    a={'instrument_id':'SYNTHETIC_ATTENTION','asset_class':'FX','symbol':'SYNTHETIC','pool':'global'}
    return frames,zones,a

class TestIndependentAttention(unittest.TestCase):
    def test_complete_original_score_and_rank_independent_of_rr(self):
        f,z,a=fixture();r=rehearse_original_attention(f,z,a,screen_eligible=True)
        self.assertEqual(r['status'],'SYNTHETIC_ATTENTION_REHEARSED',r)
        self.assertIsNone(r['formal_net_RR']);self.assertIsNone(r['formal_trade_eligible'])
        self.assertFalse(r['actual_source_verified']);self.assertIsNone(r['attention'])
        p=_periods(f);direct=attention_score(p,{tf:tuple(q for q in z if q.timeframe==tf) for tf in f},f)
        self.assertEqual(r['synthetic_attention'],direct['score'])
        self.assertEqual(r['components'],direct)
        self.assertGreaterEqual(direct['score'],65)
        boards=rank_boards([r['synthetic_rank_row']])['boards']
        self.assertEqual(len(boards['global_attention']),1);self.assertEqual(boards['global_opportunities'],[])
    def test_missing_t_and_actual_missing_dont_promote(self):
        f,z,a=fixture();z[0]=replace(z[0],last_test_at=None)
        r=rehearse_original_attention(f,z,a,screen_eligible=True)
        self.assertEqual(r['status'],'PARTIAL_ATTENTION_UNKNOWN');self.assertIsNone(r['synthetic_attention'])
        self.assertIsNone(r['synthetic_rank_row']);self.assertIsNone(r['components']['period_scores']['MN']['T'])
        r=compute_actual_attention(None);self.assertEqual(r['status'],'UNKNOWN');self.assertIsNone(r['rank_row'])
        b=compute_actual_attention_boards([]);self.assertEqual(b['coverage'],'UNKNOWN');self.assertEqual(b['global_attention'],[]);self.assertEqual(b['etf_attention'],[])
    def test_v2_verified_role_without_t_is_only_partial(self):
        from types import SimpleNamespace as NS
        from unittest.mock import patch
        from src.production.integration.independent_attention_v2 import _actual_v2,CurrentAttentionInput
        from src.production.integration.formal_v2_clock import V2SnapshotClockEvidence
        from src.production.structure.formal_obstacle_v2_source import ActualAttentionRequest
        f,z,a=fixture();market=pd.Timestamp('2025-12-31T00:00Z')
        u=NS(root=NS(snapshot_id='scope'))
        c=V2SnapshotClockEvidence(u,'/tmp/SYNTHETIC_ONLY',None,'fixture',market,b'','fixture',None,None)
        inp=CurrentAttentionInput(ActualAttentionRequest('/tmp/SYNTHETIC_ONLY','scope','SYNTHETIC_ATTENTION','D1',market,market),None,c)
        # A mocked independently verified V2 boundary, not a source grant.
        with patch('src.production.integration.independent_attention_v2.verify_actual_clock',return_value=NS(zones=z)):
            r=_actual_v2(inp,f,a,market,market,_periods(f))
        self.assertEqual(r['status'],'ACTUAL_PARTIAL_ATTENTION_COMPONENTS')
        self.assertFalse(r['full_attention_verified']);self.assertIsNone(r['attention']);self.assertIsNone(r['rank_row'])
        self.assertTrue(all(v['T'] is None and v['C'] is None and v['R'] is not None
            for v in r['period_scores'].values()))
