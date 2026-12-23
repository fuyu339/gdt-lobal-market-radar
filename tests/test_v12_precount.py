import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import patch
import pandas as pd
from src.backtest import precount_v12 as p


def frame(rows):
    return pd.DataFrame(rows,columns=['open','high','low','close'],
                        index=pd.date_range('2001-01-01',periods=len(rows),tz='UTC'))


def candidate(**kw):
    x=dict(direction='long',entry_type='breakout',intended_entry=101.,stop=95.,target=110.,
           expiry_bars=3,signal_idx=1,strategy='PA0',breakout_idx=None,rr_net_expected=None)
    x.update(kw)
    return NS(**x)


class PrecountTests(unittest.TestCase):
    def test_geometry_stops_at_trigger_and_no_returns(self):
        f=frame([(100,100,100,100),(100,102,99,101),(100,102,99,101),
                 (80,150,70,90),(100,102,99,101)])
        c=candidate()
        self.assertEqual(p._trigger_geometry(f,c),('GEOMETRIC_TRIGGER',2))
        result=p._summarize_counts(f,NS(candidates=[c],events=[]),1,'SYNTHETIC','D1')
        self.assertEqual(result['status'],'PARTIAL_COUNT_ONLY')
        row=next(x for x in result['rows'] if x['strategy']=='PA0')
        self.assertEqual(row['geometric_candidates'],1)
        self.assertEqual(row['clear_geometric_triggers'],1)
        self.assertEqual(row['proxy_n_eff_min'],1)
        self.assertIsNone(row['qualified_orders'])
        self.assertIsNone(row['actual_position_fills'])
        raw=json.dumps(result).lower()
        for forbidden in ('result_r','pnl','profit','loss','expectancy','win_rate','equity_curve'):
            self.assertNotIn(forbidden,raw)
    def test_gap_ambiguity_expiry_and_censor(self):
        f=frame([(100,100,100,100),(100,102,99,101),(100,103,94,99)])
        self.assertEqual(p._trigger_geometry(f,candidate()),('PATH_UNKNOWN_TRIGGER_AND_PROTECTION',2))
        f=frame([(100,100,100,100),(100,102,99,101),(111,112,110,111)])
        self.assertEqual(p._trigger_geometry(f,candidate()),('MISSED_TARGET_AT_OPEN',None))
        f=frame([(100,100,100,100),(100,102,99,101),(100,100,99,100)])
        self.assertEqual(p._trigger_geometry(f,candidate()),('RIGHT_CENSORED_ORDER_WINDOW',None))
        f=frame([(100,100,100,100),(100,102,99,101)]+[(100,100,99,100)]*3)
        self.assertEqual(p._trigger_geometry(f,candidate()),('NOT_TRIGGERED',None))
        self.assertEqual(p._trigger_geometry(f,candidate(strategy='GR0',entry_type='next_open',expiry_bars=1)),('GEOMETRIC_TRIGGER',2))
    def test_scanner_numeric_rr_or_cross_boundary_rejected(self):
        f=frame([(100,100,100,100)]*4)
        for c in (candidate(rr_net_expected=2),candidate(breakout_idx=0),candidate(signal_idx=4)):
            r=p._summarize_counts(f,NS(candidates=[c],events=[]),1,'SYNTHETIC','D1')
            self.assertEqual(r['status'],'BLOCKED')
    def test_frozen_unregistered_segment_never_reads_data(self):
        split={'status':'FROZEN_DEVELOPMENT_ONLY','holdout_access':'LOCKED_NO_PRICES_NO_SIGNALS_NO_COUNTS_NO_RESULTS',
               'development_grants':[{'instrument_id':'S','timeframe':'D1','snapshot_id':'I','source_id':'X',
                 'rights_verified':True,'research_quality_approved':True,'physical_development_storage_verified':True,
                 'calendar_verified':True,'purpose':'M1_DEVELOPMENT_ONLY',
                 'warmup_start_utc':'2001-01-01T00:00:00Z','development_end_utc':'2002-01-01T00:00:00Z'}]}
        payload=json.dumps(split).encode()
        freeze={'status':'FROZEN_APPROVED','execution_allowed':True,'pending_decisions':[],
                'fixed_file_sha256':{'docs/research-v1.2/split_manifest.json':hashlib.sha256(payload).hexdigest()}}
        with tempfile.TemporaryDirectory() as d:
            folder=Path(d);(folder/'split_manifest.json').write_bytes(payload)
            (folder/'freeze_manifest.json').write_text(json.dumps(freeze))
            with patch.object(p.gate,'DOCS',folder),patch.object(p.gate,'read_development_window') as read:
                r=p.precount_development(instrument='S',timeframe='D1',snapshot='I',source='X',
                    warmup_start='2001-01-01T00:00:00Z',signal_start='2001-10-01T00:00:00Z',end='2002-01-01T00:00:00Z')
                self.assertEqual(r['reason'],'BLOCKED_V12_EXACT_PRECOUNT_SEGMENT_REQUIRED')
                read.assert_not_called()
                r=p.precount_development(instrument='S',timeframe='D1',snapshot='I',source='X',
                    warmup_start='2001-01-01T00:00:00Z',signal_start='2001-10-01T00:00:00Z',end='2003-01-01T00:00:00Z')
                self.assertEqual(r['status'],'BLOCKED')
                read.assert_not_called()

if __name__=='__main__': unittest.main()
