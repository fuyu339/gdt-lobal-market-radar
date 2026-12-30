"""Frozen roster crosswalk and no non-FX price/earliest expansion."""
import unittest
from datetime import datetime,timezone
from src.collectors import hybrid_personal_catalog as catalog,hybrid_personal_collector as collector,hybrid_twelve_current as intake,hybrid_personal_expansion_rights as rights

class PersonalCatalog(unittest.TestCase):
    def test_complete_catalog_and_all_science_locks(self):
        rows=catalog.coverage(collector.ALLOWED);s={v['asset']:v['status'] for v in rows}
        self.assertEqual(len(rows),69)
        self.assertEqual({a for a,status in s.items() if status=='NOT_RUN_FROZEN_SCIENTIFIC_SCOPE'},{'G04','G05','G06','G07','G08','G09','G10','G11','G12','G17','A01','A02','A04','A06','A10','A21'})
        self.assertEqual(s['G30'],'NOT_RUN_FROZEN_G30')
        self.assertEqual(sum(status=='DAILY_INPUT_SCOPE' for status in s.values()),12)
        self.assertEqual(sum(status=='NOT_RUN_RESERVE_NOT_ACTIVATED' for status in s.values()),8)
        self.assertEqual(s['G02'],'NOT_RUN_REFERENCE_YIELD_NOT_OHLC')
        self.assertEqual(s['G13'],'NOT_RUN_CONTRACT_PROVIDER_RIGHTS_UNVERIFIED')
    def test_catalog_directory_only_no_crypto_price_route_or_grant(self):
        self.assertEqual(catalog.directory_candidates(),(('G15','BTC/USDT'),('G16','ETH/USDT')))
        self.assertEqual(collector.METADATA_BATCHES['catalog'],catalog.directory_candidates())
        for asset,symbol in catalog.directory_candidates():
            self.assertTrue(collector._metadata_route_allowed('/symbol_search',{'symbol':symbol,'show_plan':'true'}))
            self.assertFalse(collector._metadata_route_allowed('/earliest_timestamp',{'symbol':symbol,'interval':'1day'}))
            self.assertNotIn(asset,rights.ASSETS);self.assertNotIn(asset,collector.ALLOWED)
            with self.assertRaisesRegex(ValueError,'PRODUCT_ASSET_PERIOD_STOP'):
                intake.plan(asset,'D1','2026-01-01','2026-01-02',now=datetime(2026,12,28,tzinfo=timezone.utc),personal_expansion=True)
        for symbol in ('EUR/USD','XAU/USD','XAG/USD','EUR/CAD','NZD/USD','USD/CAD','510500'):
            self.assertFalse(collector._metadata_route_allowed('/symbol_search',{'symbol':symbol,'show_plan':'true'}))

    def test_exact_index_discovery_is_not_price_admission(self):
        from tempfile import TemporaryDirectory
        from tests.test_hybrid_personal_metadata_expansion import MetaFake
        self.assertEqual(catalog.index_directory_candidates(),(('G01','DXY'),))
        self.assertTrue(collector._metadata_route_allowed('/symbol_search',{'symbol':'DXY','show_plan':'true'}))
        self.assertFalse(collector._metadata_route_allowed('/earliest_timestamp',{'symbol':'DXY','interval':'1day'}))
        with TemporaryDirectory() as d:
            f=MetaFake();r=f.run(d,metadata_batch='index-catalog')
            self.assertEqual(r['status'],'METADATA_PASS_RECORDED')
            self.assertEqual([route for _,route,_ in f.calls],['/api_usage','/symbol_search'])
            self.assertEqual(r['expansion_metadata']['status_by_asset'],[{'asset':'G01','status':'INDEX_DIRECTORY_CANDIDATE_PRICE_NOT_RUN'}])
        self.assertNotIn('G01',rights.ASSETS)
