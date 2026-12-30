"""Registered inception route, scope selection only; no actual rights mocked."""
import unittest,json,hashlib,os
from tempfile import TemporaryDirectory
from pathlib import Path
from contextlib import ExitStack
import pandas as pd
from src.production.integration.current_genesis_input_loader import (_required,_collect_complete_clocks,GenesisSourceGroup,
    validate_genesis_registration,prepare_actual_genesis_scope)
from src.production.integration.current_inventory_producer import _current_trust,SCHEMA
from src.production.structure.formal_genesis_seed_v2 import SCHEMA as ROOT_SCHEMA
from src.production.structure.registry import ZoneRegistry

class GenesisInputLoader(unittest.TestCase):
    def setUp(self):
        self.tmp=TemporaryDirectory();self.root=Path(self.tmp.name);self.root.chmod(0o700)
        self.now=pd.Timestamp('2026-01-02T00:00:00Z');h='1'*64
        self.review={'schema':ROOT_SCHEMA,'config_hash':h,'source_contract_sha256':h,'instrument_id':'G15',
            'source_id':'binance_spot_rest','source_snapshot_id':'physical','market_as_of':'2026-01-01T00:00:00Z',
            'decision_at':str(self.now),'reviewed_at':'2026-01-01T01:00:00Z','official_inception_at':'2025-01-01T00:00:00Z',
            'official_inception_url':'https://www.binance.com/fixture-never-used','official_inception_document_sha256':h,
            'independent_inception_review_reference':'test-unadmitted-reference','earlier_market_nonexistence_review_reference':'test-unadmitted-nonexistence',
            'source_prefix_digests':{tf:h for tf in ('MN','W1','D1','H4')},'source_availability_digests':{tf:h for tf in ('MN','W1','D1','H4')}}
        self.pin={'file':'freshness-G15.json','sha256':h,'genesis':{'file':'review-genesis-G15.json',
                 'sha256':self.put('review-genesis-G15.json',self.review),'logical_snapshot_id':'logical','registry_scope':'scope'}}
    def tearDown(self):self.tmp.cleanup()
    def put(self,name,value):
        b=json.dumps(value,sort_keys=True).encode();p=self.root/name;p.write_bytes(b);p.chmod(0o600);return hashlib.sha256(b).hexdigest()
    def test_optional_registration_and_stale_no_historical_or_db_access(self):
        self.put('current-inventory-trust.json',{'schema':SCHEMA,'assets':{'G15':self.pin}})
        self.assertEqual(_current_trust(self.root,{'G15'})['G15'],self.pin)
        with ExitStack() as stack:
            self.assertIsNone(prepare_actual_genesis_scope(self.root,'G15',self.pin,{},analysis_at=self.now+pd.Timedelta(days=1),stack=stack))
        self.assertFalse((self.root/'source.sqlite').exists())
        with self.assertRaises(ValueError):validate_genesis_registration('G15',{**self.pin['genesis'],'file':'review-genesis-G16.json'})
    def test_current_fake_official_review_cannot_create_approved_source(self):
        with ExitStack() as stack:
            with self.assertRaises(FileNotFoundError):
                prepare_actual_genesis_scope(self.root,'G15',self.pin,{},analysis_at=self.now,stack=stack)
        self.assertFalse((self.root/'source.sqlite').exists())
    def test_complete_expected_from_first_eligible_prior_not_rolling32(self):
        times=pd.date_range('2025-12-01',periods=45,freq='D',tz='UTC')
        f=pd.DataFrame({'bar_start':times-pd.Timedelta(days=1)},index=times)
        frames={'D1':f}
        asset={'instrument_id':'G15','required_execution':['D1']}
        bounds={'first_qualified_prior_index':2,'first_possible_signal_index':3,
                'first_qualified_prior_close':str(times[2]),'first_possible_signal_close':str(times[3])}
        # Selector mathematics only: no actual official root or source.
        genesis={'status':'ACTUAL_OFFICIAL_GENESIS_PRE_WARMUP_BOUND_VERIFIED','source_authority_verified':True,
                 'initial_pre_warmup_seed_verified':True,'first_possible_signals':{'D1':bounds}}
        expected=_required(frames,asset,genesis,times[-1])
        self.assertEqual(len(expected),43)
        self.assertEqual(next(iter(expected)),('D1',times[2].isoformat()))
        g=GenesisSourceGroup(asset,'logical','1'*64,times[-1],times[-1],frames,'physical',self.root/'absent.sqlite')
        with self.assertRaisesRegex(ValueError,'COMPLETE_ALL_PRIOR_CLOCKS_MISSING'):
            _collect_complete_clocks(g,{},expected,self.pin['genesis'],self.root,None,None)
        self.assertFalse((self.root/'absent.sqlite').exists())
    def test_producer_explicit_registered_inception_without_trade_packet_remains_unknown(self):
        from src.production.integration.current_inventory_producer import produce_actual_current_inventory
        self.put('current-inventory-trust.json',{'schema':SCHEMA,'assets':{'G15':self.pin}})
        self.put('trust.json',{'schema':'GDT_PRIVATE_FORMAL_V2_TRUST_V1','requests':{}})
        current=produce_actual_current_inventory(self.root,assets=('G15',),analysis_at=self.now)
        self.assertEqual(current.evaluations,())
        self.assertEqual(current.producer_blockers[0][0],'G15')
        stale=produce_actual_current_inventory(self.root,assets=('G15',),analysis_at=self.now+pd.Timedelta(days=1))
        self.assertEqual(stale.evaluations,())
        self.assertEqual(stale.producer_blockers,(('G15','FORMAL_A_CURRENT_REQUEST_GROUP_EMPTY'),))
        self.assertFalse((self.root/'source.sqlite').exists())
