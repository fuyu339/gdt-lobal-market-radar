"""Synthetic paired writer invariants, no provider call or runtime authority."""
import json
import tempfile
import unittest
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from hashlib import sha256
from unittest.mock import patch
from src.research_simplified import hybrid_phase_paired_report as p
from src.research_simplified import hybrid_private_report as b

A={'instrument_id':'SYNTHETIC_A','symbol':'DEMO-A','pool':'global','name':'合成甲'}
E={'instrument_id':'SYNTHETIC_E','symbol':'DEMO-E','pool':'etf','name':'合成基金'}
NOW=datetime(2026,12,26,12,tzinfo=timezone.utc)

def c(cid,m,old,upper=None,blocked=(),structure='shared',direction='long'):
    t=60 if m in ('G5','G6') else 70
    return {'schema':'GDT_PRIVATE_CANDIDATE_EVIDENCE_V1','candidate_id':cid,'snapshot_id':'snapshot',
            'physical_id':'physical-'+cid,'structure_id':structure,'strategy':m,'direction':direction,
            'phase':'FIXED_SYNTHETIC_TEST','score_lower':old,'score_upper':old if upper is None else upper,
            'display_threshold':t,'display_eligible':not blocked and old>=t,'components':{},
            'blocked_reasons':list(blocked),'layout_geometry_bounds':[101.123456,102.123456],
            'conditional_model_protection':99.123456,'actual_entry':None,'actual_stop':None,'target':None,'reference_RR':None,
            'formal_trade_eligible':None,'actual_order':False}

def scope(asset,cs,period='D1'):
    st=dict.fromkeys(b.METHODS,'NOT_RUN')
    for r in cs:st[r['strategy']]='COMPUTED'
    return {**asset,'period':period,'lane':b.SYNTH,'M5':'LOCKED','publication':'BLOCKED_PRIVATE_ONLY',
            'source':'SYNTHETIC_FIXTURE','actual_capture_at':None,'last_market_label':'2026-12-25',
            'strategy_status':st,'candidates':cs}

def mock_new(d,old):
    # This mock tests ONLY report comparison/selection, not scoring or market.
    values={'a':72,'b':70,'c':69,'d':59}
    if d['candidate_id']=='e':raise ValueError('FIXED_SYNTHETIC_UNAVAILABLE')
    l=values[d['candidate_id']]
    return {**old,'score_lower':l,'score_upper':100,'version':'SYNTHETIC_TEST_ONLY',
            'definition_sha256':'a'*64,'display_eligible':not old['blocked_reasons'] and l>=old['threshold']}

class TestPairedWriter(unittest.TestCase):
    def test_same_rows_ranking_thresholds_unknown_and_private_write(self):
        scopes=[scope(A,[c('a','G5',59),c('b','G3',71),c('c','PA',65,100,direction='short')]),
                scope(E,[c('d','G6',65,90),c('e','G4',75,90)])]
        before=deepcopy(scopes)
        with patch.object(p,'_new',side_effect=mock_new):
            d=p._build(scopes,synthetic=True,fixture_roster=[A,E],now=NOW)
        self.assertEqual(before,scopes)
        self.assertEqual(d['safe_summary']['total_candidate_count'],5)
        self.assertEqual(d['safe_summary']['total_paired_count'],4)
        self.assertEqual([r['candidate_id'] for r in d['boards']['old']['global']],['b'])
        self.assertEqual([r['candidate_id'] for r in d['boards']['new']['global']],['a'])
        self.assertTrue(d['boards']['new']['global'][0]['direction_conflict'])
        self.assertEqual(d['boards']['new']['etf'],[])
        self.assertEqual(d['safe_summary']['by_strategy']['G4']['status'],'PARTIAL_STAGE_SCORE')
        self.assertEqual(d['safe_summary']['by_strategy']['G1']['status'],'NOT_RUN')
        self.assertEqual(d['safe_summary']['by_strategy']['G5']['threshold_transitions']['new_only'],1)
        self.assertEqual(d['safe_summary']['same_structure_phase_link_count'],2)
        self.assertIsNone(d['pair_rows'][0]['detail']['target'])
        safe=json.dumps(d['safe_summary'])
        for val in ('physical-a','shared','101.123456','2026-12-25','a'*64):self.assertNotIn(val,safe)
        with tempfile.TemporaryDirectory() as t:
            out=Path(t).resolve()/'new'
            rec=p._write(d,out)['file_receipt']
            self.assertEqual(out.stat().st_mode&0o777,0o700)
            for k,h in rec['file_sha256'].items():
                self.assertEqual((out/k).stat().st_mode&0o777,0o600)
                self.assertEqual(sha256((out/k).read_bytes()).hexdigest(),h)
            html=(out/'paired-report.zh.html').read_text()
            self.assertIn('UNKNOWN（未证）',html)
            self.assertIn('未来C点',html)
            self.assertIn('未来D点',html)
            with self.assertRaises(ValueError):p._write(d,out)

    def test_actual_frozen_scorer_same_event_pair(self):
        d=c('same','G5',59,98)
        d.update(lane=b.SYNTH,publication='BLOCKED_PRIVATE_ONLY',M5='LOCKED',
                 phase='EARLY_AB',original_role='resistance',
                 A_nominal_observation='synthetic-A',B_nominal_observation='synthetic-B',
                 C_nominal_observation=None,
                 components={'position':{'evidence':['KNOWN_TRUE','KNOWN_TRUE','KNOWN_TRUE']}})
        computed=p._build([scope(A,[d])],synthetic=True,fixture_roster=[A,E],now=NOW)
        row=computed['pair_rows'][0]
        self.assertEqual(row['new']['candidate_id'],row['candidate_id'])
        self.assertEqual(row['new']['old_score_lower'],59)
        self.assertEqual(row['new']['score_lower'],43)
        self.assertEqual(computed['boards']['new']['global'],[])
        self.assertIn('future_layout_geometry',row['new']['missing_facts'])
        self.assertEqual(computed['safe_summary']['by_strategy']['G5']['new_paired_eligible'],0)
        self.assertIsNone(row['detail']['reference_RR'])

    def test_duplicate_identity_not_overwritten(self):
        with patch.object(p,'_new',side_effect=mock_new),self.assertRaises(ValueError):
            p._build([scope(A,[c('a','G5',59),c('a','G3',71)])],synthetic=True,fixture_roster=[A,E],now=NOW)

if __name__=='__main__':unittest.main()
