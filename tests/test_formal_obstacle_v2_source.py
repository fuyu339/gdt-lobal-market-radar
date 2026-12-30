import unittest
import pandas as pd
from src.production.structure.formal_obstacle_v2_source import _source_calendar_contract,_source_calendar_expected_starts,_utc_nested_prefix_receipt

class TestV2Source(unittest.TestCase):
    def test_source_calendar_contract_is_exact_adapter_and_instrument_not_grant(self):
        from src.production.data.pipeline import load_config
        instrument_config,source_config=load_config()
        assets={a["instrument_id"]:a for a in instrument_config["instruments"]}
        rest="binance_spot_rest"
        for iid,symbol in (("G15","BTCUSDT"),("G16","ETHUSDT")):
            contract=_source_calendar_contract(assets[iid],rest,source_config)
            self.assertEqual(contract["provider_symbol"],symbol)
            self.assertFalse(contract["actual_calendar_verified"]);self.assertFalse(contract["formal_eligible"])
            for source in ("binance_spot_archive","tradingview","unknown_utc_crypto","SYNTHETIC_SOURCE"):
                self.assertIsNone(_source_calendar_contract(assets[iid],source,source_config))
        asset=assets["G15"]
        for changed in (dict(asset,exchange="Other"),dict(asset,timezone="Europe/London"),
                        dict(asset,symbol="ETH/USDT"),dict(asset,provider_symbols={"binance":"BTCUSD"}),
                        dict(asset,price_unit="USD/base_unit"),dict(asset,source_candidates=[])):
            self.assertIsNone(_source_calendar_contract(changed,rest,source_config))
        for iid in ("G04","G11","A01"):
            self.assertIsNone(_source_calendar_contract(assets[iid],rest,source_config))
        # A different registered source endpoint is not the documented adapter.
        drift=dict(source_config,sources={**source_config["sources"],rest:{**source_config["sources"][rest],"base":"https://example.invalid"}})
        self.assertIsNone(_source_calendar_contract(asset,rest,drift))

    def test_source_bound_calendar_refuses_fictional_metadata_scope_mismatch_and_gap(self):
        # Pure timestamp and identity fixtures, NO price values, real data
        # requests, approved database, synthetic grant or actual proof.
        from src.production.data.pipeline import load_config
        instrument_config,source_config=load_config()
        asset=next(a for a in instrument_config["instruments"] if a["instrument_id"]=="G15")
        source="binance_spot_rest";tf="D1"
        ends=pd.date_range("2024-02-28T00:00Z",periods=4,freq="D")
        starts=ends-pd.Timedelta(days=1);cut=ends[-1]
        f=pd.DataFrame({"instrument_id":asset["instrument_id"],"source_id":source,"timeframe":tf,
            "timezone":"UTC","price_unit":"USDT/base_unit","contract_id":"SPOT","adjustment_type":"NONE",
            "bar_start":starts,"bar_end":ends,"trade_date":[s.date().isoformat() for s in starts]},index=ends)
        expected=_source_calendar_expected_starts(f,tf,cut,asset,source,source_config)
        self.assertEqual(expected,list(starts))
        # A future or adjusted contract, mislabeled provider, wrong UTC
        # session date or nominal close cannot borrow the spot convention.
        for field,value,reason in (
            ("contract_id","CONTINUOUS","DEFINITION_MISMATCH:contract_id"),("adjustment_type","FORWARD","DEFINITION_MISMATCH:adjustment_type"),
            ("source_id","tradingview","DEFINITION_MISMATCH:source_id"),("instrument_id","G16","DEFINITION_MISMATCH:instrument_id"),
            ("timezone","America/New_York","DEFINITION_MISMATCH:timezone"),("price_unit","USD/base_unit","DEFINITION_MISMATCH:price_unit"),
            ("trade_date","2024-03-01","TRADE_DATE_MISMATCH"),("timeframe","H4","PERIOD_MISMATCH"),
            ("bar_end",cut+pd.Timedelta(hours=1),"CLOSE_IDENTITY_MISMATCH"),("contract_id",pd.NA,"DEFINITION_MISMATCH:contract_id")):
            changed=f.copy();changed.loc[ends[0],field]=value
            with self.assertRaisesRegex(ValueError,reason,msg=field):
                _source_calendar_expected_starts(changed,tf,cut,asset,source,source_config)
        with self.assertRaisesRegex(ValueError,"ROW_METADATA_MISSING"):
            _source_calendar_expected_starts(f.drop(columns="trade_date"),tf,cut,asset,source,source_config)
        with self.assertRaisesRegex(ValueError,"CALENDAR_MISMATCH"):
            _source_calendar_expected_starts(f.drop(ends[1]),tf,cut,asset,source,source_config)
        with self.assertRaisesRegex(ValueError,"CALENDAR_MISMATCH"):
            _source_calendar_expected_starts(f.iloc[:-1],tf,cut,asset,source,source_config)
        with self.assertRaisesRegex(ValueError,"SOURCE_SPECIFIC_CALENDAR_RESOLVER_NOT_IMPLEMENTED"):
            _source_calendar_expected_starts(f,tf,cut,asset,"binance_spot_archive",source_config)

    def test_exact_utc_nesting_synthetic_geometry_component_not_permission(self):
        # All rows are fictional, no market source, no database or grant.
        # Complete February UTC month: 28*6 contiguous H4 closes.
        start=pd.Timestamp("2025-02-01",tz="UTC")
        cut=start+pd.Timedelta(days=28)
        iid,source="SYNTHETIC_NEST","SYNTHETIC_SOURCE"
        frames={}
        for tf,freq,offset in (("H4","4h",pd.Timedelta(hours=4)),("D1","D",pd.Timedelta(days=1)),
                               ("W1","W-MON",pd.Timedelta(days=7)),("MN","MS",pd.offsets.MonthBegin())):
            ends=pd.date_range(start,cut,freq=freq)
            ends=pd.DatetimeIndex([e for e in ends if e-offset>=start])
            frames[tf]=pd.DataFrame({"bar_start":[e-offset for e in ends],"bar_end":ends,
                "open":10.,"high":12.,"low":9.,"close":11.,"is_closed":True,
                "instrument_id":iid,"source_id":source,"timeframe":tf,"published_at":ends,
                "retrieved_at":ends,"revision":0},index=ends)
        r=_utc_nested_prefix_receipt(frames,cut,cut,iid,source)
        self.assertTrue(r["verified"],r["reasons"])
        self.assertTrue(r["coverage_complete"])
        self.assertEqual(r["overlap_status"],"EXACT_OVERLAP_COMPLETE")
        self.assertEqual(r["periods"]["MN"]["matched"],1)
        self.assertEqual(r["periods"]["D1"]["matched"],28)
        self.assertEqual(r["periods"]["H4"]["matched"],168)
        changed={**frames,"D1":frames["D1"].assign(high=12.5)}
        amended=_utc_nested_prefix_receipt(changed,cut,cut,iid,source)
        self.assertIn("D1_EXACT_H4_AGGREGATION_MISMATCH",amended["reasons"])
        self.assertTrue(amended["coverage_complete"])
        self.assertEqual(amended["overlap_status"],"MISMATCH_ON_OVERLAP")
        # Complete retained H4 suffix, valid calendar but cannot certify older MN.
        shortened={**frames,"H4":frames["H4"].iloc[6:]}
        partial=_utc_nested_prefix_receipt(shortened,cut,cut,iid,source)
        self.assertIn("MN_INCOMPLETE_H4_NESTING_COVERAGE",partial["reasons"])
        self.assertFalse(partial["coverage_complete"])
        self.assertEqual(partial["periods"]["D1"]["overlap_status"],"EXACT_OVERLAP_PARTIAL")
        self.assertEqual(partial["periods"]["MN"]["overlap_status"],"NO_COMPLETE_OVERLAP")
        self.assertEqual(partial["periods"]["D1"]["mismatch"],0)
        late={**frames,"D1":frames["D1"].assign(retrieved_at=cut+pd.Timedelta(minutes=1))}
        self.assertIn("D1_NESTING_AVAILABILITY_INVALID",_utc_nested_prefix_receipt(late,cut,cut,iid,source)["reasons"])


    def test_expiry_and_explicit_duration_evidence(self):
        from src.production.structure.formal_obstacle_v2_source import grant_duration
        from copy import deepcopy
        asof="2026-01-05T00:00:00Z"
        row={"source_evidence_urls":["https://example.invalid/evidence"],"purposes":{"PRIVATE_DAILY_RADAR":{
            "effective_from":"2025-01-01T00:00:00Z","verified_at":"2025-01-01T00:00:00Z","valid_until":"2026-02-01T00:00:00Z"}}}
        self.assertEqual(grant_duration(row,asof),"VERIFIED_DATED")
        for key,value,expected in (
            ("valid_until","2025-12-01T00:00:00Z","EXPIRED"),
            ("verified_at","2026-01-06T00:00:00Z","NOT_YET_EFFECTIVE_OR_VERIFIED"),
            ("effective_from","2025-01-01T00:00:00","DURATION_OR_VERIFICATION_DATE_MISSING"),
            ("duration_kind","OPEN_ENDED_EXPLICIT","EXPLICIT_OPEN_ENDED_EVIDENCE_MISSING_OR_CONFLICT")):
            changed=deepcopy(row);changed["purposes"]["PRIVATE_DAILY_RADAR"][key]=value
            self.assertEqual(grant_duration(changed,asof),expected)
