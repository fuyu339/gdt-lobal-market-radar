"""Original earliest possible signal and every prior root after genesis."""
import unittest
import pandas as pd
from tests import test_formal_genesis_seed_v2 as root_fixture
from tests.test_formal_obstacle_v2 import rows,H
from src.production.structure.formal_obstacle_v2 import Root,Universe
from src.production.structure.formal_replay import _availability_digests
from src.production.integration.formal_v2_clock import V2VerifiedSnapshot
from src.production.integration.pa_adapter import historical_prefix_digests
from src.production.integration.historical_genesis_inventory_v2 import rehearse_v2_genesis_requirements,enumerate_actual_v2_genesis_requirements

def fixture(*,later=False):
    frames,asset,inception,_=root_fixture.fixture()
    market=pd.Timestamp('2022-03-05T00:00Z' if later else '2022-02-03T00:00Z');asset={**asset,'symbol':'XAU/USD','tick_size':.01,'required_execution':['D1'],
                    'required_structure':['MN','W1','D1','H4']}
    frames={k:v.loc[v.index<=market].copy() for k,v in frames.items()}
    for tf,f in frames.items():
        f['published_at']=f.index;f['instrument_id']=asset['instrument_id'];f['source_id']='SYNTHETIC_SOURCE';f['timeframe']=tf
        f['open']=100.;f['high']=101.;f['low']=99.;f['close']=100.
    f=frames['D1']
    # First possible G/PINBAR prior close Feb1; first signal Feb2 happens
    # to be an engulfing whose prior2 Jan31 is pre-warmup.
    f.loc[pd.Timestamp('2022-02-01T00:00Z'),['open','high','low','close']]=[101.,101.2,99.8,100.]
    f.loc[pd.Timestamp('2022-02-02T00:00Z'),['open','high','low','close']]=[99.9,102.2,99.8,102.]
    f.loc[market,['open','high','low','close']]=[102.,102.2,98.,102.1]
    sc={}
    for t in f.index[f.index>=pd.Timestamp('2022-02-01T00:00Z')]:
        k=t.isoformat();prefix={x:v.loc[v.index<=t] for x,v in frames.items()}
        r=Root('fixture',asset['instrument_id'],'D1',k,k,k,k,'synthetic-registry',H,
            tuple(historical_prefix_digests(prefix,t).items()),tuple(_availability_digests(prefix,t,t).items()),H)
        u=rows(Universe(r,(),(),(),()))
        sc['D1',k]=V2VerifiedSnapshot(u,u.proof_digest,(),(),{},None,None)
    return frames,asset,inception,market,sc

class TestHistoricalGenesisInventoryV2(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.f,cls.a,cls.start,cls.market,cls.sc=fixture()
    def test_every_potential_signal_since_original_warmup_no_earlier_omission(self):
        r=rehearse_v2_genesis_requirements(self.f,self.a,snapshot_id='fixture',cutoff=self.market,rules_hash=H,
            official_inception_at=self.start,market_as_of=self.market,synthetic_snapshots=self.sc)
        self.assertEqual(r['status'],'SYNTHETIC_V2_GENESIS_REQUIREMENTS_ONLY',r.get('reasons'))
        self.assertEqual(len(r['cutoffs']),2)
        self.assertEqual(r['cutoffs'][0]['as_of'],'2022-02-02T00:00:00+00:00')
        self.assertEqual(r['cutoffs'][0]['prewarmup_pattern_omissions'],['ENGULFING:long'])
        self.assertEqual(len(r['slots']),1);self.assertEqual(r['slots'][0].rule,'PINBAR')
        self.assertFalse(r['requirements_verified']);self.assertFalse(r['initial_active_seed_verified'])
        print('GENESIS_FIRST_POSSIBLE_EXECUTION_ROOT_AND_PREWARMUP_ENGULFING_ORIGINAL_BOUNDARY_SYNTHETIC_ONLY')

    def test_missing_earliest_prior_cannot_omit_history_or_be_actual(self):
        sc=dict(self.sc);sc.pop(next(iter(sc)))
        r=rehearse_v2_genesis_requirements(self.f,self.a,snapshot_id='fixture',cutoff=self.market,rules_hash=H,
            official_inception_at=self.start,market_as_of=self.market,synthetic_snapshots=sc)
        self.assertEqual(r['status'],'NOT_RUN');self.assertIn('COMPLETE_ALL_PRIOR_ROOTS',r['reasons'][0])
        bad=enumerate_actual_v2_genesis_requirements(self.f,self.a,snapshot_id='fixture',cutoff=self.market,rules_hash=H,
            genesis_request=None,genesis_evidence=None,catalog_clocks=self.sc)
        self.assertFalse(bad['requirements_verified']);self.assertFalse(bad['initial_active_seed_verified'])
        print('MISSING_EARLIEST_CLOCK_AND_NO_ACTUAL_OFFICIAL_ROOT_REJECTED')

    def test_actual_genesis_demands_earlier_than_rolling_thirty(self):
        f,a,start,market,sc=fixture(later=True)
        r=rehearse_v2_genesis_requirements(f,a,snapshot_id='fixture',cutoff=market,rules_hash=H,
            official_inception_at=start,market_as_of=market,synthetic_snapshots=sc)
        self.assertEqual(r['status'],'SYNTHETIC_V2_GENESIS_REQUIREMENTS_ONLY',r.get('reasons'))
        self.assertGreater(len(r['cutoffs']),30)
        self.assertEqual(r['cutoffs'][0]['as_of'],'2022-02-02T00:00:00+00:00')
        self.assertEqual(r['cutoffs'][-1]['as_of'],market.isoformat())
        # A rolling-last-32 map can omit earlier legitimate root clocks.
        last=dict(list(sc.items())[-32:])
        bad=rehearse_v2_genesis_requirements(f,a,snapshot_id='fixture',cutoff=market,rules_hash=H,
            official_inception_at=start,market_as_of=market,synthetic_snapshots=last)
        self.assertFalse(bad['requirements_verified']);self.assertIn('COMPLETE_ALL_PRIOR_ROOTS',bad['reasons'][0])
        print('GENESIS_ALL_POSSIBLE_SIGNAL_CUTOFFS_OVER_ROLLING_30',len(r['cutoffs']))
