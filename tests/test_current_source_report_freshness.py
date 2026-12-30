"""Source-only actual freshness negative/coverage/reuse, no market/role data."""
import unittest,os,json,hashlib,sqlite3
from tempfile import TemporaryDirectory
from pathlib import Path
from unittest.mock import patch
import pandas as pd
from src.production.integration.current_source_report_freshness import verify_registered_current_source_coverage,_receipt,_summary,_row
from src.production.integration.current_inventory_producer import SCHEMA as TRUST_SCHEMA
from src.production.structure.formal_current_freshness import SCHEMA,PERIODS,CurrentFreshnessEvidence,verify_actual_current_freshness
from src.production.structure.formal_obstacle_v2_source import ActualAttentionRequest

class SourceOnlyFreshness(unittest.TestCase):
    def setUp(self):
        self.t=TemporaryDirectory();self.root=Path(self.t.name);self.root.chmod(0o700)
        self.now=pd.Timestamp('2026-01-01T01:00:00Z');self.market='2026-01-01T00:00:00Z'
        h='1'*64;self.doc={'schema':SCHEMA,'config_hash':h,'source_contract_sha256':h,'source_snapshot_id':'missing',
            'instrument_id':'G15','source_id':'binance_spot_rest','market_as_of':self.market,'analysis_at':str(self.now),'reviewed_at':str(self.now),
            'independent_review_reference':'unadmitted-test','official_calendar_url':'https://www.binance.com/test',
            'official_publication_url':'https://www.binance.com/test','historical_calendar_sha256':None,
            'source_prefix_digests':{tf:h for tf in PERIODS},'source_availability_digests':{tf:h for tf in PERIODS},
            'periods':{tf:{} for tf in PERIODS}}
        db=self.root/'source.sqlite';sqlite3.connect(db).close();db.chmod(0o600)
        self.pin={'file':'freshness-G15.json','sha256':self.put('freshness-G15.json',self.doc)}
        self.put('current-inventory-trust.json',{'schema':TRUST_SCHEMA,'assets':{'G15':self.pin}})
    def tearDown(self):self.t.cleanup()
    def put(self,name,obj):
        raw=json.dumps(obj,sort_keys=True).encode();p=self.root/name;p.write_bytes(raw);p.chmod(0o600);return hashlib.sha256(raw).hexdigest()
    def test_actual_source_only_no_role_or_trade_needed_and_no_false_promotion(self):
        result=verify_registered_current_source_coverage(self.root,assets=('G15','G16'),analysis_at=self.now)
        self.assertEqual(result['status'],'FORMAL_SOURCE_CURRENT_UNVERIFIED')
        self.assertFalse(result['actual_latest_market_verified'])
        self.assertFalse(result['B_provider_tail_current_verified_by_this_proof'])
        self.assertEqual(result['requested_asset_count'],2)
        self.assertEqual(result['verified_latest_asset_count'],0)
        self.assertFalse(result['per_asset'][0]['source_authority_verified'])
        self.assertEqual(result['per_asset'][1]['status'],'FORMAL_SOURCE_CURRENT_REVIEW_NOT_REGISTERED')
        self.assertFalse((self.root/'trust.json').exists());self.assertFalse((self.root/'registry.sqlite').exists())
    def test_reuse_same_real_negative_receipt_without_second_verifier(self):
        q=ActualAttentionRequest(self.root/'source.sqlite','missing','G15','D1',self.market,self.now)
        raw=(self.root/'freshness-G15.json').read_bytes();e=CurrentFreshnessEvidence(raw,self.pin['sha256'])
        v=verify_actual_current_freshness(q,e)
        self.assertFalse(v['source_authority_verified'])
        r=_receipt(q,e,None,v)
        with patch('src.production.integration.current_source_report_freshness.verify_actual_current_freshness',side_effect=AssertionError('repeated source verifier')):
            result=verify_registered_current_source_coverage(self.root,assets=('G15',),analysis_at=self.now,source_receipts=(r,))
        self.assertEqual(result['per_asset'][0]['status'],v['status'])
        self.assertFalse(result['actual_latest_market_verified'])
    def test_stale_or_unregistered_calendar_fails_closed(self):
        result=verify_registered_current_source_coverage(self.root,assets=('G15',),analysis_at=self.now+pd.Timedelta(minutes=1))
        self.assertFalse(result['actual_latest_market_verified'])
        self.assertIn('CLOCK_MISMATCH',result['per_asset'][0]['status'])
        self.doc['historical_calendar_sha256']='2'*64
        self.pin['sha256']=self.put('freshness-G15.json',self.doc)
        self.put('current-inventory-trust.json',{'schema':TRUST_SCHEMA,'assets':{'G15':self.pin}})
        result=verify_registered_current_source_coverage(self.root,assets=('G15',),analysis_at=self.now)
        self.assertEqual(result['per_asset'][0]['status'],'FORMAL_SOURCE_NATIVE_CALENDAR_NOT_REGISTERED')
        self.assertFalse(result['actual_latest_market_verified'])
    def test_full_coverage_requires_four_period_exact_current_every_asset_math_only(self):
        # Aggregation unit test, not actual evidence. Confirm incomplete
        # scope cannot turn one declared fixture row into full verification.
        fixture={**_row('G15'),'source_authority_verified':True,'actual_latest_market_verified':True,
                 'decision_at':str(self.now),'periods':{tf:{} for tf in PERIODS}}
        partial=_summary(('G15','G16'),[fixture,_row('G16')],self.now)
        self.assertEqual(partial['status'],'FORMAL_SOURCE_CURRENT_PARTIAL')
        self.assertFalse(partial['actual_latest_market_verified'])
        missing_tf={**fixture,'periods':{'D1':{}}}
        self.assertFalse(_summary(('G15',),[missing_tf],self.now)['actual_latest_market_verified'])
