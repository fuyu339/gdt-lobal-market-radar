"""Official-source inception root arithmetic is separate from actual authority."""
import unittest
from hashlib import sha256
import json
import pandas as pd
from src.production.structure.formal_genesis_seed_v2 import (
    SCHEMA,OfficialMarketInceptionEvidence,rehearse_genesis_warmup,verify_actual_official_genesis)
from src.production.structure.formal_obstacle_v2_source import ActualAttentionRequest
from src.production.data.pipeline import load_config
from src.production.data.entitlements import load_matrix
from src.production.data.storage import digest

def fixture():
    inception=pd.Timestamp('2020-01-06T13:30Z');market=pd.Timestamp('2022-03-05T12:00Z')
    starts={'H4':('2020-01-06T12:00Z','4h'),'D1':('2020-01-07T00:00Z','D'),
            'W1':('2020-01-13T00:00Z','7D'),'MN':('2020-02-01T00:00Z','MS')}
    frames={}
    for tf,(start,freq) in starts.items():
        seq=pd.date_range(start=start,end=market,freq=freq);a,b=seq[:-1],seq[1:]
        frames[tf]=pd.DataFrame({'bar_start':a,'bar_end':b,'is_closed':1},index=b)
    return frames,{'instrument_id':'SYNTHETIC','required_execution':['D1','H4']},inception,market

class TestOfficialGenesisSeedV2(unittest.TestCase):
    def test_original_four_period_minimum_and_first_possible_signal(self):
        f,a,start,end=fixture()
        r=rehearse_genesis_warmup(f,a,official_inception_at=start,market_as_of=end)
        self.assertEqual(r['status'],'GENESIS_SYNTHETIC_WARMUP_BOUND_ONLY',r)
        self.assertEqual(r['native_first_possible_h4_start'],'2020-01-06T12:00:00+00:00')
        self.assertEqual(r['first_complete_period_start']['MN'],'2020-02-01T00:00:00+00:00')
        self.assertEqual(r['warmup_complete_at'],'2022-02-01T00:00:00+00:00')
        self.assertEqual(r['first_possible_signals']['D1']['first_possible_signal_close'],'2022-02-02T00:00:00+00:00')
        self.assertEqual(r['first_possible_signals']['H4']['first_possible_signal_close'],'2022-02-01T04:00:00+00:00')
        self.assertFalse(r['source_authority_verified']);self.assertFalse(r['initial_active_seed_verified'])
        print('OFFICIAL_INCEPTION_SYNTHETIC_ARITHMETIC_ALL4_WARMUP_EARLIEST_PRIOR_AND_NEXT_SIGNAL_NOT_CURRENT_AUTHORITY')

    def test_missing_initial_internal_or_last_bucket_not_inception(self):
        f,a,start,end=fixture()
        for bad in ({**f,'H4':f['H4'].iloc[1:]},{**f,'H4':f['H4'].drop(f['H4'].index[20])},
                    {**f,'D1':f['D1'].iloc[:-1]},{**f,'MN':f['MN'].iloc[1:]}):
            r=rehearse_genesis_warmup(bad,a,official_inception_at=start,market_as_of=end)
            self.assertEqual(r['status'],'GENESIS_WARMUP_BOUND_UNVERIFIED');self.assertFalse(r['initial_active_seed_verified'])
        print('EARLIEST_ROLLING_CACHE_OR_MISSING_BUCKET_CANNOT_BECOME_OFFICIAL_INCEPTION')

    def test_actual_requires_canonical_source_rights_and_original_raw_readback(self):
        f,a,start,end=fixture();c=end+pd.Timedelta(minutes=1)
        config=load_config();matrix=load_matrix();h='a'*64
        # Structurally plausible synthetic-shaped packet, not a lawful
        # actual review. No actual source database is supplied, so even
        # its exact digest cannot grant formal authority.
        raw={'schema':SCHEMA,'config_hash':digest([*config,matrix]),'source_contract_sha256':h,
             'instrument_id':'G15','source_id':'binance_spot_rest','source_snapshot_id':'unverified-history',
             'market_as_of':end.isoformat(),'decision_at':c.isoformat(),'reviewed_at':c.isoformat(),
             'official_inception_at':start.isoformat(),'official_inception_url':'https://www.binance.com/example-inception-not-a-real-review',
             'official_inception_document_sha256':h,'independent_inception_review_reference':'unverified-reference',
             'earlier_market_nonexistence_review_reference':'unverified-earlier-reference',
             'source_prefix_digests':{tf:h for tf in f},'source_availability_digests':{tf:h for tf in f}}
        b=json.dumps(raw).encode();e=OfficialMarketInceptionEvidence(b,sha256(b).hexdigest())
        req=ActualAttentionRequest('/nonexistent-actual-history.sqlite','unverified-history','G15','D1',end,c)
        r=verify_actual_official_genesis(req,e)
        self.assertFalse(r['source_authority_verified']);self.assertFalse(r['initial_pre_warmup_seed_verified'])
        self.assertNotEqual(r['status'],'ACTUAL_OFFICIAL_GENESIS_PRE_WARMUP_BOUND_VERIFIED')
        bad=verify_actual_official_genesis(req,OfficialMarketInceptionEvidence(b,h))
        self.assertEqual(bad['status'],'GENESIS_INDEPENDENT_REVIEW_PIN_MISMATCH')
        raw['instrument_id']='G18';raw['source_id']='twelve_data';b=json.dumps(raw).encode();fx=OfficialMarketInceptionEvidence(b,sha256(b).hexdigest())
        out=verify_actual_official_genesis(ActualAttentionRequest('/nonexistent','unverified-history','G18','D1',end,c),fx)
        self.assertEqual(out['status'],'GENESIS_EXISTING_OFFICIAL_SOURCE_INCEPTION_UNSUPPORTED')
        print('ACTUAL_NO_RAW_SOURCE_OR_FX_OFFICIAL_SCOPE_NO_SEED_AUTHORITY')
