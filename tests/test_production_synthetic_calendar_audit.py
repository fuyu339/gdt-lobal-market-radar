import unittest
import pandas as pd
from src.production.integration.synthetic_calendar_audit import audit_continuous_calendar
from src.production.integration.synthetic_scenarios import _frames_from_raw, ID, SOURCE

class SyntheticCalendarAuditTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        i=pd.date_range("2024-01-01T00:00Z","2025-01-03T20:00Z",freq="4h",tz="UTC")
        x=[100+j/1000 for j in range(len(i))]
        cls.raw=pd.DataFrame({"open":x,"high":[p+.1 for p in x],"low":[p-.1 for p in x],
                              "close":x,"is_closed":True},index=i)
        cls.frames=_frames_from_raw(cls.raw)
        base=pd.Timestamp("2024-12-31T20:00Z")
        cls.ret={"D1":base-pd.Timedelta(days=349),"H4":base-pd.Timedelta(hours=4*349)}
    def audit(self,raw=None,frames=None,cutoff=None):
        return audit_continuous_calendar(self.raw if raw is None else raw,
             self.frames if frames is None else frames, self.raw.index[-1] if cutoff is None else cutoff,
             ID,SOURCE,retain_from=self.ret)
    def test_full_exact_then_missing_higher_row_and_causal_suffix(self):
        r=self.audit(); self.assertTrue(r["verified"],r); self.assertFalse(r["production_entitlement"])
        f=dict(self.frames);f["D1"]=f["D1"].drop(f["D1"].index[20])
        self.assertIn("D1_PERIOD_SET_MISMATCH",self.audit(frames=f)["reasons"])
        cut=pd.Timestamp("2024-12-30T20:00Z")
        first=self.audit(cutoff=cut)
        second=self.audit(raw=self.raw.loc[:cut],frames={k:v.loc[:cut] for k,v in self.frames.items()},cutoff=cut)
        self.assertTrue(first["verified"],first);self.assertEqual(first,second)
    def test_raw_gap_tamper_and_cross_assignment(self):
        self.assertIn("RAW_MISSING_INTERVAL",self.audit(raw=self.raw.drop(self.raw.index[40]))["reasons"])
        f=dict(self.frames); f["D1"]=f["D1"].copy()
        f["D1"].loc[f["D1"].index[1],"high"]+=.01
        self.assertIn("D1_AGGREGATION_MISMATCH",self.audit(frames=f)["reasons"])
        f["D1"]=self.frames["D1"].assign(instrument_id="SYNTHETIC_OTHER")
        self.assertIn("D1_ROW_METADATA_OR_OHLC_INVALID",self.audit(frames=f)["reasons"])

    def test_quote_path_first_observation_and_cost_inputs(self):
        from src.production.integration.synthetic_calendar_audit import audit_continuous_quotes
        from src.production.integration.synthetic_scenarios import _toy_fx_quotes, TICK
        q,_,_=_toy_fx_quotes(self.raw,self.raw.index[-1])
        def check(x):
            return audit_continuous_quotes(self.raw,x,self.raw.index[-1],
                 retained_bars=180,tick_size=TICK,half_spread=.01)
        good=check(q); self.assertTrue(good["verified"],good)
        self.assertFalse(good["production_entitlement"])
        self.assertEqual(good["quote_count"],720)
        self.assertIn("QUOTE_WINDOW_INCOMPLETE",check(q.iloc[1:])["reasons"])
        shifted=q.copy(); index=list(shifted.index);index[0]+=pd.Timedelta(seconds=1);shifted.index=pd.DatetimeIndex(index)
        self.assertIn("QUOTE_EXACT_FIRST_OBSERVATION_OR_SEQUENCE_MISMATCH",check(shifted)["reasons"])
        changed=q.copy();changed.iloc[0,changed.columns.get_loc("ask")]+=TICK
        self.assertIn("QUOTE_BID_ASK_DO_NOT_MATCH_RAW_TOY_PATH",check(changed)["reasons"])
