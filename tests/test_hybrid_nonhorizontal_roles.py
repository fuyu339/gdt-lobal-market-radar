"""Fixed generated H4 controls, no captured market price or historical owner."""
import ast
from pathlib import Path
import unittest
import numpy as np
import pandas as pd
from src.research_simplified import hybrid_nonhorizontal_roles as a
from src.research_simplified.hybrid_g3456_kernel import Scope,PrefixCache
from src.research_simplified.hybrid_current_kernel import _frame_digest


def dynamic_fixture():
    i=np.arange(250)
    c=100+i*.015+2*np.sin(i*2*np.pi/24)
    o=c+np.cos(i/5)*.06
    idx=pd.date_range('2024-01-01',periods=250,freq='4h',tz='UTC')
    return pd.DataFrame({'open':o,'high':np.maximum(c,o)+.2,'low':np.minimum(c,o)-.2,
                         'close':c,'is_closed':True},index=idx)

def impulse_fixture():
    # Fixed synthetic impulse teaching fixture shifted to H4 and padded to a
    # complete 250-root prewarm. No parameter or price tuning after evaluation.
    sequence=[100.]*26+[101.,102.,103.,104.,104.,104.,103.5,103.,101.5,103.,104.,104.,103.,101.5,103.,104.,104.]
    pad=250-len(sequence);c=[100.]*pad+sequence
    idx=pd.date_range('2024-03-01',periods=len(c),freq='4h',tz='UTC')
    f=pd.DataFrame({'open':c,'high':[v+1 for v in c],'low':[v-1 for v in c],
                    'close':c,'is_closed':True},index=idx)
    for i in (30,34,39):f.loc[idx[pad+i],'low']=100.
    return f

def scope(f,period='H4'):
    return Scope('SYNTHETIC_NEW_NONHORIZONTAL','SYNTHETIC_FIXTURE',period,
                 (f.index[-1]+pd.Timedelta(days=1)).isoformat(),_frame_digest(f)[1])

class NewRoleTests(unittest.TestCase):

    def test_current_role_dynamic_cache_and_provenance(self):
        f=dynamic_fixture();cache=PrefixCache(f,scope(f))
        before=_frame_digest(f)
        aggregate,proofs=a.current_roles(cache,synthetic=True)
        self.assertEqual(aggregate['lane'],'SYNTHETIC_ONLY')
        # 7c916ea approved bounded density original-prefix replay. Current
        # dynamic/horizontal root plus every eligible formation prefix only:
        # four subsequent completed bars are needed for departure/retest.
        end=len(f)-1
        expected_roots=set(range(max(20,len(f)-31),end-3))|{end}
        self.assertEqual(set(cache.cache),expected_roots)
        self.assertEqual(aggregate['cache_unique_start_label_roots'],len(expected_roots))
        self.assertEqual(aggregate['density_original_31root_counts'],{
            'DENSITY_ORIGINAL_PREFIX_GEOMETRY':10,
            'DENSITY_INITIAL_CLOSE_OUTSIDE':9,
            'DENSITY_NO_INDEPENDENT_RETEST_GEOMETRY':1,
        })
        self.assertTrue(any(k.endswith('RAW_ROW') for k in aggregate['dynamic_counts']))
        dynamic=[p for p in proofs if p.method in ('trendline','channel')]
        for p in dynamic:
            self.assertTrue(p.reaction_ids)
            self.assertEqual(len(p.reaction_ids),len(set(p.reaction_ids)))
            self.assertEqual(p.anchor_label_clock,'SOURCE_LABEL')
            self.assertEqual(a._project_index(dict(p.projection_model),len(f)-1),p.bounds[0])
            self.assertEqual(p.source_frame_sha256,before[1])
            self.assertIsNone(p.formal);self.assertIsNone(p.score);self.assertIsNone(p.Attention)
        self.assertEqual(_frame_digest(f),before)
        # No unsupported method is silently promoted.
        self.assertTrue(all(p.method not in ('density','fibonacci','gap') for p in proofs))
        self.assertEqual(aggregate['M5'],'LOCKED')

    def test_impulse_current_end_mapping_and_two_test_bound(self):
        f=impulse_fixture();s=scope(f);before=_frame_digest(f)
        proofs,counts,reasons=a.impulse_current(f,s,synthetic=True)
        self.assertGreater(counts.get('EXACT_DERIVED_GEOMETRY',0),0)
        for p in proofs:
            self.assertEqual(p.anchor_label_clock,'DERIVED_NOMINAL_END')
            self.assertEqual(p.source_label,f.index[-1].isoformat())
            self.assertEqual(len(set(p.reaction_ids)),2)
            self.assertEqual(p.source_frame_sha256,before[1])
            self.assertIsNone(p.historical_actual_known_at);self.assertIsNone(p.formal)
        self.assertEqual(_frame_digest(f),before)
        self.assertEqual(counts.get('STRICT_CURRENT_NOMINAL_TWO_TEST_ROLE_PROVED',0),len(proofs))

    def test_no_gap_unfinished_capture_or_scope_digest(self):
        f=dynamic_fixture();s=scope(f)
        with self.assertRaisesRegex(ValueError,'UNFINISHED_H4'):
            a.run_synthetic(f,fixture_id=s.instrument_id,period='H4',captured_at=f.index[-1].isoformat())
        missing=f.drop(f.index[10])
        with self.assertRaisesRegex(ValueError,'NATIVE_H4_GAP'):
            a.run_synthetic(missing,fixture_id=s.instrument_id,period='H4',captured_at=s.captured_at)
        changed=f.copy();changed.iloc[-1,changed.columns.get_loc('close')]+=0.01
        with self.assertRaisesRegex(ValueError,'SOURCE_BINDING'):
            a.impulse_current(changed,s,synthetic=True)

    def test_d1_finer_not_promoted(self):
        f=dynamic_fixture();f.index=pd.date_range('2024-01-01',periods=len(f),tz='UTC')
        s=scope(f,'D1');cache=PrefixCache(f,s)
        roles,counts,_=a.dynamic_roles_at(cache,len(f)-1,synthetic=True)
        self.assertEqual(roles,[])
        self.assertTrue(any(k.endswith('RAW_ROW') for k in counts))
        self.assertEqual(a.impulse_current(f,s,synthetic=True)[0],[])
